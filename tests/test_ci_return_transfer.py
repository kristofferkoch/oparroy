"""Exercise reference-transfer estimates on real KiCad geometry."""

from __future__ import annotations

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci.return_transfer import transfer_distances  # noqa: E402


@pytest.fixture
def board() -> pcbnew.BOARD:
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    for name in ("srclk", "DATA", "3V3", "GND", "5V"):
        board.Add(pcbnew.NETINFO_ITEM(board, name))
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I_MM(10, 10))
    via.SetViaType(pcbnew.VIATYPE_THROUGH)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetNetCode(board.FindNet("srclk").GetNetCode())
    board.Add(via)
    return board


def _track(board: pcbnew.BOARD, layer: int, net: str = "srclk", y: int = 10) -> None:
    track = pcbnew.PCB_TRACK(board)
    track.SetLayer(layer)
    track.SetWidth(pcbnew.FromMM(0.2))
    track.SetStart(pcbnew.VECTOR2I_MM(9, y))
    track.SetEnd(pcbnew.VECTOR2I_MM(11, y))
    track.SetNetCode(board.FindNet(net).GetNetCode())
    board.Add(track)


def _cap(
    board: pcbnew.BOARD, ref: str, pads: tuple[int, int], supply: str = "3V3"
) -> None:
    footprint = pcbnew.FOOTPRINT(board)
    footprint.SetReference(ref)
    for x, net in zip(pads, (supply, "GND"), strict=True):
        pad = pcbnew.PAD(footprint)
        pad.SetPosition(pcbnew.VECTOR2I_MM(x, 10))
        pad.SetNetCode(board.FindNet(net).GetNetCode())
        footprint.Add(pad)
    board.Add(footprint)


def test_only_same_net_copper_touching_both_outer_faces_counts(
    board: pcbnew.BOARD,
) -> None:
    assert transfer_distances(board, {"srclk"}, set()) == []
    _track(board, pcbnew.F_Cu)
    _track(board, pcbnew.In1_Cu)
    _track(board, pcbnew.B_Cu, "DATA")
    _track(board, pcbnew.B_Cu, y=11)
    assert transfer_distances(board, {"srclk"}, set()) == []
    _track(board, pcbnew.B_Cu)
    assert transfer_distances(board, {"DATA"}, set()) == []
    assert transfer_distances(board, {"srclk"}, set()) == [
        {"net": "srclk", "position_mm": [10, 10], "distance_mm": None, "bypass": None}
    ]


def test_both_pad_distances_and_actual_supply_matter(board: pcbnew.BOARD) -> None:
    _track(board, pcbnew.F_Cu)
    _track(board, pcbnew.B_Cu)
    _cap(board, "C1", (11, 16))
    _cap(board, "C2", (14, 15))
    _cap(board, "C3", (11, 12), "5V")
    _cap(board, "C4", (11, 13))
    assert transfer_distances(board, {"srclk"}, {"C1", "C2", "C3"}) == [
        {"net": "srclk", "position_mm": [10, 10], "distance_mm": 5, "bypass": "C2"}
    ]
    assert transfer_distances(board, {"srclk"}, {"C3", "missing"})[0]["bypass"] is None


def test_scan_return_budget(board: pcbnew.BOARD) -> None:
    from boards.ci.emc import screen  # noqa: PLC0415
    from oparroy.dsl import DecouplingRule, LayoutRules  # noqa: PLC0415

    _track(board, pcbnew.F_Cu)
    _track(board, pcbnew.B_Cu)
    _cap(board, "C1", (11, 16))
    _cap(board, "C2", (14, 15))
    # A physically nearby component must also be a declared rail bypass.
    far = DecouplingRule("far", "C1", "U1", "3V3")
    near = DecouplingRule("near", "C2", "U2", "3V3")
    for caps, expected in (((), True), ((far,), True), ((far, near), False)):
        report = screen(board, LayoutRules(decoupling=caps))
        assert "srclk" in report["incomplete"]
        assert report["transfers"][0]["too_far"] is expected
        assert report["violations"] == len(report["plane_crossings"]) + int(expected)
    stitched = LayoutRules(stitching_capacitors=("C2",))
    assert screen(board, stitched)["transfers"][0]["too_far"] is False
