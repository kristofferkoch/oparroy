"""Verify the exploratory scan reassignment without committing a firmware map."""

import json
from dataclasses import replace
from math import dist
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import scan_order, x035_spread  # noqa: E402


@pytest.mark.heavy
def test_replay(tmp_path: Path) -> None:
    path = x035_spread.generate(tmp_path, "band", 1, steps=64)
    mapping = json.loads(path.with_suffix(".json").read_text())
    board = pcbnew.LoadBoard(str(path))
    fitted = scan_order.layout(board, mapping)
    saved = scan_order.estimate(fitted, fitted.order)
    assert saved.order == fitted.chain.shortest()
    assert set(saved.order[-2:]) == {"OBS0", "OBS1"}
    assert (
        saved.signals
        == json.loads(path.with_suffix(".scan.json").read_text())["candidate"][
            "signals"
        ]
    )
    with pytest.raises(ValueError, match="Saved scan assignment"):
        x035_spread.verify(path, replace(saved, signals={}))
    parts = {mapping[fp.GetReference()]: fp for fp in board.GetFootprints()}
    for stage in ("AUX0", "AUX1", "AUX2", "OBS0", "OBS1"):
        register = parts[f"PLANE/{stage}/U1"]
        bypass = parts[f"PLANE/{stage}/C1"]
        supply = register.FindPadByNumber("16")
        cap = bypass.FindPadByNumber("1")
        assert supply.GetNetname() == cap.GetNetname() == "3V3"
        assert bypass.FindPadByNumber("2").GetNetname() == "GND"
        assert dist(
            pcbnew.ToMM(supply.GetPosition()), pcbnew.ToMM(cap.GetPosition())
        ) == pytest.approx(2.5)
