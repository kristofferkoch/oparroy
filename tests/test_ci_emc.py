"""Exercise the return-path rules through the actual CI-board score."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.emc import SCAN_NETS, SUPERVISOR_NETS, screen  # noqa: E402
from design.ci_layout import ci_rules  # noqa: E402

_CI = Path(__file__).resolve().parents[1] / "boards" / "ci"


def test_committed_signal_returns() -> None:
    board = pcbnew.LoadBoard(str(_CI / "oparroy-ci.kicad_pcb"))
    rules = ci_rules(json.loads((_CI / "placement-map.json").read_text()))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
    report = screen(board, rules)
    assert report["violations"] == 0, report
    # Placement may leave a net entirely unrouted. A partial net must fail.
    present = {t.GetNetname() for t in board.GetTracks()}
    assert set(report["incomplete"]) == (SCAN_NETS | SUPERVISOR_NETS) - present
    names = {pad.GetNetname() for pad in board.GetPads()}
    assert names >= SCAN_NETS | SUPERVISOR_NETS
    assert {name for name in names if name.startswith("PLANE/chain_")} <= SCAN_NETS


def test_scan_clock_requires_every_receiver() -> None:
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    board.Add(pcbnew.NETINFO_ITEM(board, "srclk"))
    rules = ci_rules(json.loads((_CI / "placement-map.json").read_text()))
    # A complete branch must not hide a disconnected receiver.
    for x in (1, 5, 10):
        footprint = pcbnew.FOOTPRINT(board)
        pad = pcbnew.PAD(footprint)
        pad.SetPosition(pcbnew.VECTOR2I_MM(x, 10))
        pad.SetNet(board.FindNet("srclk"))
        footprint.Add(pad)
        board.Add(footprint)
    track = pcbnew.PCB_TRACK(board)
    track.SetLayer(pcbnew.F_Cu)
    track.SetNet(board.FindNet("srclk"))
    track.SetWidth(pcbnew.FromMM(0.2))
    track.SetStart(pcbnew.VECTOR2I_MM(1, 10))
    track.SetEnd(pcbnew.VECTOR2I_MM(10, 10))
    board.Add(track)
    board.BuildConnectivity()
    assert "srclk" not in screen(board, rules)["incomplete"]
    track.SetEnd(pcbnew.VECTOR2I_MM(5, 10))
    board.BuildConnectivity()
    assert "srclk" in screen(board, rules)["incomplete"]
