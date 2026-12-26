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


@pytest.mark.parametrize("limit", [0, -1, float("nan"), float("inf")])
def test_invalid_budget(board: pcbnew.BOARD, limit: float) -> None:
    from boards.ci.emc import screen_x035  # noqa: PLC0415

    with pytest.raises(ValueError, match="positive finite"):
        screen_x035(board, cables_only=True, max_return_ohm=limit)
    with pytest.raises(ValueError, match="cables-only"):
        screen_x035(board, max_return_ohm=1)


def test_cable_model(board: pcbnew.BOARD, monkeypatch: pytest.MonkeyPatch) -> None:
    from boards.ci import cable_returns, emc  # noqa: PLC0415

    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetStart(pcbnew.VECTOR2I_MM(0, 0))
    edge.SetEnd(pcbnew.VECTOR2I_MM(240, 180))
    edge.SetWidth(pcbnew.FromMM(0.05))
    board.Add(edge)
    for x in (12, 20):
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(pcbnew.VECTOR2I_MM(x, 10))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetNet(board.FindNet("srclk"))
        board.Add(via)
    for layer, start, end in (
        (pcbnew.F_Cu, 9, 21),
        (pcbnew.B_Cu, 9, 13),
        (pcbnew.B_Cu, 19, 21),
    ):
        track = pcbnew.PCB_TRACK(board)
        track.SetLayer(layer)
        track.SetNet(board.FindNet("srclk"))
        track.SetWidth(pcbnew.FromMM(0.15))
        track.SetStart(pcbnew.VECTOR2I_MM(start, 10))
        track.SetEnd(pcbnew.VECTOR2I_MM(end, 10))
        board.Add(track)
    _cap(board, "C1", (20, 21))
    _cap(board, "C2", (21, 22), "5V")
    _cap(board, "C3", (20, 21))
    for fp in board.GetFootprints():
        fp.SetValue("100n")
        fp.SetDNP(fp.GetReference() == "C3")
    report: emc.ReturnReport = {
        "nets": ["srclk"],
        "transfers": transfer_distances(board, {"srclk"}, set()),
        "incomplete": [],
        "plane_crossings": [],
        "stitched_bridges": [],
        "transfer_limit_mm": 5,
        "violations": 3,
    }
    for row in report["transfers"]:
        row["too_far"] = True

    def fake(
        _ports: object,
        _caps: object,
        pairs: list[tuple[int, int]],
        *,
        frequencies: tuple[int, ...],
    ) -> list[list[float]]:
        samples = [1.0] * (len(frequencies) * len(cable_returns.model.ESL_NH))
        samples[-1] = (
            3 if frequencies[-1] > max(cable_returns.model.FREQUENCIES_MHZ) else 2
        )
        return [samples for _ in pairs]

    monkeypatch.setattr(cable_returns.model, "impedances", fake)
    cable_returns.evaluate(board, report, None)
    assert report["plane_model"]["bypasses"] == 1
    assert report["plane_model"]["unscored_indices"] == [2]
    assert report["violations"] == len(report["transfers"])
    cable_returns.evaluate(board, report, 2)
    assert report["violations"] == 1  # unpaired via
    cable_returns.evaluate(board, report, 2, sweep=True)
    assert report["plane_model"]["frequencies_mhz"] == tuple(range(10, 701, 10))
    assert report["violations"] == 2  # noqa: PLR2004
    cable_returns.evaluate(board, report, 1.5)
    assert report["violations"] == 2  # noqa: PLR2004 - one extra pair
    report["plane_crossings"] = [{"net": "srclk"}]
    cable_returns.evaluate(board, report, 100)
    assert report["plane_model"]["pairs"] == []
    assert report["violations"] == 1 + len(report["transfers"])
    report["plane_crossings"] = []
    report["incomplete"] = ["srclk"]
    cable_returns.evaluate(board, report, 100)
    assert report["plane_model"]["pairs"] == []
