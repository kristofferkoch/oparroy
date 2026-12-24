"""Check the local model gate and the clamp load independently of vendor data."""

from pathlib import Path

import pytest

from design.x035_ac import capture
from design.x035_ac_ibis import read_model
from design.x035_ac_screen import Trial, cable_load
from oparroy.dsl import KiCadLibraries


def test_wrong_model(tmp_path: Path) -> None:
    path = tmp_path / "lvc2g17.ibs"
    path.write_text("[Component] 74LVC2G17_GW\n")
    with pytest.raises(ValueError, match="expected original"):
        read_model(path)


def test_tx_junctions(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    lines = cable_load(board, Trial(0.1, 0.1), tx_pf=2)
    caps = {
        line.split()[0]: line.split()[-1] for line in lines if line.startswith("CD")
    }
    assert caps == {
        f"CD{pair}_{leg}": value
        for pair, value in ((5, "2p"), (6, "2p"), (7, "10p"), (8, "10p"))
        for leg in (0, 1)
    }
    assert not any(line.startswith(("Vlogic", "Rdriver")) for line in lines)
