"""Exercise return paths on KiCad shapes with synthetic saved fills."""

from __future__ import annotations

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.return_path import plane_crossings  # noqa: E402


def _board() -> pcbnew.BOARD:
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    for name in ("GND", "3V3", "CLK", "OTHER"):
        board.Add(pcbnew.NETINFO_ITEM(board, name))
    return board


def _box(x: float, y: float, size: float) -> pcbnew.SHAPE_POLY_SET:
    shape = pcbnew.SHAPE_POLY_SET()
    shape.NewOutline()
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        shape.Append(pcbnew.VECTOR2I_MM(x + size * dx, y + size * dy))
    return shape


def _plane(
    board: pcbnew.BOARD, layer: int, net: str, slot: pcbnew.SHAPE_POLY_SET
) -> None:
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(board.FindNet(net))
    board.Add(zone)
    fill = _box(5, 5, 5)
    fill.BooleanSubtract(slot)
    zone.SetFilledPolysList(layer, fill)


def _run(board: pcbnew.BOARD, layer: int, *, arc: bool = False) -> None:
    track = pcbnew.PCB_ARC(board) if arc else pcbnew.PCB_TRACK(board)
    track.SetStart(pcbnew.VECTOR2I_MM(2, 5))
    track.SetEnd(pcbnew.VECTOR2I_MM(8, 5))
    if arc:
        track.SetMid(pcbnew.VECTOR2I_MM(5, 8))
    track.SetLayer(layer)
    track.SetNet(board.FindNet("CLK"))
    track.SetWidth(pcbnew.FromMM(0.2))
    board.Add(track)


@pytest.mark.parametrize(
    ("layer", "plane", "net", "y"),
    [
        (pcbnew.F_Cu, pcbnew.In1_Cu, "GND", 5),
        (pcbnew.B_Cu, pcbnew.In2_Cu, "3V3", 8),
    ],
)
def test_gap_between_covered_endpoints(
    layer: int, plane: int, net: str, y: int
) -> None:
    board = _board()
    _run(board, layer, arc=layer == pcbnew.B_Cu)
    _plane(board, plane, net, _box(5, y, 0.01))
    assert plane_crossings(board, {"OTHER"}) == []
    (issue,) = plane_crossings(board, {"CLK"})
    assert issue["reason"] == "plane_gap"
    assert issue["reference"] == net
    assert issue["reference_layer"] == board.GetLayerName(plane)
    assert issue["x_mm"] == pytest.approx(5, abs=0.011)
    assert issue["y_mm"] == pytest.approx(y, abs=0.011)


def test_missing_plane_and_unsupported_layer() -> None:
    board = _board()
    _run(board, pcbnew.In1_Cu)
    _run(board, pcbnew.B_Cu)
    assert {i["reason"] for i in plane_crossings(board, {"CLK"})} == {
        "missing_plane",
        "unsupported_layer",
    }


def test_only_same_net_transition_masks_a_small_antipad() -> None:
    board = _board()
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I_MM(2, 5))
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetNet(board.FindNet("OTHER"))
    board.Add(via)
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        _run(board, layer)
    _plane(board, pcbnew.In1_Cu, "GND", _box(2, 5, 0.45))
    _plane(board, pcbnew.In2_Cu, "3V3", _box(2, 5, 0.75))
    assert {i["layer"] for i in plane_crossings(board, {"CLK"})} == {"F.Cu", "B.Cu"}
    via.SetNet(board.FindNet("CLK"))
    assert [i["layer"] for i in plane_crossings(board, {"CLK"})] == ["B.Cu"]


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "one anchor",
        "wrong net",
        "opposite",
        "far",
        "broken strip",
        "broken leg",
        "second hole",
        "island",
        "back",
    ],
)
def test_stitched_return_requires_continuous_copper(fault: str) -> None:
    board = _board()
    _run(board, pcbnew.B_Cu if fault == "back" else pcbnew.F_Cu)
    hole = _box(5, 5, 0.2)
    if fault == "broken leg":
        hole.BooleanAdd(_box(4, 5.3, 0.01))
    if fault == "second hole":
        hole.BooleanAdd(_box(7, 5, 0.1))
    if fault == "island":
        ring = _box(4, 5.3, 0.5)
        ring.BooleanSubtract(_box(4, 5.3, 0.45))
        hole.BooleanAdd(ring)
    _plane(board, pcbnew.In1_Cu, "GND", hole)
    _plane(board, pcbnew.In2_Cu, "3V3", hole)
    _plane(
        board, pcbnew.F_Cu, "GND", _box(5, 5.7 if fault == "broken strip" else 5, 0.01)
    )
    for second, x in enumerate((4, 6)):
        via = pcbnew.PCB_VIA(board)
        y = 6.5 if fault == "far" else 5.7
        if second and fault == "opposite":
            y = 4.3
        via.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        via.SetWidth(pcbnew.FromMM(0.6))
        via.SetDrill(pcbnew.FromMM(0.3))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetNet(board.FindNet("3V3" if fault == "wrong net" else "GND"))
        board.Add(via)
        if fault == "one anchor":
            break
    stitched: list[dict[str, object]] = []
    issues = plane_crossings(board, {"CLK"}, stitched=stitched)
    if fault == "none":
        assert not issues
        assert stitched[0]["via_pair_mm"] == [(4, 5.7), (6, 5.7)]
    else:
        assert not stitched
        assert len(issues) == 1


def test_bent_escape_masks_only_its_own_antipad() -> None:
    board = _board()
    _run(board, pcbnew.B_Cu)
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I_MM(2, 5))
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetNet(board.FindNet("CLK"))
    board.Add(via)
    _plane(board, pcbnew.In2_Cu, "3V3", _box(2, 5, 0.45))
    _plane(board, pcbnew.In1_Cu, "GND", _box(2, 5, 0.35))
    for start, end in (
        ((2, 5), (2.1, 5.1)),
        ((2.1, 5.1), (2.25, 5.1)),
        ((2.25, 5.1), (5, 5.1)),
    ):
        segment = pcbnew.PCB_TRACK(board)
        segment.SetLayer(pcbnew.F_Cu)
        segment.SetNet(board.FindNet("CLK"))
        segment.SetStart(pcbnew.VECTOR2I_MM(*start))
        segment.SetEnd(pcbnew.VECTOR2I_MM(*end))
        segment.SetWidth(pcbnew.FromMM(0.2))
        board.Add(segment)
    assert plane_crossings(board, {"CLK"}) == []
    segment.SetStart(pcbnew.VECTOR2I_MM(2.25, 4.9))
    assert len(plane_crossings(board, {"CLK"})) == 1


@pytest.mark.parametrize("diagonal", [True, False])
def test_unsplit_tee_at_via(*, diagonal: bool) -> None:
    board = _board()
    _run(board, pcbnew.B_Cu)
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I_MM(2, 5))
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetNet(board.FindNet("CLK"))
    board.Add(via)
    _plane(board, pcbnew.In2_Cu, "3V3", _box(2, 5, 0.35))
    _plane(board, pcbnew.In1_Cu, "GND", _box(2, 5, 0.35))
    y = 5.1 if diagonal else 5
    for start, end in (((3, 6 if diagonal else 5), (2, 5)), ((2.1, y), (2.1, 8))):
        branch = pcbnew.PCB_TRACK(board)
        branch.SetLayer(pcbnew.F_Cu)
        branch.SetNet(board.FindNet("CLK"))
        branch.SetWidth(pcbnew.FromMM(0.15))
        branch.SetStart(pcbnew.VECTOR2I_MM(*start))
        branch.SetEnd(pcbnew.VECTOR2I_MM(*end))
        board.Add(branch)
    assert not plane_crossings(board, {"CLK"})
    branch.SetStart(pcbnew.VECTOR2I_MM(2.1, y + 0.2))
    assert len(plane_crossings(board, {"CLK"})) == 1


@pytest.mark.parametrize("positions", [(5,), (4.65, 5.35), (5.35, 4.65)])
def test_vias_inside_unsplit_tracks(positions: tuple[float, ...]) -> None:
    board = _board()
    _run(board, pcbnew.F_Cu)
    _run(board, pcbnew.B_Cu)
    holes = pcbnew.SHAPE_POLY_SET()
    for x in positions:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(pcbnew.VECTOR2I_MM(x, 5))
        via.SetWidth(pcbnew.FromMM(0.6))
        via.SetDrill(pcbnew.FromMM(0.3))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetNet(board.FindNet("CLK"))
        board.Add(via)
        holes.BooleanAdd(_box(x, 5, 0.34))
    branch = pcbnew.PCB_TRACK(board)
    branch.SetLayer(pcbnew.F_Cu)
    branch.SetNet(board.FindNet("CLK"))
    branch.SetWidth(pcbnew.FromMM(0.15))
    branch.SetStart(pcbnew.VECTOR2I_MM(5, 5))
    branch.SetEnd(pcbnew.VECTOR2I_MM(7, 7))
    board.Add(branch)
    _plane(board, pcbnew.In2_Cu, "3V3", holes)
    holes.BooleanAdd(_box(7, 5, 0.05))
    _plane(board, pcbnew.In1_Cu, "GND", holes)
    (issue,) = plane_crossings(board, {"CLK"})
    assert issue["x_mm"] == pytest.approx(7, abs=0.06)
