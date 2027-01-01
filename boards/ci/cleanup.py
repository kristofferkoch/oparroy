"""Shorten unbranched outer-layer runs on the X035 signal snapshot."""

from __future__ import annotations

import math
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise

import pcbnew

from boards.ci.route_nets import ADC_NETS, SUPERVISOR_NETS, X035_SCAN_NETS

type Point = tuple[int, int, int]  # x, y, layer
type Graph = dict[Point, list[Edge]]
_FIXED = (
    X035_SCAN_NETS
    | SUPERVISOR_NETS
    | ADC_NETS
    | {"CABLE_A", "CABLE_B", "SEG0_A", "SEG0_B"}
)
_GAP = 155_000  # nm, 5 um above project clearance
_WINDOW = 9  # maximum number of consecutive copper items per trial
_MIN_SAVING = 100_000  # nm
_CELL = 3_000_000


@dataclass(eq=False)
class Edge:
    """A track or a through via between two outer-layer vertices."""

    item: pcbnew.PCB_TRACK
    a: Point
    b: Point
    width: int

    def other(self, point: Point) -> Point:
        """Return the endpoint opposite point."""
        return self.b if self.a == point else self.a


def _edge(t: pcbnew.PCB_TRACK) -> Edge:
    a, b = t.GetStart(), t.GetEnd()
    if isinstance(t, pcbnew.PCB_VIA):
        return Edge(t, (a.x, a.y, pcbnew.F_Cu), (a.x, a.y, pcbnew.B_Cu), 0)
    return Edge(t, (a.x, a.y, t.GetLayer()), (b.x, b.y, t.GetLayer()), t.GetWidth())


def _cells(box: pcbnew.BOX2I) -> Iterator[tuple[int, int]]:
    for x in range(box.GetLeft() // _CELL, box.GetRight() // _CELL + 1):
        for y in range(box.GetTop() // _CELL, box.GetBottom() // _CELL + 1):
            yield x, y


class _Index:
    def __init__(self, board: pcbnew.BOARD) -> None:
        self.cells: dict[tuple[int, int], dict[int, pcbnew.BOARD_CONNECTED_ITEM]] = (
            defaultdict(dict)
        )
        self.keepouts = [
            z.GetBoundingBox()
            for z in board.Zones()
            if z.GetIsRuleArea() and z.GetDoNotAllowTracks()
        ]

    def update(
        self, item: pcbnew.BOARD_CONNECTED_ITEM, *, remove: bool = False
    ) -> None:
        for cell in _cells(item.GetBoundingBox()):
            if remove:
                del self.cells[cell][id(item)]
            else:
                self.cells[cell][id(item)] = item

    def contacts(
        self, t: pcbnew.PCB_TRACK, skip: set[int], gap: int
    ) -> Iterator[pcbnew.BOARD_CONNECTED_ITEM]:
        box = t.GetBoundingBox()
        box.Inflate(gap)
        seen = skip.copy()
        layer = t.GetLayer()
        shape = t.GetEffectiveShape()
        for cell in _cells(box):
            for key, item in self.cells[cell].items():
                if key in seen:
                    continue
                seen.add(key)
                if (
                    isinstance(t, pcbnew.PCB_VIA) or item.IsOnLayer(layer)
                ) and shape.Collide(item.GetEffectiveShape(item.GetLayer()), gap):
                    yield item


def _paths(graph: Graph) -> Iterator[tuple[list[Point], list[Edge]]]:
    for start in sorted(graph):
        for first in graph[start]:
            path = []
            points = [start]
            edge = first
            width = 0
            for _ in range(_WINDOW):
                width = width or edge.width
                end = edge.other(points[-1])
                if end in points or edge.width not in (0, width):
                    break
                path.append(edge)
                points.append(end)
                if start < end and start[2] == end[2] and len(path) > 1:
                    yield points.copy(), path.copy()
                if len(graph[end]) != 2:  # noqa: PLR2004 — stop at forks and terminals
                    break
                a, b = graph[end]
                edge = a if b is edge else b


def _shortcuts(a: Point, b: Point) -> Iterator[list[Point]]:
    x, y, layer = a
    dx, dy = b[0] - x, b[1] - y
    d = min(abs(dx), abs(dy))
    if not d or abs(dx) == abs(dy):
        yield [a, b]
        return
    u, v = (d if dx > 0 else -d), (d if dy > 0 else -d)
    yield [a, (x + u, y + v, layer), b]
    yield [a, (b[0] - u, b[1] - v, layer), b]
    # Slide the diagonal toward the middle when a corner is blocked.
    sx, sy = dx - u, dy - v
    for fraction in (2, 1, 3):
        ox, oy = sx * fraction // 4, sy * fraction // 4
        yield [a, (x + ox, y + oy, layer), (x + ox + u, y + oy + v, layer), b]
        k = d * fraction // 4
        ox, oy = (k if dx > 0 else -k), (k if dy > 0 else -k)
        yield [a, (x + ox, y + oy, layer), (x + ox + sx, y + oy + sy, layer), b]


def _track(
    board: pcbnew.BOARD, net: pcbnew.NETINFO_ITEM, width: int, a: Point, b: Point
) -> pcbnew.PCB_TRACK:
    t = pcbnew.PCB_TRACK(board)
    t.SetNet(net)
    t.SetWidth(width)
    t.SetLayer(a[2])
    t.SetStart(pcbnew.VECTOR2I(*a[:2]))
    t.SetEnd(pcbnew.VECTOR2I(*b[:2]))
    return t


def _joins(track: pcbnew.PCB_TRACK, item: pcbnew.BOARD_CONNECTED_ITEM) -> bool:
    """Reject overlap and acute turns at a shortcut's old terminals."""
    if not isinstance(item, pcbnew.PCB_TRACK) or isinstance(item, pcbnew.PCB_VIA):
        return True
    a, b = _edge(track), _edge(item)
    for joint in (a.a, a.b):
        if joint in (b.a, b.b):
            x, y, _ = joint
            u, v, _ = a.other(joint)
            r, s, _ = b.other(joint)
            return (u - x) * (r - x) + (v - y) * (s - y) <= 0
    return False


def _terminal(item: pcbnew.BOARD_CONNECTED_ITEM, ends: tuple[Point, Point]) -> bool:
    return any(
        item.IsOnLayer(layer) and item.HitTest(pcbnew.VECTOR2I(x, y))
        for x, y, layer in ends
    )


def _legal(
    index: _Index,
    path: list[Edge],
    new: list[pcbnew.PCB_TRACK],
    ends: tuple[Point, Point],
) -> bool:
    skip = {id(e.item) for e in path}
    net = new[0].GetNetCode()
    for track in new:
        if any(track.GetBoundingBox().Intersects(box) for box in index.keepouts):
            return False
        for item in index.contacts(track, skip, _GAP):
            if (
                item.GetNetCode() != net
                or not _terminal(item, ends)
                or not _joins(track, item)
            ):
                return False
    # Mid-track taps and pads need not be vertices in the snapshot.
    for edge in path:
        for item in index.contacts(edge.item, skip, 0):
            if item.GetNetCode() == net and not _terminal(item, ends):
                return False
    return True


def _candidates(graph: Graph) -> Iterator[tuple[int, float, list[Point], list[Edge]]]:
    for points, path in _paths(graph):
        vias = sum(not e.width for e in path)
        dx, dy = sorted(
            abs(a - b) for a, b in zip(points[0][:2], points[-1][:2], strict=True)
        )
        saving = (
            sum(math.dist(e.a[:2], e.b[:2]) for e in path)
            - dy
            - (math.sqrt(2) - 1) * dx
        )
        if (vias and round(saving, 6) >= 0) or saving > _MIN_SAVING:
            yield vias, saving, points, path


def _graphs(board: pcbnew.BOARD, signals: set[str], index: _Index) -> dict[str, Graph]:
    graphs: dict[str, Graph] = defaultdict(lambda: defaultdict(list))
    for pad in board.GetPads():
        index.update(pad)
    for t in board.GetTracks():
        index.update(t)
        if (
            t.m_Uuid.AsString() in signals
            and t.GetNetname() not in _FIXED
            and not t.IsLocked()
        ):
            edge = _edge(t)
            graph = graphs[t.GetNetname()]
            graph[edge.a].append(edge)
            graph[edge.b].append(edge)
    return graphs


def cleanup(board: pcbnew.BOARD, signals: set[str]) -> dict[str, int]:
    """Only rewrite snapshot UUIDs. Keep widths, terminals and fixed copper."""
    eligible = signals.copy()
    totals: Counter[str] = Counter()
    # Each edit strictly reduces (via count, planar length). Earlier edits
    # can free space on a different net or expose a longer straight run.
    while changes := _sweep(board, eligible):
        totals.update(changes)
    return dict(totals)


def _sweep(board: pcbnew.BOARD, signals: set[str]) -> dict[str, int]:
    index = _Index(board)
    graphs = _graphs(board, signals, index)
    changes: dict[str, int] = defaultdict(int)
    for name, graph in sorted(graphs.items()):
        used: set[Edge] = set()
        for _, _, points, path in sorted(
            _candidates(graph), key=lambda c: (-c[0], -c[1], c[2])
        ):
            if used.intersection(path):
                continue
            width = max(e.width for e in path)
            for route in _shortcuts(points[0], points[-1]):
                if len(route) > len(points) or any(
                    math.dist(a, b) < _MIN_SAVING for a, b in pairwise(route)
                ):
                    continue
                new = [
                    _track(board, board.FindNet(name), width, a, b)
                    for a, b in pairwise(route)
                ]
                if not _legal(index, path, new, (points[0], points[-1])):
                    continue
                used.update(path)
                for e in path:
                    index.update(e.item, remove=True)
                    # Detach without Remove setting thisown=1, which drains
                    # SWIG's type capsule: https://github.com/swig/swig/issues/3600
                    board.RemoveNative(e.item)
                for i, t in enumerate(new):
                    key = f"oparroy/cleanup/{name}/{route}/{i}"
                    t.SetUuid(pcbnew.KIID(str(uuid.uuid5(uuid.NAMESPACE_URL, key))))
                    signals.add(t.m_Uuid.AsString())
                    board.Add(t)
                    index.update(t)
                changes[name] += 1
                break
    return dict(changes)
