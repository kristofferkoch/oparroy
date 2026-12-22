"""`.kicad_pcb` parser tests: the pass-board fixture and edge cases."""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import pytest

from oparroy.dsl import Board, EdgeKind, PcbError, Point, parse_board
from oparroy.dsl.sexpr import SexpError

_NODE_BOARD = (
    Path(__file__).parent.parent / "boards" / "node" / "oparroy-node.kicad_pcb"
)

_THICKNESS_MM = 1.6
_DEFAULT_CLEARANCE_MM = 0.2
_DEFAULT_WIDTH_MM = 0.25
_BYPASS_WIDTH_MM = 0.5
_ARC_WIDTH_MM = 0.4
_VIA_SIZE_MM = 0.8
_MOUNTING_HOLES = 4
_FOOTPRINT_ROT_DEG = -90
_PAD_ROT_DEG = 270


def test_rejects_non_board_document() -> None:
    with pytest.raises(PcbError, match=r"not a .kicad_pcb document"):
        parse_board('(kicad_symbol_lib (symbol "R"))')


def test_rejects_malformed_sexpr() -> None:
    with pytest.raises(SexpError):
        parse_board("(kicad_pcb (layers")


def test_stackup(board_pass: Board) -> None:
    assert board_pass.thickness_mm == _THICKNESS_MM
    assert board_pass.copper_layers == ("F.Cu", "B.Cu")
    assert board_pass.silkscreen_layers == ("B.SilkS", "F.SilkS")


def test_net_table(board_pass: Board) -> None:
    assert board_pass.nets == {"": 0, "BYPASS": 1, "GND": 2, "SIG": 3}


def test_net_classes() -> None:
    """Board-file net classes: the pre-KiCad-10 fallback the parser keeps."""
    board = parse_board(
        "(kicad_pcb (layers)"
        " (setup"
        '  (net_class "Default" "" (clearance 0.2) (trace_width 0.25)'
        '   (add_net "GND") (add_net "SIG"))'
        '  (net_class "Power" "" (trace_width 0.5) (add_net "BYPASS")))'
        ' (net 1 "BYPASS") (net 2 "GND") (net 3 "SIG"))'
    )
    by_name = {nc.name: nc for nc in board.net_classes}
    assert set(by_name) == {"Default", "Power"}
    default = by_name["Default"]
    assert default.trace_width_mm == _DEFAULT_WIDTH_MM
    assert default.clearance_mm == _DEFAULT_CLEARANCE_MM
    assert default.nets == frozenset({"GND", "SIG"})
    assert by_name["Power"].nets == frozenset({"BYPASS"})
    power = board.net_class_of("BYPASS")
    assert power is not None
    assert power.name == "Power"
    assert board.net_class_of("UNROUTE") is None


def test_footprints_and_pads(board_pass: Board) -> None:
    by_ref = {fp.ref: fp for fp in board_pass.footprints}
    assert set(by_ref) == {"J1", "J2", "SW1", "D1", "D2", "H1", "H2", "H3", "H4"}
    assert by_ref["J1"].at == Point(60, 60)
    assert by_ref["J1"].lib == "Connector:CONN_1x06"
    assert [(pad.number, pad.net) for pad in by_ref["SW1"].pads] == [
        ("1", "BYPASS"),
        ("2", "BYPASS"),
        ("3", "SIG"),
    ]
    assert by_ref["H1"].pads[0].kind == "np_thru_hole"
    assert by_ref["H1"].pads[0].size == Point(3.2, 3.2)
    assert by_ref["H1"].pads[0].drill == Point(3.2, 3.2)


def test_pad_oval_drill() -> None:
    """An oval drill carries both axes; a size-less pad leaves it None."""
    board = parse_board(
        '(kicad_pcb (layers) (footprint "Lib:LED" (layer "F.Cu") (at 0 0)'
        ' (property "Reference" "LED1" (at 0 0) (layer "F.SilkS"))'
        ' (pad "" np_thru_hole oval (at 0 0) (size 1.5 2.4)'
        '  (drill oval 1.5 2.4) (layers "*.Cu" "*.Mask"))'
        ' (pad "1" smd rect (at -1.55 0) (size 0.95 1.75) (layers "F.Cu"))))'
    )
    hole, smd = board.footprints[0].pads
    assert hole.net is None
    assert hole.size == Point(1.5, 2.4)
    assert hole.drill == Point(1.5, 2.4)
    assert smd.size == Point(0.95, 1.75)
    assert smd.drill is None


def test_legacy_fp_text_reference() -> None:
    board = parse_board(
        '(kicad_pcb (layers) (footprint "Lib:Name" (layer "F.Cu") (at 1 2 0)'
        ' (fp_text reference "R7" (at 0 0 0) (layer "F.SilkS"))))'
    )
    assert board.footprints[0].ref == "R7"


def test_segments_resolve_net_codes(board_pass: Board) -> None:
    by_net = {}
    for segment in board_pass.segments:
        by_net.setdefault(segment.net, []).append(segment)
    assert {net: len(segs) for net, segs in by_net.items()} == {
        "BYPASS": 2,
        "GND": 1,
        "SIG": 1,
    }
    bypass_length = sum(seg.length for seg in by_net["BYPASS"])
    assert bypass_length == pytest.approx(26.0)
    assert all(seg.width == _BYPASS_WIDTH_MM for seg in by_net["BYPASS"])


def test_arc_track_numbered_net() -> None:
    """Copper arc tracks (board-level ``arc``, not ``gr_arc``) parse."""
    board = parse_board(
        '(kicad_pcb (layers) (net 1 "BYPASS")'
        " (arc (start 10 0) (mid 7.071067812 7.071067812) (end 0 10)"
        '  (width 0.4) (layer "F.Cu") (net 1)))'
    )
    assert len(board.arcs) == 1
    arc = board.arcs[0]
    assert arc.net == "BYPASS"
    assert arc.width == _ARC_WIDTH_MM
    assert arc.layer == "F.Cu"
    assert arc.start == Point(10, 0)
    assert arc.mid == Point(7.071067812, 7.071067812)
    assert arc.end == Point(0, 10)
    # Quarter circle of radius 10: 10 * π/2.
    assert arc.length == pytest.approx(5 * math.pi)


def test_arc_track_kicad10_named_net() -> None:
    """KiCad 10's native format (20260206): the arc's net name is inline."""
    board = parse_board(
        '(kicad_pcb (version 20260206) (generator "pcbnew") (layers)'
        " (arc (start 10 0) (mid 0 10) (end -10 0) (width 0.4)"
        '  (layer "F.Cu") (net "BYPASS") (uuid "26b8a8c4-2af1-45bd")))'
    )
    assert len(board.arcs) == 1
    assert board.arcs[0].net == "BYPASS"
    # Semicircle of radius 10: 10 * π.
    assert board.arcs[0].length == pytest.approx(10 * math.pi)


def test_arc_track_degenerate_is_polyline_length() -> None:
    """A collinear arc has no circumcircle: the polyline length."""
    board = parse_board(
        "(kicad_pcb (layers)"
        " (arc (start 0 0) (mid 3 4) (end 6 8) (width 0.4)"
        '  (layer "F.Cu") (net "SIG")))'
    )
    assert board.arcs[0].length == pytest.approx(10.0)


def test_vias(board_pass: Board) -> None:
    assert len(board_pass.vias) == 1
    via = board_pass.vias[0]
    assert via.net == "GND"
    assert via.size == _VIA_SIZE_MM
    assert via.layers == ("F.Cu", "B.Cu")


def test_silkscreen_texts(board_pass: Board) -> None:
    texts = {t.text for t in board_pass.texts if t.layer == "F.SilkS"}
    assert {"oparroy", "test-board", "Kristoffer Koch", "2026-09-28", "v0.1.0"} <= texts


def test_serial_box(board_pass: Board) -> None:
    boxes = [r for r in board_pass.rects if r.layer == "F.SilkS"]
    assert len(boxes) == 1
    assert boxes[0].filled
    assert boxes[0].area == pytest.approx(90.0)


def test_outline(board_pass: Board) -> None:
    outline = [e for e in board_pass.edges if e.layer == "Edge.Cuts"]
    kinds = sorted(edge.kind for edge in outline)
    assert kinds == [EdgeKind.ARC] * 4 + [EdgeKind.LINE] * 4
    arcs = [edge for edge in outline if edge.kind is EdgeKind.ARC]
    assert all(arc.mid is not None for arc in arcs)


def test_keepout_zones(board_pass: Board) -> None:
    keepouts = [zone for zone in board_pass.zones if zone.keepout]
    assert len(keepouts) == _MOUNTING_HOLES
    assert all(len(zone.polygon) == _MOUNTING_HOLES for zone in keepouts)
    assert keepouts[0].layers == ("F.Cu", "B.Cu")


def test_power_and_mixed_inner_layers_count_as_copper() -> None:
    board = parse_board(
        '(kicad_pcb (layers (0 "F.Cu" signal) (1 "In1.Cu" power)'
        ' (2 "In2.Cu" mixed) (31 "B.Cu" signal)))'
    )
    assert board.copper_layers == ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")


def test_kicad10_named_nets() -> None:
    """KiCad 10's native format (20260206): net names inline, no code table."""
    board = parse_board(
        '(kicad_pcb (version 20260206) (generator "pcbnew") (layers)'
        ' (footprint "Lib:Name" (layer "F.Cu") (at 1 2 0)'
        '  (property "Reference" "J1" (at 0 0 0) (layer "F.SilkS"))'
        '  (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu")'
        '   (net "GND")))'
        ' (segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu")'
        '  (net "BYPASS"))'
        ' (via (at 2 2) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu")'
        '  (net "SIG"))'
        ' (segment (start 3 3) (end 4 4) (width 0.2) (layer "F.Cu") (net "")))'
    )
    assert board.nets == {}
    assert board.footprints[0].pads[0].net == "GND"
    assert [segment.net for segment in board.segments] == ["BYPASS", ""]
    assert board.vias[0].net == "SIG"


def test_malformed_net_code_raises_pcb_error() -> None:
    with pytest.raises(PcbError, match="expected an integer for net code"):
        parse_board(
            '(kicad_pcb (layers) (net 1 "GND")'
            ' (segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu") (net xx)))'
        )


def test_unknown_content_is_tolerated() -> None:
    board = parse_board(
        '(kicad_pcb (version 20240108) (generator "future-kicad")'
        " (layers)"
        ' (future_feature (with (nested "data")))'
        " (gr_line (start 0 0) (end 1 0) (stroke (width 0.05) (type solid))"
        '  (layer "Edge.Cuts") (width 0.05)))'
    )
    assert len(board.edges) == 1


def test_board_without_setup_or_general() -> None:
    board = parse_board("(kicad_pcb (layers))")
    assert board.thickness_mm is None
    assert board.net_classes == ()
    assert board.net_class_of("GND") is None


def test_footprint_rotation_and_pad_metadata() -> None:
    board = parse_board(
        '(kicad_pcb (layers) (footprint "Lib:R" (layer "F.Cu") (at 10 10 -90)'
        ' (property "Reference" "R1" (at 0 -2 90) (layer "F.SilkS"))'
        ' (pad "1" smd roundrect (at -0.825 0 270) (size 0.8 0.95)'
        '  (layers "F.Cu" "F.Mask" "F.Paste"))))'
    )
    footprint = board.footprints[0]
    assert footprint.rotation_deg == _FOOTPRINT_ROT_DEG
    pad = footprint.pads[0]
    assert pad.shape == "roundrect"
    assert pad.rotation_deg == _PAD_ROT_DEG
    assert pad.layers == ("F.Cu", "F.Mask", "F.Paste")


def test_board_position_applies_the_y_down_rotation() -> None:
    """A stored -90° takes footprint-local +x to board -y (pcbnew-verified)."""
    board = parse_board(
        "(kicad_pcb (layers)"
        ' (footprint "Lib:R" (layer "F.Cu") (at 121.92 80.01 -90)'
        '  (property "Reference" "R7" (at -2.54 -0.635 90) (layer "F.SilkS"))'
        '  (pad "1" smd rect (at -0.825 0 270) (size 0.8 0.95)'
        '   (layers "F.Cu")))'
        ' (footprint "Lib:J" (layer "B.Cu") (at 107.41 81.16 0)'
        '  (property "Reference" "J1" (at 0 0 0) (layer "B.SilkS"))'
        '  (pad "1" thru_hole circle (at -3.8 5.08) (size 1.7 1.7)'
        '   (drill 1.0) (layers "*.Cu" "*.Mask"))))'
    )
    r7, j1 = board.footprints
    assert r7.board_position(r7.pads[0].at) == pytest.approx(
        Point(121.92, 79.185), abs=1e-9
    )
    # Back-side footprints store pad coordinates pre-mirrored: one transform.
    assert j1.board_position(j1.pads[0].at) == pytest.approx(
        Point(103.61, 86.24), abs=1e-9
    )


def test_footprint_texts_skip_hidden() -> None:
    board = parse_board(
        '(kicad_pcb (layers) (footprint "Lib:R" (layer "F.Cu") (at 10 10 0)'
        ' (property "Reference" "R1" (at 0 -2 0) (layer "F.SilkS"))'
        ' (property "Value" "10k" (at 0 2 0) (layer "F.Fab"))'
        ' (property "Datasheet" "" (at 0 0 0) (layer "F.Fab") (hide yes))'
        ' (fp_text user "${REFERENCE}" (at 0 0 0) (layer "F.Fab"))))'
    )
    texts = board.footprints[0].texts
    assert [(t.text, t.layer, t.at) for t in texts] == [
        ("R1", "F.SilkS", Point(0, -2)),
        ("10k", "F.Fab", Point(0, 2)),
        ("${REFERENCE}", "F.Fab", Point(0, 0)),
    ]


def test_footprint_texts_skip_hidden_reference() -> None:
    board = parse_board(
        '(kicad_pcb (layers) (footprint "Lib:R" (layer "F.Cu") (at 10 10 0)'
        ' (property "Reference" "R1" (at 0 0 0) (layer "F.SilkS") (hide yes))'
        ' (fp_text user "X1" (at 0 0 0) (layer "F.SilkS") hide)))'
    )
    assert board.footprints[0].texts == ()


def test_footprint_sheetname() -> None:
    board = parse_board(
        '(kicad_pcb (layers) (footprint "Lib:R" (layer "F.Cu") (at 0 0)'
        ' (property "Reference" "R1" (at 0 0) (layer "F.SilkS"))'
        ' (sheetname "/WD1/"))'
        ' (footprint "MountingHole:H" (layer "F.Cu") (at 10 10)'
        ' (property "Reference" "H1" (at 0 0) (layer "F.SilkS"))))'
    )
    r1, h1 = board.footprints
    assert r1.sheetname == "/WD1/"
    assert h1.sheetname == ""


def test_node_board_sheetname_partition() -> None:
    """The board's sheets match the golden netlist's comp partition."""
    board = parse_board(_NODE_BOARD.read_text())
    counts = Counter(fp.sheetname for fp in board.footprints)
    assert counts == Counter({"/": 9, "/PHY1/": 14, "/SL1/": 7, "/WD1/": 5, "": 2})


def test_footprint_dnp_attribute() -> None:
    board = parse_board(
        "(kicad_pcb (layers)"
        ' (footprint "Lib:R" (layer "F.Cu") (at 0 0) (attr smd dnp)'
        '  (property "Reference" "R1" (at 0 0) (layer "F.SilkS")))'
        ' (footprint "Lib:R" (layer "F.Cu") (at 10 0) (attr smd)'
        '  (property "Reference" "R2" (at 0 0) (layer "F.SilkS"))))'
    )
    assert [fp.dnp for fp in board.footprints] == [True, False]
