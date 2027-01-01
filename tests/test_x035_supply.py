"""Exercise X035 rail boundaries independently of the V003 power screen."""

import json
import shutil
import sys
from dataclasses import replace

import pytest

from design import ci_supply
from design.ci_board import TILE_COUNT, capture
from design.ci_restart import capacitance
from design.ci_tiles import MEASUREMENT_TILE
from oparroy.dsl import Interval, KiCadLibraries

pytest.importorskip("pcbnew")
from design.x035_full import capture as x035_capture
from design.x035_restart import Branch, Restart, branch, simulate

_SPICE = pytest.mark.skipif(shutil.which("ngspice") is None, reason="ngspice missing")


def test_dc_attachments(kicad_libs: KiCadLibraries) -> None:
    board = x035_capture(kicad_libs)
    model = ci_supply.x035_supply(board, capture(kicad_libs))
    assert {
        "3V3:PLANE/OBS1/U1",
        "3V3:SUP/U1",
        "3V3:CLK/SW1",
        "3V3:T6/FI1/UIM",
        "T6/F8_sns:T6/FI1/UIM",
        "T6/3V3N:T6/FI1/UIM",
        "T6/3V3N:SWIO/RU6",
        *(f"T{i}/3V3N:T{i}/CORE/U1" for i in range(TILE_COUNT)),
    } <= set(model.loads)
    assert "3V3:T1/PHY1/BUF1" not in model.loads
    draws = dict.fromkeys(model.loads, Interval(0, 0))
    draws.pop("T1/3V3N:T1/CORE/U1")
    with pytest.raises(ValueError, match="T1/CORE/U1"):
        model.total(draws)
    board.parts["PWR/U1"].dnp = True
    with pytest.raises(ValueError, match="regulator"):
        ci_supply.x035_supply(board, capture(kicad_libs))


@pytest.mark.heavy
def test_x035_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["ci_supply", "--x035"])
    assert ci_supply.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert "T6/3V3N:T6/CORE/U1" in report["unbudgeted_ports"]
    assert report["regulator"]["value"] == "TLV1117LV33DCYR"
    assert report["trial_margins"]["dropout_v"] == pytest.approx(0.4)
    assert "operating_v" not in report["trial_margins"]
    assert "dissipation_w" not in report["trial_margins"]
    assert report["ground_current_basis"] == "stress assumption"
    assert report["trial_margins"]["junction_c"] == pytest.approx(-23.945)
    assert report["stability"] == "not checked"


@pytest.mark.heavy
def test_x035_regulator(kicad_libs: KiCadLibraries) -> None:
    board = x035_capture(kicad_libs)
    source = capture(kicad_libs, tlv1117lv=True)
    model = ci_supply.x035_supply(board, source)
    assert board.parts["PWR/U1"].value == "TLV1117LV33DCYR"
    trial = ci_supply.Trial(0.3, 0.5, 0.4, 40, 90)
    assert model.margins(trial)["dropout_v"] == pytest.approx(0.2756)
    assert model.load_ceiling(trial) == pytest.approx((85 / 90 - 5.5 * 0.011) / 2.3)
    assert model.load_ceiling(replace(trial, loop_ohm=2)) == pytest.approx(0.189)
    assert model.margins(replace(trial, loop_ohm=2))["dropout_v"] < 0
    for cap in ("Cin", "Cout"):
        part = board.parts[f"PWR/{cap}"]
        part.dnp = True
        with pytest.raises(ValueError, match=cap):
            ci_supply.x035_supply(board, source)
        part.dnp = False
    board.parts["PWR/U1"].value = "AMS1117-3.3"
    with pytest.raises(ValueError, match="regulator"):
        ci_supply.x035_supply(board, source)


def test_switches_and_banks(kicad_libs: KiCadLibraries) -> None:
    board = x035_capture(kicad_libs)
    assert capacitance(board, "3V3") == pytest.approx(31e-6)
    for i in range(TILE_COUNT):
        bank = branch(board, i)
        assert bank.farads == pytest.approx(10.1e-6)
        assert bank.shunt_ohm == pytest.approx(0.082 if i == MEASUREMENT_TILE else 0)
    board.parts["T0/C2"].dnp = True
    assert branch(board, 0).farads == pytest.approx(100e-9)
    for key in ("QPW", "RPW", "RSH"):
        part = board.parts[f"T6/FI1/{key}"]
        part.dnp = True
        with pytest.raises(ValueError, match=key):
            branch(board, MEASUREMENT_TILE)
        part.dnp = False


@_SPICE
def test_conservation() -> None:
    tiles = (Branch(10.1e-6, 0), Branch(10.1e-6, 0.082))
    result = simulate(31e-6, tiles, Restart(load_a=0, spare_a=0))
    expected = 3.3 * 31 / (31 + 2 * 10.1)
    assert result["rail_end_v"] == pytest.approx(expected, abs=1e-4)
    assert result["last_end_v"] == pytest.approx(expected, abs=1e-4)


@pytest.mark.heavy
@_SPICE
def test_current_limited_restart(kicad_libs: KiCadLibraries) -> None:
    board = x035_capture(kicad_libs)
    tiles = tuple(branch(board, i) for i in range(TILE_COUNT))
    bulk = capacitance(board, "3V3")
    floor = ci_supply.x035_supply(board, capture(kicad_libs)).output_v.low
    limited = Restart(limit_a=0.05)
    # Neither spacing nor current limiting alone clears this trial.
    assert simulate(bulk, tiles[:1], Restart())["min_v"] < floor
    assert simulate(bulk, tiles, limited)["min_v"] < floor
    spaced = simulate(bulk, tiles, replace(limited, spacing_s=0.0015))
    assert min(spaced["min_v"], spaced["last_end_v"]) > floor


@pytest.mark.heavy
def test_discrete_supply_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["ci_supply", "--discrete"])
    assert ci_supply.main() == 1
    report = json.loads(capsys.readouterr().out)
    loads = set(report["unbudgeted_ports"])
    assert {"3V3:SUP/AC/U1", "3V3:SUP/RP2", "T6/3V3N:T6/AC/U2"} <= loads
    assert report["ground_current_basis"] == "stress assumption"
    assert {f"T{i}/3V3N:T{i}/RP1" for i in range(TILE_COUNT)} <= loads
