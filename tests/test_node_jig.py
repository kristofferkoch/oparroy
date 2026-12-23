"""Check probe registration independently of board origin and rotation."""

from __future__ import annotations

import pytest

pcbnew = pytest.importorskip("pcbnew")

from design.node_jig import BOARD, review  # noqa: E402


def _strip() -> pcbnew.BOARD:
    board = pcbnew.LoadBoard(str(BOARD))
    for i, ref in enumerate(("TP1", "TP2", "TP3")):
        fp = board.FindFootprintByReference(ref)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(20), pcbnew.FromMM(30 - i * 2.54)))
    return board


def test_rotated_fixture_and_pitch() -> None:
    board = _strip()
    report = review(board)
    assert report["issues"] == []
    assert report["fixture_mm"] == {"swio": (0, 0), "3V3": (2.54, 0), "GND": (5.08, 0)}
    board.FindFootprintByReference("TP3").SetPosition(pcbnew.VECTOR2I_MM(22.54, 27.46))
    assert review(board)["issues"] == ["TP2 must be the midpoint of TP1 and TP3"]
    board.FindFootprintByReference("TP2").SetPosition(pcbnew.VECTOR2I_MM(20, 26.19))
    board.FindFootprintByReference("TP3").SetPosition(pcbnew.VECTOR2I_MM(20, 22.38))
    assert review(board)["issues"] == [
        "TP2 must be 2.54 mm from the preceding probe",
        "TP3 must be 2.54 mm from the preceding probe",
    ]


def test_probe_requires_exposed_pad_and_right_net() -> None:
    board = _strip()
    pad = board.FindFootprintByReference("TP2").FindPadByNumber("1")
    pad.SetNet(board.FindNet("GND"))
    assert review(board)["issues"] == ["TP2.1 must carry 3V3"]
    pad.SetNet(board.FindNet("3V3"))
    layers = pcbnew.LSET()
    layers.AddLayer(pcbnew.F_Cu)
    pad.SetLayerSet(layers)
    assert review(board)["issues"] == [
        "TP2 needs a front 1.5 mm square with mask opening and no paste"
    ]
    board.FindFootprintByReference("TP2").SetReference("TP1")
    with pytest.raises(ValueError, match="single-pad TP1"):
        review(board)
