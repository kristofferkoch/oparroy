"""Check the USB inlet at the package, then challenge the protection model."""
# ruff: noqa: PLR2004 — explicit electrical limits in SI units

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

pytest.importorskip("pcbnew")
from design.ci_restart import capacitance
from design.x035_efuse import capture
from design.x035_efuse_sim import deck, simulate
from oparroy.dsl import KiCadLibraries, annotate, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@pytest.fixture(scope="module")
def board(kicad_libs: KiCadLibraries) -> Circuit:
    result = capture(kicad_libs)
    raise_on_errors(solve(result).issues)
    return result


def test_resistor_first(board: Circuit) -> None:
    for unit in ("SUP", *(f"T{i}" for i in range(8))):
        root = f"{unit}/AC/"
        for index, pin in ((1, 6), (2, 4)):
            resistor = board.parts[f"{root}R{index}"]
            clamp = board.parts[f"{root}D{index + 4}"]
            assert resistor.value == "150"
            assert resistor.pin(1).net is board.parts[root + "U2"].pin(pin).net
            assert clamp.value == "BAS70-04"
            assert "C77298" in (clamp.note or "")
            assert clamp.pin(1).net is board.nets["GND"]
            assert clamp.pin(2).net is board.nets[root + "guard"]
            assert clamp.pin(3).net is resistor.pin(2).net
            assert clamp.pin(3).net is not resistor.pin(1).net


def test_inlet(board: Circuit, kicad_libs: KiCadLibraries) -> None:
    assert annotate(board).refs["Uin"].startswith("U")
    assert all(board.parts[f"Y{i}"].value == "68" for i in (1, 4, 6, 9))
    assert kicad_libs.exists("Oparroy:TI_RPW0010A")
    assert board.parts["Uin"].value == "TPS259470LRPWR"
    assert {p.part.ref for p in board.nets["EN_IN"].pins} == {"Ren", "RenLo", "Uin"}
    assert {p.part.ref for p in board.nets["5V"].pins} == {
        "PWR/J1",
        "Cfront",
        "Uin",
        "Ren",
        "Rov",
        "Rflt",
        "Rdrive",
        "Rred",
    }
    assert board.parts["PWR/U1"].pin(3).net is board.nets["FUSED_5V"]
    assert capacitance(board, "5V") == pytest.approx(1e-6)
    assert capacitance(board, "FUSED_5V") == pytest.approx(10e-6)
    assert capacitance(board, "3V3") == pytest.approx(39.3e-6)
    assert board.parts["Dpower"].pin(1).net is board.nets["GND"]
    assert board.parts["Dfault"].pin(1).net is board.nets["RED_K"]


def test_bypass_rejected(board: Circuit) -> None:
    changed = board.renamed({})
    changed.cut_net("FUSED_5V", [changed.parts["PWR/U1"].pin(3)], name="bypass")
    with pytest.raises(ValueError, match="reservoir"):
        deck(changed, "plug")


def test_attach(board: Circuit) -> None:
    row = simulate(deck(board, "plug"))
    assert 0.08 < row["peak_a"] < 0.1
    assert 0.015 < row["ready_s"] < 0.025
    assert 0.0003 < row["green_a"] < 0.001
    assert row["red_a"] < 1e-6
    assert simulate(deck(board, "plug", slew_scale=2))["peak_a"] > 0.1
    fast = simulate(deck(board, "fast_attach"))
    assert fast["peak_a"] == pytest.approx(0.5)
    assert fast["first_ms_c"] < 12e-6


@pytest.mark.parametrize("case", ["hot", "short"])
def test_latch_requires_removal(board: Circuit, case: str) -> None:
    row = simulate(deck(board, case))
    assert row["event_rail_v"] < 0.1
    assert row["red_a"] > 0.0005
    assert row["latched_v"] > 0.99
    assert row["after_fault_red_a"] > 0.0005
    assert row["before_unplug_v"] < 0.1
    assert row["unplugged_v"] < 0.45
    assert row["recovered_v"] > 3.2


@pytest.mark.parametrize("limit", [0.425, 0.5, 0.575])
def test_limit(board: Circuit, limit: float) -> None:
    row = simulate(deck(board, "overload", limit=limit))
    assert row["event_a"] == pytest.approx(limit, rel=2e-4)  # ngspice reltol
    assert row["after_fault_red_a"] < 1e-6
    assert row["red_a"] > 0.0005
    assert row["before_unplug_v"] > 3.2


@pytest.mark.parametrize("case", ["overvoltage", "ov_release", "brownout"])
def test_window(board: Circuit, case: str) -> None:
    row = simulate(deck(board, case))
    assert row["red_a"] < 1e-6
    assert row["event_rail_v"] < 0.1
    assert row["latched_v"] < 0.01
    assert (row["before_unplug_v"] > 3.2) == (case != "overvoltage")
    assert row["recovered_v"] > 3.2


def test_reverse(board: Circuit) -> None:
    row = simulate(deck(board, "reverse_feed"))
    assert row["min_path_a"] == pytest.approx(0)
    assert row["red_a"] > 0.0005
    assert row["event_rail_v"] > 3.2


def test_weak_source_drops_before_latch(board: Circuit) -> None:
    row = simulate(deck(board, "weak_short"))
    assert row["min_bus_v"] < 3.5
    assert row["event_rail_v"] < 0.1
    assert row["latched_v"] < 0.01
    assert row["before_unplug_v"] > 3.2


def test_operating_budget_and_staging(board: Circuit) -> None:
    from design import x035_operating as op  # noqa: PLC0415

    active = op.budget(board, heavy=False)
    heavy = op.budget(board, heavy=True)
    assert len(active.tiles_ma) == 8
    assert active.fused_ma == pytest.approx(186.32, abs=0.01)
    assert heavy.fused_ma == pytest.approx(320.23, abs=0.01)
    assert heavy.fused_ma < op.LIMIT_MA
    assert min(heavy.tiles_ma) > max(active.tiles_ma)
    assert op.SPACING_MS == 5
    staged = op.startup(board, heavy, op.Start(slew_mv_us=5.4))
    assert staged["peak_a"] < op.LIMIT_MA / 1000
    assert staged["floor_v"] >= 3.2
    assert staged["tile_floor_v"] >= 3.2
    assert staged["flag_v"] < 0.5
    together = op.startup(board, heavy, op.Start(spacing_ms=0))
    assert together["floor_v"] < 3.2
    assert together["peak_a"] == pytest.approx(0.425, abs=0.001)
    assert together["flag_v"] > 2
