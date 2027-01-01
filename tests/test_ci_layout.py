"""Committed CI board routing contracts, with real-KiCad regression checks."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from design.ci_jumpers import cable_byte, contacts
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

pytestmark = pytest.mark.heavy

if TYPE_CHECKING:
    import pcbnew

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


def test_jumper_fixture() -> None:
    board, _ = _board_and_rules()
    mapping = json.loads(MAP.read_text())
    pins = {row.role: row.pin for row in contacts(board, mapping)}
    assert [pins[k] for k in ("T0 A out", "T1 A in", "T1 B out", "T0 B in")] == [
        "U37.4",
        "U37.3",
        "U40.3",
        "U40.4",
    ]
    expected_byte = 0x09
    assert cable_byte() == expected_byte


@pytest.mark.parametrize("change", [{"net": "GND"}, {"layers": ("F.Cu",)}])
def test_jumper_rejects_unusable_contact(change: dict[str, object]) -> None:
    board, _ = _board_and_rules()
    mapping = json.loads(MAP.read_text())
    switch = next(fp for fp in board.footprints if fp.ref == "U40")
    pads = tuple(
        dataclasses.replace(pad, **change) if pad.number == "3" else pad
        for pad in switch.pads
    )
    fps = tuple(
        dataclasses.replace(fp, pads=pads) if fp is switch else fp
        for fp in board.footprints
    )
    with pytest.raises(ValueError, match=r"T1 B out at U40[.]3"):
        contacts(dataclasses.replace(board, footprints=fps), mapping)


@pytest.mark.parametrize(
    ("label", "net"),
    [("boundary RX tap stub", "T0/opa_p"), ("boundary RX B tap stub", "T0/opa_p_b")],
)
def test_tap_guard_is_not_vacuous(label: str, net: str) -> None:
    board, rules = _board_and_rules()
    broken = dataclasses.replace(
        board,
        segments=tuple(s for s in board.segments if s.net != net),
    )
    messages = [i.message for i in check_layout(broken, rules)]
    assert f"{label}: {net} has no copper path from U47 to U28" in messages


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


def test_supervisor_signals_stay_connected_on_front_copper() -> None:
    board, _ = _board_and_rules()
    nets = {
        "USB_DP",
        "USB_DM",
        "SUP/usb_dp_r",
        "SUP/usb_dm_r",
        "SUP/xin",
        "SUP/xout",
        "SUP/xosc",
        *(
            f"SUP/qspi_{signal}"
            for signal in ("ss", "sd0", "sd1", "sd2", "sd3", "sclk")
        ),
    }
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
        # Include branches to the crystal loads, flash pulls and both USB orientations.
        assert len(pads) > 1, net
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
        assert all(any(pad.distance(p) < tolerance for p in reached) for pad in pads), (
            net
        )


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_committed_board_is_byte_identical_after_regeneration(tmp_path: Path) -> None:
    output = tmp_path / PCB.name
    project = output.with_suffix(".kicad_pro")
    project.write_bytes(PROJECT.read_bytes())
    subprocess.run(  # noqa: S603 — project-owned deterministic generator
        [sys.executable, str(GRID_LAYOUT), str(PCB), "--output", str(output)],
        check=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert project.read_bytes() == PROJECT.read_bytes()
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
            "hole_clearance",
            "silk_overlap",
            "silk_over_copper",
            "silk_edge_clearance",
            "clearance",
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


def test_usb_mouth_faces_left_and_overhangs_edge() -> None:
    board, _ = _board_and_rules()
    connector = next(fp for fp in board.footprints if fp.ref == "J2")
    # HCTL F.Fab mouth is local +Y, opposite the SMT row.
    mouth = connector.board_position(Point(0, 3.675))
    assert mouth.x == pytest.approx(-0.175)
    assert mouth.y == pytest.approx(connector.at.y)
    assert all(connector.board_position(pad.at).x > 0 for pad in connector.pads)


def test_power_neck_down_is_only_for_short_rp2040_pad_escapes() -> None:
    board, rules = _board_and_rules()
    project = parse_project(PROJECT.read_text(encoding="utf-8"))
    escape = next(
        s for s in board.segments if s.net == "3V3" and s.width == pytest.approx(0.2)
    )
    assert not check_layout(board, rules, project)
    for bad in (
        dataclasses.replace(escape, width=0.15),
        dataclasses.replace(escape, layer="B.Cu"),
        dataclasses.replace(escape, start=Point(0, 0)),
    ):
        changed = dataclasses.replace(board, segments=(*board.segments, bad))
        assert any(
            "segment on net '3V3'" in i.message
            for i in check_layout(changed, rules, project)
        )


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_critical_vias_clear_smt_lands() -> None:
    import pcbnew  # noqa: PLC0415 — only available in the KiCad shell

    board = pcbnew.LoadBoard(str(PCB))
    pads = [
        pad for pad in board.GetPads() if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
    ]
    assert pads
    assert not [
        (pad.GetParentFootprint().GetReference(), pad.GetNumber())
        for via in board.GetTracks()
        if isinstance(via, pcbnew.PCB_VIA)
        for pad in pads
        if pad.HitTest(via.GetPosition(), via.GetDrillValue() // 2)
    ]


@pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not provisioned")
def test_ci_step_includes_every_component(tmp_path: Path) -> None:
    """KiCad can return success even when individual model files are missing."""
    assert KICAD_CLI is not None
    output = tmp_path / "assembly.step"
    subprocess.run(  # noqa: S603 — nix-provisioned KiCad CLI
        [
            KICAD_CLI,
            "pcb",
            "export",
            "step",
            "--no-board-body",
            "-o",
            str(output),
            str(PCB),
        ],
        check=True,
    )
    step = output.read_bytes()
    for part in (
        b"HC-TYPE-C-16P-01A",
        b"TS-1187A-B-A-B",
        b"PKLCS1212E4001-R1",
        b"RK09K1130A6S",
    ):
        assert b"PRODUCT('" + part + b"'" in step

    # Each top-level STEP occurrence places one footprint. Nested occurrences
    # describe parts of a model (shell, tongue, contacts, etc.).
    links = re.findall(
        rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\([^;]*?,\s*(#\d+),\s*(#\d+),", step
    )
    parents = [parent for parent, _ in links]
    (root,) = set(parents) - {child for _, child in links}
    board, _ = _board_and_rules()
    assert parents.count(root) == sum(
        fp.lib != "TestPoint:TestPoint_Pad_1.5x1.5mm" for fp in board.footprints
    )


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_supply_pads_reach_their_filled_planes() -> None:
    """Use actual connectivity, since DRC truncates large ratsnests."""
    import pcbnew  # noqa: PLC0415 — KiCad dev shell only

    from boards.ci import bypass  # noqa: PLC0415 — loads pcbnew

    board = pcbnew.LoadBoard(str(PCB))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    parts = bypass.packages(json.loads(MAP.read_text()))
    paths = bypass.pin_escapes(parse_board(PCB.read_text()), board, parts)
    assert paths
    assert not [pin for pin, path in paths.items() if path is None]
    board.BuildConnectivity()
    connectivity = board.GetConnectivity()
    zones = {zone.GetZoneName(): zone for zone in board.Zones()}
    for net, name in (("GND", "ground-return"), ("3V3", "board-3v3")):
        plane = zones[name]
        assert plane.GetNetname() == net
        assert plane.GetFilledPolysList(plane.GetLayer()).OutlineCount() == 1
        reached = {
            item.m_Uuid.AsString() for item in connectivity.GetConnectedItems(plane)
        }
        pads = [pad for pad in board.GetPads() if pad.GetNetname() == net]
        assert pads
        assert not [
            (pad.GetParentFootprint().GetReference(), pad.GetNumber())
            for pad in pads
            if pad.m_Uuid.AsString() not in reached
        ]


def _assert_dvdd_connected(board: pcbnew.BOARD) -> None:
    """Local bypasses can pass on separate islands of the core supply."""
    mapping = json.loads(MAP.read_text(encoding="utf-8"))
    ref = next(ref for ref, path in mapping.items() if path == "SUP/U1")
    regulator = board.FindFootprintByReference(ref).FindPadByNumber("45")
    assert regulator.GetNetname() == "SUP/dvdd"
    board.BuildConnectivity()
    connectivity = board.GetConnectivity()
    reached = {
        item.m_Uuid.AsString() for item in connectivity.GetConnectedItems(regulator)
    }
    isolated = [
        (pad.GetParentFootprint().GetReference(), pad.GetNumber())
        for pad in board.GetPads()
        if pad.GetNetname() == "SUP/dvdd" and pad.m_Uuid.AsString() not in reached
    ]
    assert not isolated, f"SUP/dvdd pads disconnected from VREG_OUT: {isolated}"


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_core_supply_reaches_vreg_out() -> None:
    import pcbnew  # noqa: PLC0415 — KiCad dev shell only

    _assert_dvdd_connected(pcbnew.LoadBoard(str(PCB)))


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_core_supply_rejects_isolated_pad() -> None:
    import pcbnew  # noqa: PLC0415 — KiCad dev shell only

    board = pcbnew.LoadBoard(str(PCB))
    # Keep the net assignment and move one core supply pin clear of all copper.
    pin = next(
        pad
        for pad in board.GetPads()
        if pad.GetNetname() == "SUP/dvdd" and pad.GetNumber() == "23"
    )
    pin.SetPosition(pcbnew.VECTOR2I_MM(-10, -10))
    with pytest.raises(AssertionError, match=r"disconnected from VREG_OUT: .*'23'"):
        _assert_dvdd_connected(board)


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_supervisor_escapes_reach_open_routing_space() -> None:
    """Keep the adjacent debug and ring pins accessible with the PWM and latch."""
    import pcbnew  # noqa: PLC0415 — KiCad shell only

    board = pcbnew.LoadBoard(str(PCB))
    mapping = json.loads(MAP.read_text())
    ref = next(ref for ref, path in mapping.items() if path == "SUP/U1")
    supervisor = board.FindFootprintByReference(ref)
    connectivity = board.GetConnectivity()
    for pin, net, y_limit in (
        ("6", "SUP/ring_txa", 44.0),
        ("7", "SUP/ring_rxb", 44.5),
        ("8", "SUP/ring_rxa", 44.5),
        ("9", "SUP/ring_txb", 44.5),
        ("15", "swio", 47.0),
        ("16", "dbg_rx", 46.5),
        ("17", "T1/POT_PWM", 46.0),
        ("18", "T3/POT_PWM", 46.0),
        ("32", "commit", 59.0),
    ):
        pad = supervisor.FindPadByNumber(pin)
        assert pad.GetNetname() == net
        tracks = [
            track
            for track in connectivity.GetConnectedItems(pad)
            if isinstance(track, pcbnew.PCB_TRACK) and track.GetNetname() == net
        ]
        assert tracks, net
        assert all(
            track.GetLayer() == pcbnew.F_Cu and not isinstance(track, pcbnew.PCB_VIA)
            for track in tracks
        ), net
        ys = [
            pcbnew.ToMM(p.y)
            for track in tracks
            for p in (track.GetStart(), track.GetEnd())
        ]
        assert max(ys) >= y_limit if net == "commit" else min(ys) <= y_limit, net


@pytest.mark.skipif(PCBNEW is None, reason="pcbnew not importable")
def test_connector_keepouts_preserve_inner_planes() -> None:
    import pcbnew  # noqa: PLC0415 — KiCad dev shell only

    board = pcbnew.LoadBoard(str(PCB))
    for name in ("boundary-supervisor", "boundary-tile", "usb-connector"):
        areas = [
            zone
            for zone in board.Zones()
            if zone.GetIsRuleArea() and zone.GetZoneName().startswith(name)
        ]
        for layer in (pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.F_Cu, pcbnew.B_Cu):
            rules = [zone for zone in areas if zone.IsOnLayer(layer)]
            assert any(zone.GetDoNotAllowVias() for zone in rules)
            outer = layer in (pcbnew.F_Cu, pcbnew.B_Cu)
            assert any(zone.GetDoNotAllowZoneFills() for zone in rules) == (
                outer and name != "usb-connector"
            )
