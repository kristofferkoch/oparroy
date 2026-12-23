"""Add outer GND pours and fill-aware ground stitching to a routed CI candidate."""

from __future__ import annotations

import argparse
import math
import uuid
from collections import defaultdict, deque
from collections.abc import Iterator
from pathlib import Path

import pcbnew

from boards.ci.copper import outer_lobes

_MM = pcbnew.FromMM
_PITCH = 12
_INSET = 2
_KEEPOUT = _MM(0.8)


def _id(name: str) -> pcbnew.KIID:
    key = f"https://oparroy.koch.no/ci/stitch/{name}"
    return pcbnew.KIID(str(uuid.uuid5(uuid.NAMESPACE_URL, key)))


def _obstacles(board: pcbnew.BOARD, *, tracks: bool = True) -> list[pcbnew.BOX2I]:
    # A conservative box test rejects even same-net pads, existing holes
    # and traces on either face. Leave room for a 3V3 antipad below B.Cu.
    obstacles = [
        item.GetBoundingBox()
        for item in (
            *(board.GetTracks() if tracks else ()),
            *board.GetPads(),
            *board.Zones(),
        )
        if not isinstance(item, pcbnew.ZONE)
        or item.GetIsRuleArea()
        or (
            item.IsOnLayer(pcbnew.F_Cu)
            and not item.GetZoneName().startswith("outer-ground-")
        )
    ]
    for box in obstacles:
        box.Inflate(_KEEPOUT)
    return obstacles


def _locations(
    board: pcbnew.BOARD, obstacles: list[pcbnew.BOX2I]
) -> Iterator[pcbnew.VECTOR2I]:
    plane = next(
        zone for zone in board.Zones() if zone.GetZoneName() == "ground-return"
    )
    bounds = plane.GetBoundingBox()
    left, top = pcbnew.ToMM(bounds.GetOrigin())
    right, bottom = pcbnew.ToMM(bounds.GetEnd())
    xs = [
        *range(round(left) + _INSET, int(right) - _INSET, _PITCH),
        round(right) - _INSET,
    ]
    ys = [
        *range(round(top) + _INSET, int(bottom) - _INSET, _PITCH),
        round(bottom) - _INSET,
    ]
    for x in xs:
        for y in ys:
            point = pcbnew.VECTOR2I_MM(x, y)
            if not any(box.Contains(point) for box in obstacles):
                yield point


# Follow the fill on a four-neighbour mesh. Keep the placement budget in
# millimetres of rectilinear copper path, including detours around slots.
_STEP = _MM(0.2)
_LIMIT = _MM(14) // _STEP
type _Cell = tuple[int, int]


def _ceil(value: int) -> int:
    return -(-value // _STEP)


def _mesh(fill: pcbnew.SHAPE_POLY_SET) -> set[_Cell]:
    # KiCad fractures holes into the outline. Even-odd scan lines cancel
    # doubled fracture edges. Count only the lower endpoint of each edge.
    copper = set()
    for index in range(fill.OutlineCount()):
        chain = fill.COutline(index)
        rows: dict[int, list[int]] = defaultdict(list)
        previous = chain.CPoint(chain.PointCount() - 1)
        for i in range(chain.PointCount()):
            point = chain.CPoint(i)
            a, b = sorted((previous, point), key=lambda p: p.y)
            for y in range(_ceil(a.y), _ceil(b.y)):
                x = a.x + (b.x - a.x) * (y * _STEP - a.y) / (b.y - a.y)
                rows[y].append(math.ceil(x / _STEP))
            previous = point
        for y, cuts in rows.items():
            cuts.sort()
            for start, end in zip(cuts[::2], cuts[1::2], strict=True):
                copper.update((x, y) for x in range(start, end))
    return copper


def _spread(distance: dict[_Cell, int], seeds: set[_Cell]) -> None:
    queue = deque(seeds.intersection(distance))
    for seed in queue:
        distance[seed] = 0
    while queue:
        x, y = queue.popleft()
        cost = distance[x, y] + 1
        for cell in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if distance.get(cell, 0) > cost:
                distance[cell] = cost
                queue.append(cell)


def _exclude(sites: set[_Cell], box: pcbnew.BOX2I) -> None:
    for y in range(_ceil(box.GetTop()), box.GetBottom() // _STEP + 1):
        for x in range(_ceil(box.GetLeft()), box.GetRight() // _STEP + 1):
            sites.discard((x, y))


def _sites(
    board: pcbnew.BOARD, outer: list[pcbnew.ZONE]
) -> tuple[set[_Cell], set[_Cell]]:
    bounds = outer[0].GetBoundingBox()
    bounds.Inflate(-_MM(_INSET))
    sites = {
        (x, y)
        for x in range(_ceil(bounds.GetLeft()), bounds.GetRight() // _STEP + 1)
        for y in range(_ceil(bounds.GetTop()), bounds.GetBottom() // _STEP + 1)
    }
    for box in _obstacles(board, tracks=False):
        _exclude(sites, box)
    seeds = set()
    for item in board.GetTracks():
        if isinstance(item, pcbnew.PCB_VIA):
            if item.GetNetname() == "GND":
                point = item.GetPosition()
                seeds.add((round(point.x / _STEP), round(point.y / _STEP)))
            box = item.GetBoundingBox()
            box.Inflate(_KEEPOUT)
            _exclude(sites, box)
        else:
            # Preserve openings next to diagonal tracks. Radius + default
            # clearance + 0.05 mm margin, rounded outwards.
            blocked = pcbnew.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(
                blocked, item.GetLayer(), _MM(0.5), _MM(0.003), pcbnew.ERROR_OUTSIDE
            )
            sites.difference_update(_mesh(blocked))
    return sites, seeds


def _reserve(cell: _Cell, sites: set[_Cell], seeds: set[_Cell]) -> pcbnew.VECTOR2I:
    seeds.add(cell)
    point = pcbnew.VECTOR2I(cell[0] * _STEP, cell[1] * _STEP)
    box = pcbnew.BOX2I(point, pcbnew.VECTOR2I(0, 0))
    box.Inflate(_KEEPOUT + _MM(0.3))
    _exclude(sites, box)
    return point


def _anchor_lobes(
    board: pcbnew.BOARD, sites: set[_Cell], seeds: set[_Cell]
) -> list[pcbnew.VECTOR2I]:
    # A short route through a thin neck can pass the length screen.
    # Prefer a site near the middle of each surviving region.
    extra = []
    for _, lobe in outer_lobes(board):
        available = sites & _mesh(lobe)
        if available:
            mid = lobe.BBox().Centre()
            center = mid.x / _STEP, mid.y / _STEP
            cell = min(available, key=lambda c: (math.dist(c, center), c))
            extra.append(_reserve(cell, sites, seeds))
    return extra


def _supplement(
    outer: list[pcbnew.ZONE], sites: set[_Cell], seeds: set[_Cell]
) -> list[pcbnew.VECTOR2I]:
    extra = []
    for zone in outer:
        copper = _mesh(zone.GetFilledPolysList(zone.GetLayer()))
        distance = dict.fromkeys(copper, len(copper) + 1)
        _spread(distance, seeds)
        # Visit distant ends first, sharing new holes between faces.
        for cell in sorted(sites & copper, key=lambda c: (-distance[c], c)):
            if cell not in sites or distance[cell] <= _LIMIT:
                continue
            extra.append(_reserve(cell, sites, seeds))
            _spread(distance, {cell})
    return extra


def stitch(board: pcbnew.BOARD) -> int:
    """Keep the existing regulator tab above GND and remove unconnected islands."""
    zones = {zone.GetZoneName(): zone for zone in board.Zones()}
    if any(name.startswith("outer-ground-") for name in zones):
        raise ValueError("outer ground already present")
    obstacles = _obstacles(board)
    positions = list(_locations(board, obstacles))
    outer = []
    zones["regulator-thermal-tab"].SetAssignedPriority(1)
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetZoneName("outer-ground-" + board.GetLayerName(layer))
        zone.SetUuid(_id(zone.GetZoneName()))
        zone.SetNet(board.FindNet("GND"))
        zone.SetLocalClearance(_MM(0.45))
        zone.SetMinThickness(_MM(0.2))
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        box = zones["ground-return"].GetBoundingBox()
        for x, y in (
            (box.GetLeft(), box.GetTop()),
            (box.GetRight(), box.GetTop()),
            (box.GetRight(), box.GetBottom()),
            (box.GetLeft(), box.GetBottom()),
        ):
            zone.AppendCorner(pcbnew.VECTOR2I(x, y), -1)
        board.Add(zone)
        outer.append(zone)
    _add(board, positions)
    sites, seeds = _sites(board, outer)
    # A through hole can ground a previously isolated finger on the
    # opposite side. Each pass consumes sites until no stitch remains.
    count = len(positions)
    while True:
        if not pcbnew.ZONE_FILLER(board).Fill(board.Zones()):
            raise ValueError("could not fill outer ground")
        extra = _supplement(outer, sites, seeds) or _anchor_lobes(board, sites, seeds)
        for zone in board.Zones():
            zone.UnFill()
        if not extra:
            return count
        _add(board, extra)
        count += len(extra)


def _add(board: pcbnew.BOARD, positions: list[pcbnew.VECTOR2I]) -> None:
    for point in positions:
        via = pcbnew.PCB_VIA(board)
        via.SetUuid(_id(f"{point.x}/{point.y}"))
        via.SetPosition(point)
        via.SetWidth(_MM(0.6))
        via.SetDrill(_MM(0.3))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetNet(board.FindNet("GND"))
        board.Add(via)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    candidate = pcbnew.LoadBoard(str(args.source))
    stitch(candidate)
    if not pcbnew.SaveBoard(str(args.output), candidate, aSkipSettings=True):
        parser.error("could not save candidate")
