"""Independent checks on the CI output tile restart screen."""

import json
import shutil

import pytest

from design.ci_board import capture
from design.ci_restart import Banks, Trial, banks, main, simulate
from oparroy.dsl import KiCadLibraries, raise_on_errors, solve

_NOMINAL = Banks(29.3e-6, 10.1e-6)
_SPICE = pytest.mark.skipif(shutil.which("ngspice") is None, reason="ngspice missing")


def test_capacitor_banks(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    raise_on_errors(solve(board).issues)
    flat = board.flatten()
    values = banks(flat)
    assert values.always == pytest.approx(_NOMINAL.always)
    assert values.switched == pytest.approx(_NOMINAL.switched)
    flat.parts["T4/C2"].dnp = True
    assert banks(flat).switched == pytest.approx(100e-9)
    flat.parts["T4/FI1/QPW"].dnp = True
    with pytest.raises(ValueError, match="switch"):
        banks(flat)


@pytest.mark.heavy
@_SPICE
def test_no_replenishment() -> None:
    # With no incremental current, charge conservation fixes both final
    # voltages independently of the turn-on profile and the two ESRs.
    expected = 3.3 * _NOMINAL.always / (_NOMINAL.always + _NOMINAL.switched)
    for ramp, esr in ((0.1e-6, 0.01), (100e-6, 0.1)):
        result = simulate(_NOMINAL, Trial(ramp, esr, 0))
        assert result["rail_end_v"] == pytest.approx(expected, abs=1e-4)
        assert result["tile_end_v"] == pytest.approx(expected, abs=1e-4)


@pytest.mark.heavy
@_SPICE
def test_restart_screen(
    kicad_libs: KiCadLibraries,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(KiCadLibraries, "from_env", lambda: kicad_libs)
    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["usb_current"] == "not checked"
    runs = report["runs"]
    corners = 2**4
    assert len(runs) == corners
    assert min(r["min_v"] for r in runs) == pytest.approx(1.973, abs=0.005)
    assert max(r["min_v"] for r in runs) == pytest.approx(2.915, abs=0.005)
    for row in runs:
        assert row["rail_margin_v"] < 0
        assert row["rail_end_v"] == pytest.approx(3.3, abs=1e-3)
        assert row["tile_end_v"] == pytest.approx(3.3, abs=1e-3)
        assert row["peak_a"] > row["spare_a"]
