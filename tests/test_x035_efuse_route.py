"""Read the protected inlet and its two front legends back from filled copper."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import (  # noqa: E402
    emc,
    x035_ac_layout,
    x035_ac_search,
    x035_efuse_route,
)
from design import x035_efuse  # noqa: E402
from oparroy.dsl import KiCadLibraries  # noqa: E402


def test_launch_limits() -> None:
    good = x035_ac_layout.Launch(
        "T0/AC/drive_a",
        (),
        clamp_after=True,
        span_mm=3,
        track_mm=5,
        vias=0,
        front_only=True,
    )
    assert not good.violations(2)
    for bad in (
        replace(good, local_pads=("T0/TPA3.1",)),
        replace(good, clamp_after=False),
        replace(good, span_mm=3.001),
        replace(good, track_mm=5.001),
        replace(good, track_mm=0),
        replace(good, vias=1),
        replace(good, front_only=False),
    ):
        assert bad.violations(2), bad
    for load in (None, 0, -1, 2.001, float("nan"), True):
        assert good.violations(load), load


def _check_launches(pcb: pcbnew.BOARD, mapping: dict[str, str]) -> None:
    launches = x035_ac_layout.measure(pcb, mapping)
    assert len(launches) == 18  # noqa: PLR2004
    loads = x035_ac_layout.copper_pf(pcb, launches)
    for row in launches:
        assert not row.violations(loads[row.net]), row
    parts = {mapping[f.GetReference()]: f for f in pcb.GetFootprints()}
    for unit in ("SUP", *(f"T{i}" for i in range(8))):
        for ref in ("D5", "D6"):
            assert parts[f"{unit}/AC/{ref}"].GetValue() == "BAS70-04"
        for ref in ("D7", "D8"):
            assert parts[f"{unit}/AC/{ref}"].GetValue() == "BAT54S"


def _check_cables(pcb: pcbnew.BOARD) -> None:
    report = emc.screen_x035(pcb, cables_only=True)
    assert len(report["nets"]) == 34  # noqa: PLR2004
    assert not report["incomplete"]
    assert not report["plane_crossings"]
    model = report["plane_model"]
    assert not model["unscored_indices"]
    assert model["pairs"]
    assert model["distance_flags"] == report["violations"]
    # Keep the reduction in reference changes without accepting long detours.
    for net, changes, remote, back_mm, total_mm in (
        ("SEG4_A", 3, 3, 4, 144),
        ("SEG8_A", 4, 3, 53, 132),
        ("SEG8_B", 3, 1, 79, 139),
    ):
        assert net in report["nets"]
        transfers = [t for t in report["transfers"] if t["net"] == net]
        assert len(transfers) <= changes
        assert sum(bool(t["too_far"]) for t in transfers) <= remote
        runs = [
            t
            for t in pcb.GetTracks()
            if t.GetNetname() == net and not isinstance(t, pcbnew.PCB_VIA)
        ]
        back = sum(t.GetLength() for t in runs if t.GetLayer() == pcbnew.B_Cu)
        assert back <= pcbnew.FromMM(back_mm)
        assert sum(t.GetLength() for t in runs) <= pcbnew.FromMM(total_mm)


def _check_board(path: Path) -> None:
    pcb = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    x035_ac_search.verify_pads(
        pcb, mapping, x035_efuse.capture(KiCadLibraries.from_env())
    )
    parts = {mapping[f.GetReference()]: f for f in pcb.GetFootprints()}
    _check_launches(pcb, mapping)
    _check_cables(pcb)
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


def test_missing_launch() -> None:
    with pytest.raises(ValueError, match="missing or shared"):
        emc.screen_x035(pcbnew.BOARD(), contacts_only=True)


def test_copper_budget() -> None:
    # A wider or longer escape must consume more of the load budget.
    pcb = pcbnew.BOARD()
    net = pcbnew.NETINFO_ITEM(pcb, "T0/AC/drive_a")
    pcb.Add(net)
    track = pcbnew.PCB_TRACK(pcb)
    track.SetNet(net)
    track.SetLayer(pcbnew.F_Cu)
    track.SetWidth(pcbnew.FromMM(0.15))
    track.SetStart(pcbnew.VECTOR2I_MM(1, 1))
    track.SetEnd(pcbnew.VECTOR2I_MM(3, 1))
    pcb.Add(track)
    row = x035_ac_layout.Launch(
        net.GetNetname(),
        (),
        clamp_after=True,
        span_mm=2,
        track_mm=2,
        vias=0,
        front_only=True,
    )
    pf = x035_ac_layout.copper_pf(pcb, [row])[row.net]
    assert pf == pytest.approx(0.520, abs=0.001)
    track.SetWidth(pcbnew.FromMM(2))
    assert row.violations(x035_ac_layout.copper_pf(pcb, [row])[row.net])
    track.SetLayer(pcbnew.B_Cu)
    with pytest.raises(ValueError, match="front traces"):
        x035_ac_layout.copper_pf(pcb, [row])
