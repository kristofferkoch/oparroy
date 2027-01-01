"""Read the protected inlet and its two front legends back from filled copper."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import (  # noqa: E402
    address_bypass,
    bypass,
    emc,
    scan_delay,
    scan_order,
    x035_ac_layout,
    x035_ac_search,
)
from design import x035_delay, x035_efuse  # noqa: E402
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


def _check_cables(pcb: pcbnew.BOARD, *, delayed: bool) -> None:
    report = emc.screen_x035(pcb, cables_only=True)
    assert len(report["nets"]) == (36 if delayed else 34)
    if delayed:
        assert {"SEG7_A", "SEG7_B", "SEG7_A_T7", "SEG7_B_T7"} <= set(report["nets"])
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


def _check_guard(pcb: pcbnew.BOARD, parts: dict[str, pcbnew.FOOTPRINT]) -> None:
    # Keep the 33 ohm source termination at the gate, not at the RP2040.
    for key, value in (
        ("Zguard", "SN74HCS08"),
        ("Xinhibit", "SN74HCS14"),
        ("Y5", "33"),
    ):
        assert parts[key].GetValue() == value
        assert not parts[key].IsDNP()
    for net, budget in (("commit_src", 3), ("clear_delay", 8)):
        tracks = [track for track in pcb.GetTracks() if track.GetNetname() == net]
        assert tracks
        assert all(
            track.GetLayer() == pcbnew.F_Cu and not isinstance(track, pcbnew.PCB_VIA)
            for track in tracks
        )
        assert sum(track.GetLength() for track in tracks) <= pcbnew.FromMM(budget)


def _check_delay(path: Path) -> None:
    nets = scan_delay.extract(path)
    for key, count in {
        "srclk": 13,
        "commit": 13,
        "rclr_n": 12,
        "north": 7,
        "south": 5,
        "middle": 6,
        "a0": 2,
        "a1": 1,
        "a2": 3,
    }.items():
        assert len(nets[key].loads) == count
    clear = nets["rclr_n"]
    # The fast, strong source case previously drew 91.6 mA. Use TI's
    # continuous rating as a conservative screen, not a pulse rating.
    fast = scan_delay.trial(clear, "rclr_n", 2)
    assert fast["peak_ma"] < 35  # noqa: PLR2004
    assert not fast["flagged"]
    links = [network for network in nets.values() if network.cap]
    assert len(links) == len(x035_delay.STAGES) + 1
    for link in links:
        tree = link.route.tree
        assert tree
        ((series, ohms),) = tree.series
        assert ohms == 1000  # noqa: PLR2004
        (receiver,) = link.loads
        anchors = tree.anchors
        # Bound the terminal distances independently of the total link span.
        assert math.dist(
            anchors[link.route.driver][:2], anchors[series + ".1"][:2]
        ) <= pcbnew.FromMM(3)
        assert math.dist(anchors[link.cap][:2], anchors[receiver][:2]) <= pcbnew.FromMM(
            5
        )


def _check_leds(pcb: pcbnew.BOARD) -> None:
    leds = [fp for fp in pcb.GetFootprints() if fp.GetReference().startswith("LED")]
    assert len(leds) == 34  # noqa: PLR2004
    for led in leds:
        assert led.GetLayer() == pcbnew.F_Cu
        cathode = led.FindPadByNumber("1").GetPosition()
        anode = led.FindPadByNumber("2").GetPosition()
        assert cathode.x == anode.x, led.GetReference()
        assert cathode.y > anode.y, led.GetReference()


def _check_decoupling(pcb: pcbnew.BOARD, mapping: dict[str, str]) -> None:
    refs = {v: k for k, v in mapping.items()}
    osc = bypass.oscillator_screen(pcb, mapping)
    assert not osc["nearby_pads"]
    hits = osc["intrusions"]
    assert isinstance(hits, list)
    assert all(not row["near_pad_group_or_trace"] for row in hits)
    loops = address_bypass.review(pcb, refs)
    assert loops["supply_plane_0"] == pytest.approx(math.hypot(0.3, 1.5))
    assert loops["supply_front_1"] == pytest.approx(math.hypot(0.6, 0.6))
    pad = pcb.FindFootprintByReference(refs["Zd_bypass0"]).FindPadByNumber("1")
    pos = pad.GetPosition()
    try:
        pad.SetPosition(pcbnew.VECTOR2I_MM(-10, -10))
        with pytest.raises(ValueError, match="missing address bypass"):
            address_bypass.review(pcb, refs)
    finally:
        pad.SetPosition(pos)


def _check_board(path: Path, *, delayed: bool = False) -> None:
    header = Path(__file__).resolve().parents[1] / "firmware/supervisor/x035_scan.hpp"
    expected = header.read_bytes()
    if delayed:
        expected = expected.replace(
            b"boards.ci.x035_efuse_route", b"boards.ci.x035_delay_route"
        )
    assert path.with_name("x035_scan.hpp").read_bytes() == expected
    assert (
        path.with_name("x035_program.hpp").read_bytes()
        == header.with_name("x035_program.hpp").read_bytes()
    )
    pcb = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    capture = x035_delay.capture if delayed else x035_efuse.capture
    x035_ac_search.verify_pads(pcb, mapping, capture(KiCadLibraries.from_env()))
    parts = {mapping[f.GetReference()]: f for f in pcb.GetFootprints()}
    if delayed:
        _check_decoupling(pcb, mapping)
        _check_leds(pcb)
        scan_order.layout(pcb, mapping)
        pad = pcb.FindFootprintByReference("R437").FindPadByNumber("2")
        net = pad.GetNetCode()
        try:
            pad.SetNetCode(0)
            with pytest.raises(ValueError, match="disconnected observe resistor"):
                scan_order.layout(pcb, mapping)
        finally:
            pad.SetNetCode(net)
        _check_delay(path)
        # Include all trace segments on both sides of the short via pair.
        lead = [t for t in pcb.GetTracks() if t.GetNetname() == "Zd_rclr_src"]
        assert lead
        assert sum(t.GetLength() for t in lead) <= pcbnew.FromMM(3)
    _check_guard(pcb, parts)
    _check_launches(pcb, mapping)
    _check_cables(pcb, delayed=delayed)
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
        "commit_raw",
        "commit_src",
        "rclr_n",
        "permit",
        "disable_buf",
        "clear_delay",
        "commit_hold",
        "request_low",
        "commit_low",
        "both_low",
        "armed",
        "prog_grant",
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
    if delayed:
        assert "Zd_rclr_src" in report["nets"]
    assert not report["incomplete"]
    assert not report["plane_crossings"]
    _check_remote(report["transfers"])


# Prototype waiver only. Key by (net, via position in mm), with the
# maximum distance to the farther bypass pad rounded up to 1 µm.
# See docs/ci-reset-bank.md#protected-prototype-waiver.
_RESET_LIMITS = {
    ("T0/RESET_ASSERT", (27.45, 30.6)): 17.444,
    ("T0_reset", (29.8, 29.0)): 14.839,
    ("T0_reset", (36.1, 34.4)): 11.31,
    ("T1/RESET_ASSERT", (74.3, 106.75)): 6.741,
    ("T1/RESET_ASSERT", (85.65, 13.05)): 13.625,
    ("T1/RESET_ASSERT", (124.65, 38.3)): 14.184,
    ("T1_reset", (87.6, 38.5)): 12.37,
    ("T2/RESET_ASSERT", (108.65, 60.0)): 9.992,
    ("T2/RESET_ASSERT", (109.45, 59.5)): 9.798,
    ("T2/RESET_ASSERT", (112.85, 56.1)): 10.228,
    ("T2/RESET_ASSERT", (119.5, 40.5)): 11.71,
    ("T2/RESET_ASSERT", (123.4, 30.95)): 16.88,
    ("T2_reset", (142.6, 38.5)): 13.534,
    ("T3/RESET_ASSERT", (199.1, 15.7)): 16.24,
    ("T3/RESET_ASSERT", (227.0, 135.25)): 7.817,
    ("T3_reset", (197.6, 38.5)): 12.213,
    ("T4/RESET_ASSERT", (210.55, 152.1)): 13.762,
    ("T4_reset", (206.8, 141.5)): 15.3,
    ("T4_reset", (212.8, 149.7)): 16.333,
    ("T5/RESET_ASSERT", (121.0, 139.9)): 19.796,
    ("T5/RESET_ASSERT", (125.55, 128.4)): 15.31,
    ("T5/RESET_ASSERT", (160.9, 152.45)): 19.59,
    ("T5_reset", (151.8, 141.5)): 15.705,
    ("T5_reset", (157.8, 149.7)): 16.843,
    ("T6/RESET_ASSERT", (112.1, 121.35)): 7.593,
    ("T6_reset", (96.8, 141.5)): 11.999,
    ("T7_reset", (41.8, 141.5)): 12.547,
}


def _check_remote(transfers: list[dict[str, object]]) -> None:
    remaining = _RESET_LIMITS.copy()
    for row in transfers:
        if not row["too_far"]:
            continue
        position = row["position_mm"]
        assert isinstance(position, list)
        key = (str(row["net"]), tuple(position))
        assert key in remaining, row
        distance = row["distance_mm"]
        assert isinstance(distance, (int, float))
        assert distance <= remaining.pop(key), row


def test_reset_waiver() -> None:
    row: dict[str, object] = {
        "net": "T5/RESET_ASSERT",
        "position_mm": [121.0, 139.9],
        "distance_mm": 19.796,
        "too_far": True,
    }
    _check_remote([row])
    for changed in (
        {"position_mm": [121.1, 139.9]},
        {"net": "T6/RESET_ASSERT"},
        {"distance_mm": 19.797},
        {"distance_mm": None},
    ):
        with pytest.raises(AssertionError):
            _check_remote([row | changed])
    with pytest.raises(AssertionError):
        _check_remote([row, row])


@pytest.mark.heavy
@pytest.mark.parametrize("delayed", [False, True])
def test_efuse_route(tmp_path: Path, *, delayed: bool) -> None:
    if "OPARROY_EFUSE_BOARDS" in os.environ:
        root = Path(os.environ["OPARROY_EFUSE_BOARDS"])
        source = root / ("delayed" if delayed else "standard")
        # KiCad writes local settings alongside the project.
        shutil.copytree(source, tmp_path, dirs_exist_ok=True)
        path = tmp_path / "ac-efuse.kicad_pcb"
        for required in (
            path,
            path.with_suffix(".kicad_pro"),
            tmp_path / "fp-lib-table",
        ):
            assert required.stat().st_size, required
    else:
        from boards.ci import x035_delay_route, x035_efuse_route  # noqa: PLC0415

        generate = x035_delay_route.generate if delayed else x035_efuse_route.generate
        path = generate(tmp_path)
    _check_board(path, delayed=delayed)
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
