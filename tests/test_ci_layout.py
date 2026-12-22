"""Committed CI board routing contracts, with real-KiCad regression checks."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from design.ci_layout import audit, ci_rules
from design.ci_pcb import spec
from oparroy.dsl import (
    Board,
    LayoutRules,
    Point,
    check_layout,
    parse_board,
    parse_project,
)

ROOT = Path(__file__).parent.parent
PCB = ROOT / "boards" / "ci" / "oparroy-ci.kicad_pcb"
PROJECT = PCB.with_suffix(".kicad_pro")
MAP = PCB.with_name("placement-map.json")
GRID_LAYOUT = PCB.with_name("grid-layout.py")
PCBNEW = importlib.util.find_spec("pcbnew")
KICAD_CLI = shutil.which("kicad-cli")


def _board_and_rules() -> tuple[Board, LayoutRules]:
    mapping = json.loads(MAP.read_text(encoding="utf-8"))
    return parse_board(PCB.read_text(encoding="utf-8")), ci_rules(mapping)


def test_committed_board_meets_ci_routing_contract() -> None:
    assert audit(PCB) == []


def test_ci_net_classes_match_the_committed_project() -> None:
    project = parse_project(PROJECT.read_text(encoding="utf-8"))
    classes = {net_class.name: net_class for net_class in project.net_classes}
    assert classes["USB"].diff_pair_width_mm == pytest.approx(0.2)
    assert classes["USB"].diff_pair_gap_mm == pytest.approx(0.15)
    assert classes["USB"].nets == {
        "USB_DP",
        "USB_DM",
        "SUP/usb_dp_r",
        "SUP/usb_dm_r",
    }
    assert classes["LocalPower"].nets == {
        *(f"T{tile}/3V3N" for tile in range(8)),
        "SUP/dvdd",
    }
    for expected in spec().net_classes:
        actual = classes[expected.name]
        assert actual.clearance_mm == pytest.approx(expected.clearance_mm)
        assert actual.trace_width_mm == pytest.approx(expected.trace_width_mm)


def test_tap_guard_is_not_vacuous() -> None:
    board, rules = _board_and_rules()
    broken = dataclasses.replace(
        board,
        segments=tuple(s for s in board.segments if s.net != "T0/opa_p"),
    )
    messages = [i.message for i in check_layout(broken, rules)]
    assert (
        "boundary RX tap stub: T0/opa_p has no copper path from U47 to U28" in messages
    )


def test_return_zone_guard_is_not_vacuous() -> None:
    board, rules = _board_and_rules()
    broken = dataclasses.replace(
        board, zones=tuple(z for z in board.zones if z.net != "GND")
    )
    messages = [i.message for i in check_layout(broken, rules)]
    assert (
        "uninterrupted ground return: no GND zone on In1.Cu covers at least 40000 mm²"
        in messages
    )
    assert (
        "USB connector pair: no GND return zone on In1.Cu covers both pairs' copper"
        in messages
    )


def test_tvs_adjacency_guard_is_not_vacuous() -> None:
    board, rules = _board_and_rules()
    mapping = json.loads(MAP.read_text(encoding="utf-8"))
    tvs = next(ref for ref, path in mapping.items() if path == "T0/PHY1/Dar")
    broken = dataclasses.replace(
        board,
        footprints=tuple(
            dataclasses.replace(fp, at=Point(fp.at.x + 20, fp.at.y))
            if fp.ref == tvs
            else fp
            for fp in board.footprints
        ),
    )
    messages = [i.message for i in check_layout(broken, rules)]
    assert any(
        "boundary CABLE_A terminal protection" in message
        and "is not within 10 mm of its connector" in message
        for message in messages
    )


def test_usb_width_guard_is_not_vacuous() -> None:
    board, rules = _board_and_rules()
    broken = dataclasses.replace(
        board,
        segments=tuple(
            dataclasses.replace(segment, width=0.3)
            if segment.net == "USB_DP"
            else segment
            for segment in board.segments
        ),
    )
    messages = [i.message for i in check_layout(broken, rules)]
    assert any(
        "USB connector pair: USB_DP segment is 0.3 mm wide, expected 0.2 mm" in message
        for message in messages
    )


def test_external_usb_copper_stays_on_one_layer() -> None:
    board, _ = _board_and_rules()
    nets = {"USB_DP", "USB_DM"}
    assert {segment.layer for segment in board.segments if segment.net in nets} == {
        "F.Cu"
    }
    assert not [via for via in board.vias if via.net in nets]
    tolerance = 1e-6
    for net in nets:
        pads = [
            fp.board_position(pad.at)
            for fp in board.footprints
            for pad in fp.pads
            if pad.net == net
        ]
        # Both receptacle orientations must reach the termination resistor.
        pending = [pads[0]]
        reached: set[Point] = set()
        while pending:
            point = pending.pop()
            if point in reached:
                continue
            reached.add(point)
            for segment in board.segments:
                if segment.net != net:
                    continue
                if segment.start.distance(point) < tolerance:
                    pending.append(segment.end)
                if segment.end.distance(point) < tolerance:
                    pending.append(segment.start)
        assert all(any(pad.distance(p) < tolerance for p in reached) for pad in pads)


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_committed_board_is_byte_identical_after_regeneration(tmp_path: Path) -> None:
    output = tmp_path / PCB.name
    subprocess.run(  # noqa: S603 — project-owned deterministic generator
        [sys.executable, str(GRID_LAYOUT), str(PCB), "--output", str(output)],
        check=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert output.read_bytes() == PCB.read_bytes()


@pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not provisioned")
def test_critical_routes_have_no_real_kicad_shorts(tmp_path: Path) -> None:
    assert KICAD_CLI is not None  # module skipif narrows the command for type checking
    report = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603 — nix-provisioned KiCad CLI
        [
            KICAD_CLI,
            "pcb",
            "drc",
            "--output",
            str(report),
            "--format",
            "json",
            "--severity-all",
            "--units",
            "mm",
            str(PCB),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    drc = json.loads(report.read_text(encoding="utf-8"))
    violations = drc["violations"]
    critical = [
        violation
        for violation in violations
        if violation["type"]
        in {
            "shorting_items",
            "solder_mask_bridge",
            "tracks_crossing",
            "copper_sliver",
            "copper_edge_clearance",
        }
    ]
    assert critical == []
    usb_nets = {"USB_DP", "USB_DM", "SUP/usb_dp_r", "SUP/usb_dm_r"}
    unconnected = drc["unconnected_items"]
    assert not [
        item
        for issue in [*unconnected, *violations]
        for item in issue["items"]
        if any(f"[{net}]" in item["description"] for net in usb_nets)
    ]
