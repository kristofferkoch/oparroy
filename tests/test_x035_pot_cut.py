"""Separate charged filter discharge from a continuously driven source."""

import math

import pytest

pytest.importorskip("pcbnew")
from boards.ci.x035_integrated_route import placement
from design.x035_pot_cut import DRAIN_S, banks, simulate
from oparroy.dsl import KiCadLibraries


def test_filters(kicad_libs: KiCadLibraries, monkeypatch: pytest.MonkeyPatch) -> None:
    board, _ = placement(kicad_libs)
    assert banks(board) == pytest.approx(
        dict.fromkeys(("T1", "T3", "T5", "T7"), 10.3e-6)
    )
    monkeypatch.setattr(board.parts["T7/FI1/CPF"], "dnp", True)
    with pytest.raises(ValueError, match="T7/FI1/CPF"):
        banks(board)


def test_cut() -> None:
    high = simulate(10.3e-6, low_s="high")
    floating = simulate(10.3e-6, low_s="float")
    short = simulate(10.3e-6, low_s=0.001)
    low = simulate(10.3e-6, low_s=DRAIN_S)
    steady = (3.4 - 0.3) / (10500 + 1000 + 1 / (1 / 24 + 1 / 10000))
    assert high["final_a"] == pytest.approx(steady)
    assert floating["final_a"] == pytest.approx(0)
    assert high["peak_a"] > floating["peak_a"] > steady
    assert short["peak_a"] > low["peak_a"] == 0
    limit = 0.3
    assert low["excess_v"] < limit < short["excess_v"]
    assert low["initial_v"] == pytest.approx(
        0.1525 + (3.4 - 0.1525) * math.exp(-0.006 / 0.00126)
    )
