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
