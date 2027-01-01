"""Check launch topology and distinguish the original overload from the fix."""

from dataclasses import replace

import pytest

from design.x035_ac import capture
from design.x035_ac_protection import PARTS, edge, fault
from design.x035_ac_screen import Trial, cable_load
from oparroy.dsl import KiCadLibraries


def test_move_only_launch_clamps(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    tx = replace(PARTS["BAS70-04"], cable_side=True, pad_pf=2)
    lines = cable_load(board, Trial(0.1, 0.1, protection=tx))
    for i, side in enumerate("ba", 1):
        assert f"Cpad{i} drive_{side} 0 2p" in lines
        assert f"R{i} drive_{side} send_{side} 150.0" in lines
        for j, nodes in enumerate((f"0 send_{side}", f"send_{side} guard")):
            assert f"D{i + 4}_{j} {nodes} launch" in lines
            assert f"CD{i + 4}_{j} {nodes} 2p" in lines
    assert "CD7_0 0 gate_a 10p" in lines
    assert "D8_1 gate_b guard steer" in lines


@pytest.mark.heavy
def test_resistor_isolation(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    original = replace(PARTS["BAT54S"], pad_pf=2)
    moved = replace(original, cable_side=True)
    limit_ma = 50
    assert edge(board, moved, 0.1) < limit_ma < edge(board, original, 0.1)
    assert edge(board, replace(moved, pad_pf=5), 0.1) > limit_ma
    for positive in (False, True):
        before, pin = fault(board, original, positive=positive)
        after, protected = fault(board, moved, positive=positive)
        assert after > before
        assert abs(protected) < abs(pin)


@pytest.mark.heavy
def test_bas70_layout_budget(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    candidate = replace(PARTS["BAS70-04"], cable_side=True, pad_pf=2)
    limit_ma = 50
    assert edge(board, candidate, 0.1, step_ps=2, ramp_ps=250) < limit_ma
    assert edge(board, replace(candidate, pad_pf=5), 0.1) > limit_ma
