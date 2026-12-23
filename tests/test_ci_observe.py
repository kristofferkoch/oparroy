"""Exercise the KiCad observe trace and discharge screen."""

import json
import sys
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import observe  # noqa: E402
from design.ci_board import capture  # noqa: E402
from oparroy.dsl import KiCadLibraries, raise_on_errors, solve  # noqa: E402

_CI = Path(__file__).resolve().parents[1] / "boards" / "ci"
_BOARD = _CI / "oparroy-ci.kicad_pcb"


def test_all_inputs(
    kicad_libs: KiCadLibraries,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(KiCadLibraries, "from_env", lambda: kicad_libs)
    monkeypatch.setattr(sys, "argv", ["observe", str(_BOARD)])
    assert observe.main() == 1  # committed placement still has open copper
    report = json.loads(capsys.readouterr().out)
    assert report["fitted_transition_limits"] == "not checked"
    assert "T0/sel" in report["incomplete_nets"]
    tiles = report["tiles"]
    assert [(t["sel_pin"], t["rail_pin"]) for t in tiles] == [
        (f"{stage}.{pin}", f"{stage}.{pin + 1}")
        for stage in ("U11", "U12")
        for pin in (11, 13, 3, 5)
    ]
    assert tiles[0]["bridge_path"] == ["R101.1", "R101.2"]
    assert tiles[0]["schmitt_path"] == ["U45.2", "U45.4"]
    assert tiles[6]["rail_feed"] == ["Q13", "R234"]
    for i, tile in enumerate(tiles):
        assert tile["sel"] == f"T{i}/sel"
        assert tile["rail"] == f"T{i}/3V3N"
        assert tile["decay_band_s"] == pytest.approx(398.23e-6, abs=1e-8)
        assert tile["band_s_at_1ma"] == pytest.approx(0.013332)
        assert tile["band_s_balanced"] is None


def test_changed_population_or_input(kicad_libs: KiCadLibraries) -> None:
    circuit = capture(kicad_libs)
    raise_on_errors(solve(circuit).issues)
    flat = circuit.flatten()
    board = pcbnew.LoadBoard(str(_BOARD))
    mapping = json.loads((_CI / "placement-map.json").read_text())
    buffer = board.FindFootprintByReference("U45")
    bridge = board.FindFootprintByReference("R101")
    bridge.SetDNP(True)  # noqa: FBT003
    with pytest.raises(ValueError, match="R101"):
        observe.inspect(board, mapping, flat)
    bridge.SetDNP(False)  # noqa: FBT003
    # Move the observe pin to the buffer output. This would change which
    # waveform the Schmitt option presents to the register.
    stage = board.FindFootprintByReference("U11")
    stage.FindPadByNumber("11").SetNet(buffer.FindPadByNumber("4").GetNet())
    with pytest.raises(ValueError, match="pad mismatch"):
        observe.inspect(board, mapping, flat)


def test_near_stall() -> None:
    # 1 µA of net current, cancellation, then reversal.
    assert observe.discharge_s(10e-6, 1e-3, 999e-6) == pytest.approx(13.2)
    assert observe.discharge_s(10e-6, 1e-3, 1e-3) is None
    assert observe.discharge_s(10e-6, 1e-3, 2e-3) is None
