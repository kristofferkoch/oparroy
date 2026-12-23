"""Negative controls for the instrumented board supply model."""

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from design.ci_board import capture
from design.ci_supply import Trial, main, supply
from design.parts_db import R0603
from oparroy.dsl import Interval, KiCadLibraries

_STRESS = Trial(0.5, 0.5, 0, 40, 90)


def test_stress_corners(kicad_libs: KiCadLibraries) -> None:
    model = supply(capture(kicad_libs))
    assert model.margins(_STRESS) == pytest.approx(
        {
            "source_a": -0.011,
            "rated_output_a": 0.3,
            "dropout_v": -0.2,
            "operating_v": -0.4,
            "dissipation_w": -0.0105,
            "junction_c": -23.945,
        }
    )
    # Narrower hypothetical supply clears the headroom screen without
    # cable loss. The same trial through 0.4 Ω loses the operating margin.
    narrow = replace(model, input_v=Interval(5, 5.25))
    trial = Trial(0.3, 0.5, 0, 40, 90)
    assert min(narrow.margins(trial).values()) > 0
    loop = narrow.margins(replace(trial, loop_ohm=0.4))
    assert loop["operating_v"] == pytest.approx(-0.0244)
    assert loop["junction_c"] == narrow.margins(trial)["junction_c"]
    overload = narrow.margins(replace(trial, load_a=0.81))
    assert overload["rated_output_a"] < 0


def test_allowable_load(kicad_libs: KiCadLibraries) -> None:
    model = supply(capture(kicad_libs))
    assert model.load_ceiling(_STRESS) is None
    narrow = replace(model, input_v=Interval(5, 5.25))
    assert narrow.load_ceiling(replace(_STRESS, source_a=0.01)) is None
    for trial, bound in (
        (_STRESS, "junction_c"),
        (replace(_STRESS, source_a=0.1), "source_a"),
        (replace(_STRESS, loop_ohm=0.4), "operating_v"),
        (replace(_STRESS, theta_ja=55, source_a=1), "dissipation_w"),
    ):
        ceiling = narrow.load_ceiling(trial)
        assert ceiling is not None
        margins = narrow.margins(replace(trial, load_a=ceiling))
        assert min(margins.values()) == pytest.approx(0)
        above = narrow.margins(replace(trial, load_a=ceiling + 0.001))
        assert above[bound] < 0


def test_missing_or_stale_load(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    model = supply(board)
    assert set(model.loads) == {
        "DBG/3V3",
        "SWIO/3V3",
        "PLANE/3V3",
        "SUP/3V3",
        *(f"T{i}/3V3" for i in range(8)),
    }
    draws = dict.fromkeys(model.loads, Interval(0.01, 0.05))
    total = model.total(draws)
    assert total.low == pytest.approx(0.12)
    assert total.high == pytest.approx(0.6)
    assert model.margins(replace(_STRESS, load_a=total.high))["source_a"] < 0
    with pytest.raises(ValueError, match="T4/3V3"):
        model.total({k: v for k, v in draws.items() if k != "T4/3V3"})
    with pytest.raises(ValueError, match="phantom"):
        model.total({**draws, "phantom": Interval(0, 0)})
    with pytest.raises(ValueError, match="nonnegative"):
        model.total({**draws, "SUP/3V3": Interval(-0.1, 0)})
    board.part("Rload", R0603("470", a="3V3", b="GND"))
    with pytest.raises(ValueError, match="Rload"):
        supply(board).total(draws)


def test_unexpected_input_load(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    board.instances["PWR"].circuit.part("Rnew", R0603("470", a="3V3", b="GND"))
    with pytest.raises(ValueError, match="local regulator"):
        supply(board)
    board.part("Rload", R0603("470", a="5V", b="GND"))
    with pytest.raises(ValueError, match="VBUS"):
        supply(board)


def test_component_substitutions(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    board.instances["SUP"].circuit.parts["FI1/RAV"].value = "220"
    with pytest.raises(ValueError, match="resistor"):
        supply(board)
    board.instances["PWR"].circuit.parts["U1"].value = "replacement"
    with pytest.raises(ValueError, match="regulator"):
        supply(board)


def test_trial_inputs() -> None:
    with pytest.raises(ValueError, match="finite"):
        replace(_STRESS, load_a=float("nan"))
    with pytest.raises(ValueError, match="negative"):
        replace(_STRESS, loop_ohm=-1)


def test_report(
    kicad_libs: KiCadLibraries,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(KiCadLibraries, "from_env", lambda: kicad_libs)
    monkeypatch.setattr(sys, "argv", ["ci_supply"])
    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    fault_legs = 8 * 2 + 1  # A and B on eight segments, plus watchdog defeat
    assert report["high_shunts"] == fault_legs
    assert report["high_shunt_ceiling_a"] == pytest.approx(0.12422093)
    assert report["trial_draw_a"] is None
    assert report["stability"] == "not checked"
    trial = tmp_path / "trial.json"
    trial.write_text(
        json.dumps(
            {
                "capture_sha256": report["capture_sha256"],
                "draws_ma": dict.fromkeys(report["unbudgeted_ports"], (10, 20)),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["ci_supply", "--draws-ma", str(trial)])
    assert main() == 1  # even this light load cannot clear the input floor
    report = json.loads(capsys.readouterr().out)
    assert report["trial_draw_a"] == pytest.approx({"low": 0.12, "high": 0.24})
    assert report["trial_margins"]["source_a"] == pytest.approx(0.249)
    assert report["trial_margins"]["operating_v"] < 0
    monkeypatch.setattr(
        sys, "argv", ["ci_supply", "--draws-ma", str(trial), "--inlet-v", "5", "5.25"]
    )
    assert main() == 0
    margins = json.loads(capsys.readouterr().out)["trial_margins"]
    assert min(margins.values()) > 0
    monkeypatch.setattr(sys, "argv", ["ci_supply", "--inlet-v", "5", "6"])
    with pytest.raises(SystemExit):
        main()


def test_internal_changes_invalidate_budget(
    kicad_libs: KiCadLibraries,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    board = capture(kicad_libs)
    monkeypatch.setattr(KiCadLibraries, "from_env", lambda: kicad_libs)
    monkeypatch.setattr("design.ci_supply.capture", lambda _: board)
    monkeypatch.setattr(sys, "argv", ["ci_supply"])
    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    trial = tmp_path / "draws.json"
    rows = dict.fromkeys(report["unbudgeted_ports"], (10, 20))
    monkeypatch.setattr(
        sys, "argv", ["ci_supply", "--draws-ma", str(trial), "--inlet-v", "5", "5.25"]
    )

    def stale() -> None:
        assert list(supply(board).loads) == report["unbudgeted_ports"]
        with pytest.raises(SystemExit):
            main()
        output = capsys.readouterr()
        assert "stale capture_sha256" in output.err
        assert not output.out

    for invalid in (None, {**rows, "T4/3V3": [True, 20]}, {**rows, "T4/3V3": [10]}):
        trial.write_text(
            json.dumps(
                {"capture_sha256": report["capture_sha256"], "draws_ma": invalid}
            ),
            encoding="utf-8",
        )
        with pytest.raises(SystemExit):
            main()
        assert not capsys.readouterr().out

    trial.write_text(json.dumps(rows), encoding="utf-8")
    stale()
    trial.write_text(
        json.dumps({"capture_sha256": report["capture_sha256"], "draws_ma": rows}),
        encoding="utf-8",
    )
    assert main() == 0
    capsys.readouterr()
    tile = board.instances["T4"].circuit
    resistor = tile.parts["RBZ"]
    original = resistor.value
    resistor.value = "220"
    stale()
    resistor.value = original
    resistor.dnp = True
    stale()
    resistor.dnp = False
    tile.part("Rextra", R0603("470", a="3V3N", b="GND"))
    stale()
    # Review the added load, then disconnect just its supply pin.
    monkeypatch.setattr(sys, "argv", ["ci_supply"])
    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    trial.write_text(
        json.dumps({"capture_sha256": report["capture_sha256"], "draws_ma": rows}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["ci_supply", "--draws-ma", str(trial)])
    extra = tile.parts["Rextra"]
    tile.cut_net(
        "3V3N", [pin for pin in extra.pins if pin.net is tile.nets["3V3N"]], name="open"
    )
    stale()
