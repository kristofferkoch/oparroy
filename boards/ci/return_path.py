"""Check selected signal centerlines against KiCad's saved adjacent plane fills."""

from __future__ import annotations

import pcbnew

_PLANES = {
    pcbnew.F_Cu: ("GND", pcbnew.In1_Cu),
    pcbnew.B_Cu: ("3V3", pcbnew.In2_Cu),
}
type _Point = tuple[str, int, int]


def _cells(box: pcbnew.BOX2I) -> list[tuple[int, int]]:
    pitch = pcbnew.FromMM(8)
    return [
        (x, y)
        for x in range(box.GetLeft() // pitch, box.GetRight() // pitch + 1)
        for y in range(box.GetTop() // pitch, box.GetBottom() // pitch + 1)
    ]


class _Gaps:
    """Index whole polygons by grid cell, preserving each polygon's holes."""

    def __init__(self, gaps: pcbnew.SHAPE_POLY_SET) -> None:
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
    return _Gaps(gaps)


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


def _crossing(
    track: pcbnew.PCB_TRACK,
    gaps: pcbnew.SHAPE_POLY_SET,
    layer: int,
    transitions: dict[_Point, pcbnew.PCB_VIA],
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
        via = transitions.get((track.GetNetname(), end.x, end.y))
        if via is not None:
            # CI uses 0.15 mm clearance. Bound the exception to the via
            # annulus plus 0.20 mm, including polygon rounding.
            via.TransformShapeToPolygon(
                masks,
                layer,
                pcbnew.FromMM(0.2),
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


def plane_crossings(board: pcbnew.BOARD, nets: set[str]) -> list[dict[str, object]]:
    """Report one witness per affected signal track or arc on a filled CI board."""
    tracks = [t for t in board.GetTracks() if t.GetNetname() in nets]
    transitions = _transitions(tracks)
    gaps = {side: _gaps(board, *ref) for side, ref in _PLANES.items()}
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
        issues.append(
            {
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
        )
    return sorted(
        issues,
        key=lambda item: (item["net"], item["layer"], item["start_mm"], item["end_mm"]),
    )
