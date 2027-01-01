"""Keep the charged guard distinct from the tile rail and remote ground."""

import pytest

from design import x035_delay
from design.x035_ac import capture
from design.x035_ac_cut import Cut, simulate
from oparroy.dsl import KiCadLibraries

pytestmark = pytest.mark.heavy

_RAIL_V = 0.1
_GUARD_V = 1.0


def test_guard_isolation(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    idle = simulate(board, Cut(quiet=True), stop_us=20)
    active = simulate(board, Cut())
    shorted = simulate(board, Cut(short=True, qod=250), stop_us=1000)
    assert idle["guard_end_v"] < _RAIL_V
    assert active["guard_end_v"] > _GUARD_V
    assert active["rail_end_v"] < _RAIL_V
    assert active["gate_min_v"] < 0
    assert shorted["rail_end_v"] > _RAIL_V


def test_remote_reference(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    good = simulate(board, Cut(return_ohm=0.642), stop_us=20)
    missing = simulate(board, Cut(return_ohm=1e9), stop_us=20)
    assert good["ground_end_v"] < _RAIL_V < good["rail_end_v"]
    assert missing["rail_end_v"] < _RAIL_V < missing["ground_end_v"]
    assert missing["gate_min_v"] < 0 < good["gate_min_v"]


def test_local_guard_polarity(kicad_libs: KiCadLibraries) -> None:

    board = x035_delay.capture(kicad_libs)
    for unit in ("SUP", *(f"T{i}" for i in range(8))):
        root = f"{unit}/AC/"
        guard = board.nets[root + "guard"]
        rail = board.nets["3V3" if unit == "SUP" else f"{unit}/3V3N"]
        assert guard is not rail
        blocker = board.parts[root + "D10"]
        assert not blocker.dnp
        assert blocker.value == "RB751V-40"
        assert blocker.pin(1).net is guard
        assert blocker.pin(2).net is rail
        for name in ("D5", "D6", "D7", "D8"):
            pair = board.parts[root + name]
            assert not pair.dnp
            assert pair.pin(1).net is board.nets["GND"]
            assert pair.pin(2).net is guard
