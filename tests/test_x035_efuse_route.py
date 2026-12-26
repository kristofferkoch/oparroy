"""Read the protected inlet and its two front legends back from filled copper."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import emc, x035_ac_search, x035_efuse_route  # noqa: E402
from design import x035_efuse  # noqa: E402
from oparroy.dsl import KiCadLibraries  # noqa: E402


def _check_board(path: Path) -> None:
    pcb = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    x035_ac_search.verify_pads(
        pcb, mapping, x035_efuse.capture(KiCadLibraries.from_env())
    )
    parts = {mapping[f.GetReference()]: f for f in pcb.GetFootprints()}
    labels = {
        item.GetText(): item.GetPosition()
        for item in pcb.GetDrawings()
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetLayer() == pcbnew.F_SilkS
    }
    connector = parts["PWR/J1"].GetPosition()
    for key, text in (("Dpower", "POWER"), ("Dfault", "FAULT")):
        led = parts[key]
        assert led.GetLayer() == pcbnew.F_Cu
        pos = led.GetPosition()
        assert abs(pos.x - connector.x) < pcbnew.FromMM(2)
        assert 0 < connector.y - pos.y < pcbnew.FromMM(20)
        assert labels[text].y == pos.y
        assert pcbnew.FromMM(3) < labels[text].x - pos.x < pcbnew.FromMM(6)

    report = emc.screen_x035(pcb)
    assert {
        "EN_IN",
        "FLT_N",
        "SLEW",
        "OV_IN",
        "ILIM",
        "RED_ON",
        "RED_A",
        "RED_K",
        "GREEN_A",
    } <= set(report["nets"])
    assert not report["incomplete"]
    assert not report["plane_crossings"]
    # Preserve the old regression ceiling while the reset returns remain open.
    remote = [row for row in report["transfers"] if row["too_far"]]
    assert len(remote) <= 27  # noqa: PLR2004
    assert all(str(row["net"]).endswith(("/RESET_ASSERT", "_reset")) for row in remote)


def test_efuse_route(tmp_path: Path) -> None:
    path = x035_efuse_route.generate(tmp_path)
    _check_board(path)
    cli = shutil.which("kicad-cli")
    assert cli
    report = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603
        [cli, "pcb", "drc", "--format", "json", "-o", str(report), str(path)],
        check=True,
    )
    result = json.loads(report.read_text())
    assert not result["violations"]
    assert not result["unconnected_items"]
