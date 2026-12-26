"""Check selected signal centerlines against KiCad's saved adjacent plane fills."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, pairwise

import pcbnew

_PLANES = {
    pcbnew.F_Cu: ("GND", pcbnew.In1_Cu),
    pcbnew.B_Cu: ("3V3", pcbnew.In2_Cu),
}
type _Point = tuple[str, int, int]
type _Masks = dict[tuple[int, _Point], list[pcbnew.PCB_VIA]]
_ANTIPAD = pcbnew.FromMM(0.2)


def _cells(box: pcbnew.BOX2I) -> list[tuple[int, int]]:
    pitch = pcbnew.FromMM(8)
    return [
        (x, y)
        for x in range(box.GetLeft() // pitch, box.GetRight() // pitch + 1)
        for y in range(box.GetTop() // pitch, box.GetBottom() // pitch + 1)
    ]


class _Gaps:
    """Index whole polygons by grid cell, preserving each polygon's holes."""

    def __init__(self, gaps: pcbnew.SHAPE_POLY_SET, islands: int) -> None:
        self.single_island = islands == 1
        self.gaps = gaps
        self.cells: dict[tuple[int, int], list[int]] = {}
        for index in range(gaps.OutlineCount()):
            for cell in _cells(gaps.COutline(index).BBox()):
                self.cells.setdefault(cell, []).append(index)

    def near(self, track: pcbnew.PCB_TRACK) -> pcbnew.SHAPE_POLY_SET:
        local = pcbnew.SHAPE_POLY_SET()
        for index in {
            i
            for cell in _cells(track.GetBoundingBox())
            for i in self.cells.get(cell, [])
        }:
            local.AddPolygon(self.gaps.CPolygon(index))
        return local


def _gaps(board: pcbnew.BOARD, net: str, layer: int) -> _Gaps | None:
    fill = pcbnew.SHAPE_POLY_SET()
    for zone in board.Zones():
        if (
            not zone.GetIsRuleArea()
            and zone.GetNetname() == net
            and zone.IsOnLayer(layer)
        ):
            fill.BooleanAdd(zone.GetFilledPolysList(layer))
    if not fill.Area():
        return None
    # Include the entire routed area, even tracks outside the board outline.
    box = board.ComputeBoundingBox()
    box.Inflate(pcbnew.FromMM(1))
    gaps = pcbnew.SHAPE_POLY_SET()
    gaps.NewOutline()
    for x, y in (
        (box.GetLeft(), box.GetTop()),
        (box.GetRight(), box.GetTop()),
        (box.GetRight(), box.GetBottom()),
        (box.GetLeft(), box.GetBottom()),
    ):
        gaps.Append(x, y)
    gaps.BooleanSubtract(fill)
    return _Gaps(gaps, fill.OutlineCount())


def _split_at_vias(tracks: list[pcbnew.PCB_TRACK]) -> list[pcbnew.PCB_TRACK]:
    """Expose exact same-net via centres on straight runs without editing copper."""
    centres: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for via in tracks:
        if isinstance(via, pcbnew.PCB_VIA):
            pos = via.GetPosition()
            centres[via.GetNetname()].add((pos.x, pos.y))
    result = []
    for track in tracks:
        if isinstance(track, (pcbnew.PCB_VIA, pcbnew.PCB_ARC)):
            result.append(track)
            continue
        a, b = track.GetStart(), track.GetEnd()
        lo, hi = sorted(((a.x, a.y), (b.x, b.y)))
        dx, dy = hi[0] - lo[0], hi[1] - lo[1]
        inside = sorted(
            pt
            for pt in centres[track.GetNetname()]
            if lo < pt < hi and (pt[0] - lo[0]) * dy == (pt[1] - lo[1]) * dx
        )
        if not inside:
            result.append(track)
            continue
        for start, end in pairwise([lo, *inside, hi]):
            piece = track.Duplicate()
            piece.SetStart(pcbnew.VECTOR2I(*start))
            piece.SetEnd(pcbnew.VECTOR2I(*end))
            result.append(piece)
    return result


def _transitions(tracks: list[pcbnew.PCB_TRACK]) -> dict[_Point, pcbnew.PCB_VIA]:
    """Require same-net tracks terminating on both sides of a through via."""
    ends: dict[_Point, set[int]] = {}
    vias = {}
    for track in tracks:
        net = track.GetNetname()
        if isinstance(track, pcbnew.PCB_VIA):
            pos = track.GetPosition()
            if track.IsOnLayer(pcbnew.F_Cu) and track.IsOnLayer(pcbnew.B_Cu):
                vias[net, pos.x, pos.y] = track
        else:
            for point in (track.GetStart(), track.GetEnd()):
                ends.setdefault((net, point.x, point.y), set()).add(track.GetLayer())
    return {
        key: via for key, via in vias.items() if _PLANES.keys() <= ends.get(key, set())
    }


def _escape_links(
    tracks: list[pcbnew.PCB_TRACK],
) -> dict[tuple[int, _Point], list[_Point]]:
    """Split straight centerlines virtually at exact same-layer, same-net tees."""
    groups: dict[tuple[int, str], list[tuple[_Point, _Point]]] = defaultdict(list)
    for track in tracks:
        if isinstance(track, (pcbnew.PCB_VIA, pcbnew.PCB_ARC)):
            continue
        start, end = track.GetStart(), track.GetEnd()
        net = track.GetNetname()
        groups[track.GetLayer(), net].append(
            ((net, start.x, start.y), (net, end.x, end.y))
        )

    links: dict[tuple[int, _Point], list[_Point]] = defaultdict(list)
    for (layer, _), segments in groups.items():
        ends = {point for pair in segments for point in pair}
        for a, b in segments:
            lo, hi = sorted((a, b))
            dx, dy = hi[1] - lo[1], hi[2] - lo[2]
            # Lexicographic order is monotone along a line, including verticals.
            chain = sorted(
                pt
                for pt in ends
                if lo <= pt <= hi and (pt[1] - lo[1]) * dy == (pt[2] - lo[2]) * dx
            )
            for start_pt, end_pt in pairwise(chain):
                links[layer, start_pt].append(end_pt)
                links[layer, end_pt].append(start_pt)
    return links


def _escape_masks(tracks: list[pcbnew.PCB_TRACK]) -> _Masks:
    """Follow connected straight escape segments inside the same antipad."""
    links = _escape_links(tracks)
    masks: _Masks = {}
    for key, via in _transitions(tracks).items():
        for layer in _PLANES:
            radius = via.GetWidth(layer) // 2 + _ANTIPAD
            visited = set()
            pending = [key]
            while pending:
                point = pending.pop()
                if point in visited:
                    continue
                visited.add(point)
                masks.setdefault((layer, point), []).append(via)
                pending.extend(
                    other
                    for other in links.get((layer, point), [])
                    if (other[1] - key[1]) ** 2 + (other[2] - key[2]) ** 2 <= radius**2
                )
    return masks


def _crossing(
    track: pcbnew.PCB_TRACK,
    gaps: pcbnew.SHAPE_POLY_SET,
    layer: int,
    transitions: _Masks,
) -> pcbnew.VECTOR2I | None:
    # Narrow the KiCad shape to a 1 nm radius, preserving true arc geometry.
    center = track.Duplicate()
    center.SetWidth(2)
    shape = center.GetEffectiveShape()
    point = pcbnew.VECTOR2I()
    if not gaps.Collide(shape, 0, None, point):
        return None
    masks = pcbnew.SHAPE_POLY_SET()
    for end in (track.GetStart(), track.GetEnd()):
        key = (track.GetLayer(), (track.GetNetname(), end.x, end.y))
        for via in transitions.get(key, []):
            # CI uses 0.15 mm clearance. Bound the exception to the via
            # annulus plus 0.20 mm, including polygon rounding.
            via.TransformShapeToPolygon(
                masks,
                layer,
                _ANTIPAD,
                pcbnew.FromMM(0.002),
                pcbnew.ERROR_OUTSIDE,
            )
    if not masks.OutlineCount():
        return point
    remaining = pcbnew.SHAPE_POLY_SET()
    remaining.BooleanSubtract(gaps, masks)
    return point if remaining.Collide(shape, 0, None, point) else None


def _mm(point: pcbnew.VECTOR2I) -> tuple[float, float]:
    return pcbnew.ToMM(point.x), pcbnew.ToMM(point.y)


def _path(start: pcbnew.VECTOR2I, end: pcbnew.VECTOR2I) -> pcbnew.PCB_TRACK:
    """Probe for a continuous 0.15 mm strip of filled copper."""
    probe = pcbnew.PCB_TRACK(None)
    probe.SetStart(start)
    probe.SetEnd(end)
    probe.SetWidth(pcbnew.FromMM(0.15))
    return probe


def _anchors(
    track: pcbnew.PCB_TRACK,
    point: pcbnew.VECTOR2I,
    vias: list[pcbnew.VECTOR2I],
    plane: _Gaps,
) -> list[tuple[pcbnew.VECTOR2I, pcbnew.VECTOR2I, float]]:
    """Project nearby stitches onto the extended line through the track."""
    anchors = []
    start = track.GetStart()
    delta = track.GetEnd() - start
    length = delta.EuclideanNorm()
    if not length:
        return anchors
    for via in vias:
        offset = delta.Cross(via - start) / length
        if (
            abs(offset) > pcbnew.FromMM(1)
            or abs(delta.Dot(via - point)) > pcbnew.FromMM(2) * length
        ):
            continue
        fraction = delta.Dot(via - start) / delta.SquaredEuclideanNorm()
        foot = start + pcbnew.VECTOR2I(
            round(fraction * delta.x), round(fraction * delta.y)
        )
        leg = _path(via, foot)
        if not plane.near(leg).Collide(leg.GetEffectiveShape()):
            anchors.append((via, foot, offset))
    return anchors


@dataclass
class _Stitches:
    vias: list[pcbnew.VECTOR2I]
    plane: _Gaps
    front: _Gaps


def _bridge(
    track: pcbnew.PCB_TRACK,
    point: pcbnew.VECTOR2I,
    stitches: _Stitches,
    transitions: _Masks,
) -> list[tuple[float, float]] | None:
    """Require two In1 anchors and an unbroken coplanar GND strip."""
    if isinstance(track, pcbnew.PCB_ARC) or not stitches.plane.single_island:
        return None
    anchors = _anchors(track, point, stitches.vias, stitches.plane)
    for (a, left, side_a), (b, right, side_b) in combinations(anchors, 2):
        strip = _path(a, b)
        if side_a * side_b <= 0 or stitches.front.near(strip).Collide(
            strip.GetEffectiveShape()
        ):
            continue
        # Credit only the span between the two perpendicular projections.
        # Any other void on the same segment must still fail.
        if left == right:
            continue
        normal = (right - left).Perpendicular().Resize(pcbnew.FromMM(0.05))
        span = pcbnew.SHAPE_POLY_SET()
        span.NewOutline()
        for corner in (left + normal, left - normal, right - normal, right + normal):
            span.Append(corner)
        remaining = stitches.plane.near(track)
        remaining.BooleanSubtract(span)
        if _crossing(track, remaining, pcbnew.In1_Cu, transitions) is None:
            return [_mm(a), _mm(b)]
    return None


def plane_crossings(
    board: pcbnew.BOARD,
    nets: set[str],
    *,
    stitched: list[dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    """Report one witness per affected signal track or arc on a filled CI board."""
    tracks = [t for t in board.GetTracks() if t.GetNetname() in nets]
    tracks = _split_at_vias(tracks)
    transitions = _escape_masks(tracks)
    gaps = {side: _gaps(board, *ref) for side, ref in _PLANES.items()}
    front = _gaps(board, "GND", pcbnew.F_Cu)
    vias = [
        v.GetPosition()
        for v in board.GetTracks()
        if isinstance(v, pcbnew.PCB_VIA)
        and v.GetNetname() == "GND"
        and v.IsOnLayer(pcbnew.F_Cu)
        and v.IsOnLayer(pcbnew.In1_Cu)
    ]
    vias.sort(key=_mm)
    plane = gaps[pcbnew.F_Cu]
    stitches = (
        _Stitches(vias, plane, front)
        if plane is not None and front is not None
        else None
    )
    issues = []
    for track in tracks:
        if isinstance(track, pcbnew.PCB_VIA):
            continue
        side = track.GetLayer()
        point = track.GetStart()
        reason = "unsupported_layer"
        net = reference = None
        if side in _PLANES:
            net, layer = _PLANES[side]
            reference = board.GetLayerName(layer)
            reason = "missing_plane"
            if (voids := gaps[side]) is not None:
                point = _crossing(track, voids.near(track), layer, transitions)
                if point is None:
                    continue
                reason = "plane_gap"
        x, y = _mm(point)
        issue: dict[str, object] = {
            "net": track.GetNetname(),
            "layer": board.GetLayerName(side),
            "reference": net,
            "reference_layer": reference,
            "reason": reason,
            "x_mm": x,
            "y_mm": y,
            "start_mm": _mm(track.GetStart()),
            "end_mm": _mm(track.GetEnd()),
        }
        if (
            side == pcbnew.F_Cu
            and stitches is not None
            and (pair := _bridge(track, point, stitches, transitions))
        ):
            if stitched is not None:
                stitched.append({**issue, "via_pair_mm": pair})
            continue
        issues.append(issue)
    return sorted(
        issues,
        key=lambda item: (item["net"], item["layer"], item["start_mm"], item["end_mm"]),
    )
