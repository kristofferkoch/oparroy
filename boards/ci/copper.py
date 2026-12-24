"""Screen both ends of the exposed cable and bottlenecks in KiCad's filled zones."""

from __future__ import annotations

import pcbnew

_MM = pcbnew.FromMM
type _Point = tuple[int, int]


def _xy(point: pcbnew.VECTOR2I) -> _Point:
    return point.x, point.y


def _plane(board: pcbnew.BOARD, layer: int, net: str) -> pcbnew.SHAPE_POLY_SET:
    # Union reconstructs holes in KiCad's fractured outlines before erosion.
    fill = pcbnew.SHAPE_POLY_SET()
    for zone in board.Zones():
        if (
            zone.IsOnLayer(layer)
            and not zone.GetIsRuleArea()
            and zone.GetNetname() == net
        ):
            fill.BooleanAdd(zone.GetFilledPolysList(layer))
    return fill


def _direct_ground(
    board: pcbnew.BOARD, pad: pcbnew.PAD, plane: pcbnew.SHAPE_POLY_SET
) -> bool:
    # Require a short dedicated track even when the outer pour also touches
    # the pad. A nearby via across a slot cannot substitute for the escape.
    origin = _xy(pad.GetPosition())
    ends = set()
    for item in board.GetTracks():
        if item.GetNetname() != "GND" or not item.IsOnLayer(pcbnew.F_Cu):
            continue
        if isinstance(item, pcbnew.PCB_VIA | pcbnew.PCB_ARC):
            continue
        points = {_xy(item.GetStart()), _xy(item.GetEnd())}
        if origin in points and item.GetLength() <= _MM(2):
            ends.update(points - {origin})
    return any(
        isinstance(via, pcbnew.PCB_VIA)
        and via.GetNetname() == "GND"
        and via.IsOnLayer(pcbnew.F_Cu)
        and via.IsOnLayer(pcbnew.In1_Cu)
        and _xy(via.GetPosition()) in ends
        and plane.Contains(via.GetPosition())
        for via in board.GetTracks()
    )


def _first_clamp(
    tracks: list[pcbnew.PCB_TRACK], connector: pcbnew.PAD, clamp: pcbnew.PAD
) -> bool:
    # A mid-track T junction has no shared endpoint. Compare real copper
    # against the complete feed and connector land as well as the centreline.
    source, target = _xy(connector.GetPosition()), _xy(clamp.GetPosition())
    feeds = [
        t
        for t in tracks
        if not isinstance(t, pcbnew.PCB_VIA | pcbnew.PCB_ARC)
        and t.GetLayer() == pcbnew.F_Cu
        and {_xy(t.GetStart()), _xy(t.GetEnd())} == {source, target}
    ]
    if len(feeds) != 1 or feeds[0].GetLength() > _MM(6):
        return False
    feed = feeds[0].GetEffectiveShape()
    land = connector.GetEffectiveShape(pcbnew.F_Cu)
    for track in tracks:
        if track is feeds[0] or not track.IsOnLayer(pcbnew.F_Cu):
            continue
        shape = track.GetEffectiveShape(pcbnew.F_Cu)
        if land.Collide(shape):
            return False
        if feed.Collide(shape) and target not in (
            _xy(track.GetStart()),
            _xy(track.GetEnd()),
        ):
            return False
    return True


def _inline(
    tracks: list[pcbnew.PCB_TRACK], connector: _Point, resistor: _Point
) -> bool:
    # The J3 inputs have a single path to their series resistors. Consume
    # every trace once and reject shortcuts between non-adjacent tracks.
    if any(
        isinstance(t, pcbnew.PCB_VIA | pcbnew.PCB_ARC) or t.GetLayer() != pcbnew.F_Cu
        for t in tracks
    ):
        return False
    route = []
    point = connector
    remaining = list(tracks)
    while remaining:
        outgoing = [
            t for t in remaining if point in (_xy(t.GetStart()), _xy(t.GetEnd()))
        ]
        if len(outgoing) != 1:
            return False
        track = outgoing[0]
        remaining.remove(track)
        a, b = _xy(track.GetStart()), _xy(track.GetEnd())
        point = b if point == a else a
        if any(
            track.GetEffectiveShape().Collide(t.GetEffectiveShape()) for t in route[:-1]
        ):
            return False
        route.append(track)
    return point == resistor


def _cable(  # noqa: PLR0913
    board: pcbnew.BOARD,
    plane: pcbnew.SHAPE_POLY_SET,
    net: str,
    tvs: str,
    resistor: str | None = None,
    *,
    connector: str | None = None,
) -> list[str]:
    if connector is None:
        connector = "J3" if resistor else "J1"
    pads = [pad for pad in board.GetPads() if pad.GetNetname() == net]
    by_ref = {pad.GetParentFootprint().GetReference(): pad for pad in pads}
    if connector not in by_ref or tvs not in by_ref:
        return [f"{net} must connect {connector} to {tvs}"]
    tracks = [t for t in board.GetTracks() if t.GetNetname() == net]
    issues = []
    start = by_ref[connector]
    if not _first_clamp(tracks, start, by_ref[tvs]):
        issues.append(
            f"{net} needs direct F.Cu {connector} → {tvs} (≤6 mm) before branching"
        )
    if resistor and (
        len(pads) != len((connector, tvs, resistor))
        or resistor not in by_ref
        or not _inline(
            tracks, _xy(start.GetPosition()), _xy(by_ref[resistor].GetPosition())
        )
    ):
        issues.append(f"{net} requires an unbranched F.Cu path to {resistor}")
    grounds = [
        p for p in board.FindFootprintByReference(tvs).Pads() if p.GetNetname() == "GND"
    ]
    if len(grounds) != 1 or not _direct_ground(board, grounds[0], plane):
        issues.append(f"{tvs} needs a direct ≤2 mm escape to an In1.Cu GND via")
    return issues


def _lobes(fill: pcbnew.SHAPE_POLY_SET, radius: int) -> list[pcbnew.SHAPE_POLY_SET]:
    # A disc with diameter equal to the minimum throat must be able to
    # traverse the plane. Ignore sub-mm² remnants between antipads.
    core = pcbnew.SHAPE_POLY_SET(fill)
    core.Deflate(radius, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, _MM(0.005))
    lobes = (
        pcbnew.SHAPE_POLY_SET(core.CPolygon(i)) for i in range(core.OutlineCount())
    )
    return [lobe for lobe in lobes if lobe.Area() >= _MM(1) ** 2]


def _location(lobe: pcbnew.SHAPE_POLY_SET) -> str:
    box = lobe.BBox()
    x, y = pcbnew.ToMM(box.GetOrigin())
    return f"{lobe.Area() / _MM(1) ** 2:.2f} mm² lobe near ({x:.2f}, {y:.2f}) mm"


def _inner_issues(fill: pcbnew.SHAPE_POLY_SET, name: str) -> list[str]:
    # Keep one main region at the nominal 0.50 mm power trace width.
    lobes = _lobes(fill, _MM(0.25))
    if not lobes:
        return [f"{name} lacks a filled plane"]
    lobes.sort(key=lambda lobe: lobe.Area(), reverse=True)
    return [f"{name} {_location(lobe)} lacks a 0.50 mm path" for lobe in lobes[1:]]


def outer_lobes(board: pcbnew.BOARD) -> list[tuple[int, pcbnew.SHAPE_POLY_SET]]:
    """Return eroded outer GND lobes ≥1 mm² without a local In1.Cu stitch.

    Report KiCad layer IDs and the residual copper polygons for placement.
    A 0.30 mm throat is 1.5 times the outer fill's minimum copper width.
    A plated pad or via can anchor a lobe even at the edge removed by erosion.
    """
    gnd = _plane(board, pcbnew.In1_Cu, "GND")
    barrels = [
        item
        for item in (*board.GetTracks(), *board.GetPads())
        if isinstance(item, pcbnew.PCB_VIA | pcbnew.PAD)
        and item.GetNetname() == "GND"
        and item.IsOnLayer(pcbnew.In1_Cu)
        and gnd.Contains(item.GetPosition())
    ]
    radius = _MM(0.15)
    result = []
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        anchors = [item.GetPosition() for item in barrels if item.IsOnLayer(layer)]
        for lobe in _lobes(_plane(board, layer, "GND"), radius):
            box = lobe.BBox(radius)
            if not any(
                box.Contains(pos) and lobe.Contains(pos, -1, radius) for pos in anchors
            ):
                result.append((layer, lobe))
    return result


def stitching_issues(board: pcbnew.BOARD, references: tuple[str, ...]) -> list[str]:
    """Require both stitching lands to reach their actual reference fills."""
    planes = {"GND": pcbnew.In1_Cu, "3V3": pcbnew.In2_Cu}
    fills = {net: _plane(board, layer, net) for net, layer in planes.items()}
    vias = set()
    links = []
    for item in board.GetTracks():
        net = item.GetNetname()
        if net not in planes or not item.IsOnLayer(pcbnew.F_Cu):
            continue
        if isinstance(item, pcbnew.PCB_VIA):
            if item.IsOnLayer(planes[net]) and fills[net].Contains(item.GetPosition()):
                vias.add((net, _xy(item.GetPosition())))
        elif not isinstance(item, pcbnew.PCB_ARC) and item.GetLength() <= _MM(1.5):
            links.append((net, _xy(item.GetStart()), _xy(item.GetEnd())))
    served = {
        (net, origin)
        for net, a, b in links
        for origin, end in ((a, b), (b, a))
        if (net, end) in vias
    }
    issues = []
    for ref in references:
        cap = board.FindFootprintByReference(ref)
        pads = list(cap.Pads()) if cap else []
        if sorted(pad.GetNetname() for pad in pads) != ["3V3", "GND"]:
            issues.append(f"{ref} needs 3V3 and GND lands")
            continue
        for pad in pads:
            net = pad.GetNetname()
            # KiCad's mm conversion can truncate a pad centre by 1 nm.
            x, y = _xy(pad.GetPosition())
            if not any(
                (net, (x + dx, y + dy)) in served
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
            ):
                issues.append(
                    f"{ref}.{pad.GetNumber()} needs a direct ≤1.5 mm escape to {net}"
                )
    return issues


def ac_cable_issues(board: pcbnew.BOARD, refs: dict[str, str]) -> list[str]:
    """Both AC faces have probe branches beyond the external clamps."""
    plane = _plane(board, pcbnew.In1_Cu, "GND")
    issues = []
    for net, connector, tvs in (
        ("SEG0_A", "J0", "SUP/AC/D2"),
        ("SEG0_B", "J0", "SUP/AC/D4"),
        ("CABLE_A", "T0/J1", "T0/AC/D3"),
        ("CABLE_B", "T0/J1", "T0/AC/D1"),
    ):
        issues.extend(_cable(board, plane, net, refs[tvs], connector=refs[connector]))
    return issues


def copper_issues(board: pcbnew.BOARD, refs: dict[str, str] | None = None) -> list[str]:
    """Check fixed TVS escapes and screen plane necks on a refilled CI board."""
    gnd = _plane(board, pcbnew.In1_Cu, "GND")
    if refs is not None and "SUP/RP1" in refs:
        issues = ac_cable_issues(board, refs)
    else:
        issues = _cable(board, gnd, "SEG0_A", "D1")
        issues.extend(_cable(board, gnd, "SEG0_B", "D2"))
        issues.extend(_cable(board, gnd, "CABLE_A", "D3", "R96"))
        issues.extend(_cable(board, gnd, "CABLE_B", "D4", "R99"))
    issues.extend(_inner_issues(gnd, "In1.Cu GND"))
    issues.extend(_inner_issues(_plane(board, pcbnew.In2_Cu, "3V3"), "In2.Cu 3V3"))
    for layer, lobe in outer_lobes(board):
        if lobe.Area() >= 10 * _MM(1) ** 2:
            issues.append(
                f"{board.GetLayerName(layer)} GND {_location(lobe)} "
                "lacks a 0.30 mm path to a stitch"
            )
    return issues
