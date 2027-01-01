"""Read the saved board back, including the handoff from the old fixture."""

import json
import math
import shutil
import subprocess
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest

from oparroy.dsl import (
    Board,
    Circuit,
    EdgeKind,
    Footprint,
    KiCadLibraries,
    LayoutRules,
    Point,
    Tier,
    annotation_from_pcb,
    check_layout,
    parse_board,
)

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import scan_order  # noqa: E402
from design import ci_dfm, ci_quote, x035_array, x035_full  # noqa: E402

_COUNT = 654


@pytest.mark.heavy
def test_full_placement(tmp_path: Path, kicad_libs: KiCadLibraries) -> None:
    path = x035_full.generate(tmp_path)
    names = json.loads(path.with_suffix(".json").read_text())
    _check_band(path, names)
    text = path.read_text()
    board = parse_board(text)
    _check_mechanics(board, path)
    circuit = x035_full.capture(kicad_libs)
    assert annotation_from_pcb(circuit, text).refs == {v: k for k, v in names.items()}
    assert len(board.footprints) == _COUNT
    assert not board.segments
    assert not board.vias
    placed = {names[fp.ref]: fp for fp in board.footprints}
    assert placed.keys() == circuit.parts.keys()
    for key, fp in placed.items():
        part = circuit.parts[key]
        assert fp.lib == part.footprint
        assert fp.dnp == part.dnp
        assert fp.layer == "F.Cu"
        expected = {p.number: p.net.name for p in part.pins if p.net}
        assert {pad.number: pad.net for pad in fp.pads if pad.net} == expected, key
        for pad in fp.pads:
            assert pad.net == expected.get(pad.number), key

    def net(key: str, number: str) -> str | None:
        return next(p.net for p in placed[key].pads if p.number == number)

    for index in range(8):
        t = f"T{index}"
        u = f"{t}/CORE/U1"
        assert net(u, "6") == net(f"{t}/C1", "1") == f"{t}/3V3N"
        assert net(u, "7") == "GND"
        assert net(u, "1") == net(f"{t}/TP3", "1") == f"{t}_sdi_clock"
        assert net(u, "28") == net(f"{t}/TP4", "1") == f"{t}/swio"
        for uart, series, pin in (
            ("12", "Rar", "2"),
            ("19", "Rbr", "2"),
            ("11", "Rbt", "1"),
            ("18", "SW1", "1"),
        ):
            assert net(u, uart) == net(f"{t}/PHY1/{series}", pin) is not None
        assert (
            net(u, "21") == net(f"{t}/WD1/Rs", "1")
            if index == x035_full.MEASUREMENT_TILE
            else net(u, "21") == net(f"{t}/FI1/SWKA", "4")
        )
        assert net(u, "22") == net(f"{t}/WD1/Cs", "1") == f"{t}/sel"
        assert net(u, "25") == f"{t}/debug_tx"
    assert net("SWIO/SW1", "4") == "sdi_data_tree"
    assert net("SUP/U1", "15") is None
    assert net("CLK_GATE/TPdata", "1") == net("CLK_GATE/SWD", "4") == "swio"
    _challenge_recovery(placed)
    _challenge_monitors(placed)
    assert circuit.parts["SUP/R1"].value == "1k"
    assert net("SUP/R1", "1") == net("SUP/U1", "56") == "SUP/qspi_ss"
    assert net("SUP/U1", "13") is None
    assert "SWIO/RUR" not in placed
    assert "T0/PHY1/Rfb" not in placed
    assert net("SUP/U2", "8") == net("ViaC28", "1") == "3V3"
    report = tmp_path / "drc.json"
    cli = shutil.which("kicad-cli")
    if cli is None:
        pytest.skip("kicad-cli not provisioned")
    subprocess.run(  # noqa: S603 — pinned KiCad CLI, generated board
        [cli, "pcb", "drc", "--format", "json", "-o", str(report), str(path)],
        check=True,
    )
    result = json.loads(report.read_text())
    assert not result["violations"]
    assert result["unconnected_items"]


@pytest.mark.parametrize("lead", ["21", "22"])
def test_ci_watchdog_cannot_take_an_allocated_pin(lead: str) -> None:
    with pytest.raises(ValueError, match="already uses"):
        x035_full.bind_watchdog("T0", {lead: "occupied"})


def test_protect_existing_project(tmp_path: Path, kicad_libs: KiCadLibraries) -> None:
    table = tmp_path / "fp-lib-table"
    table.write_text("user table")
    with pytest.raises(FileExistsError, match="separate placement"):
        x035_full.bundle_libraries(tmp_path, Circuit("empty", kicad_libs))
    assert table.read_text() == "user table"


def test_missing_connected_pad(kicad_libs: KiCadLibraries) -> None:
    circuit = Circuit("missing pad", kicad_libs)
    part = circuit.part(
        "R1",
        symbol="Device:R",
        value="1k",
        footprint="TestPoint:TestPoint_Pad_1.5x1.5mm",
    )
    circuit.connect(circuit.net("rail"), part.pin(2))
    with pytest.raises(ValueError, match="missing connected pads"):
        x035_array.populate(pcbnew.BOARD(), circuit, {"R1": "R1"}, {"R1": (2, 2, 0)})


def _challenge_monitors(placed: dict[str, Footprint]) -> None:
    def check(parts: dict[str, Footprint]) -> None:
        for key, expected in (
            ("TPwatch0", "swio_a0"),
            ("TPwatch1", "swio_a1"),
            ("TPwatch2", "swio_a2"),
            ("TPwatchOE", "oe_n"),
        ):
            assert parts[key].pads[0].net == expected, key

    check(placed)
    with pytest.raises(AssertionError, match="TPwatchOE"):
        check(placed | {"TPwatchOE": placed["CLK_GATE/TPenable"]})


def _challenge_recovery(placed: dict[str, Footprint]) -> None:
    _check_recovery(placed)
    chip = placed["SUP/U1"]
    tied = tuple(replace(p, net="3V3") if p.number == "26" else p for p in chip.pads)
    with pytest.raises(AssertionError, match="sup_run"):
        _check_recovery(placed | {"SUP/U1": replace(chip, pads=tied)})


def _check_recovery(placed: dict[str, Footprint]) -> None:
    for net, contact, source, pin in (
        ("sup_run", "TPrun", "SUP/U1", "26"),
        ("sup_swclk", "TPswclk", "SUP/U1", "24"),
        ("sup_swdio", "TPswdio", "SUP/U1", "25"),
        ("usb_boot", "TPboot", "SUP/R1", "2"),
    ):
        ends = {
            (path, pad.number)
            for path, fp in placed.items()
            for pad in fp.pads
            if pad.net == net
        }
        assert ends == {(contact, "1"), (source, pin)}, net
    for key, net in (("TPvref", "3V3"), ("TPground", "GND"), ("TPbootgnd", "GND")):
        assert placed[key].pads[0].net == net


def _check_band(path: Path, names: dict[str, str]) -> None:
    physical = scan_order.layout(pcbnew.LoadBoard(str(path)), names)
    data = json.loads(path.with_suffix(".scan.json").read_text())
    assert data["order"] == list(physical.order)
    assert data["signals"] == {slot: net for slot, (net, _) in physical.slots.items()}
    summary = scan_order.estimate(physical, physical.order)
    assert summary.longest_serial_mm == pytest.approx(77.0735, abs=0.001)
    assert summary.crossings == 627  # noqa: PLR2004 — selected seed
    header = (path.parent / "x035_scan.hpp").read_text()
    for direction in ("tx", "rx"):
        section = header.split(f"namespace {direction} {{")[1].split("}")[0]
        for index, net in enumerate(data[direction]):
            if net is not None:
                key = net.lower().replace("/", "_")
                assert f"unsigned {key} = {index}U;" in section


def _check_mechanics(board: Board, path: Path) -> None:
    arcs = [e for e in board.edges if e.layer == "Edge.Cuts" and e.kind == EdgeKind.ARC]
    assert len(arcs) == 4  # noqa: PLR2004 — one radius per corner
    assert not check_layout(board, LayoutRules(min_corner_radius_mm=4))
    holes = {
        fp.ref: fp
        for fp in board.footprints
        if fp.lib == "MountingHole:MountingHole_3.2mm_M3"
    }
    assert {fp.at for fp in holes.values()} == {
        Point(x, y) for x in (6, 120, 234) for y in (6, 174)
    }
    loaded = pcbnew.LoadBoard(str(path))
    _check_economic(board, loaded)
    _probe_access(loaded, json.loads(path.with_suffix(".json").read_text()))
    assert len(ci_dfm.legend_review(loaded)) == 1
    _challenge_assembly(board, loaded)
    zones = {z.GetZoneName(): z for z in loaded.Zones() if z.GetIsRuleArea()}
    for ref, hole in holes.items():
        (pad,) = hole.pads
        assert pad.kind == "np_thru_hole"
        assert pad.drill == Point(3.2, 3.2)
        zone = zones[f"{ref} standoff"]
        assert zone.GetDoNotAllowTracks()
        assert zone.GetDoNotAllowVias()
        assert zone.GetDoNotAllowZoneFills()
        assert all(
            zone.IsOnLayer(loaded.GetLayerID(layer)) for layer in board.copper_layers
        )
        box = zone.GetBoundingBox()
        assert pcbnew.ToMM(box.GetCenter()) == (hole.at.x, hole.at.y)
        assert pcbnew.ToMM(box.GetSize()) == pytest.approx((9, 9))
        assert [
            f.GetReference()
            for f in loaded.GetFootprints()
            if f.GetBoundingBox(False, False).Intersects(box)  # noqa: FBT003
        ] == [ref]


def _probe_access(board: pcbnew.BOARD, names: dict[str, str]) -> None:
    # Reserve a 2.5 mm diameter around each pogo axis on the populated side.
    contacts = {
        "TPrun",
        "TPswdio",
        "TPswclk",
        "TPboot",
        "TPground",
        "TPbootgnd",
        "TPvref",
        "CLK_GATE/TPdata",
        "CLK_GATE/TPenable",
        "CLK_GATE/TPclk",
        "TPwatch0",
        "TPwatch1",
        "TPwatch2",
        "TPwatchOE",
    }
    parts = {names[f.GetReference()]: f for f in board.GetFootprints()}
    boxes = {k: fp.GetBoundingBox(False, False) for k, fp in parts.items()}  # noqa: FBT003
    for key in contacts:
        pad = parts[key].FindPadByNumber("1")
        assert pad.IsOnLayer(pcbnew.F_Mask)
        assert pcbnew.ToMM(pad.GetSize()) == (1.5, 1.5)
        pos = pad.GetPosition()
        for other, box in boxes.items():
            if other == key:
                continue
            lo, hi = box.GetOrigin(), box.GetEnd()
            dx = max(lo.x - pos.x, pos.x - hi.x, 0)
            dy = max(lo.y - pos.y, pos.y - hi.y, 0)
            assert math.hypot(dx, dy) >= pcbnew.FromMM(1.25), (key, other)


def _check_economic(board: Board, loaded: pcbnew.BOARD) -> None:
    """Single-board, four-layer order in docs/ci-quote.md#economic-pcba."""
    edges = [e for e in board.edges if e.layer == "Edge.Cuts"]
    points = [pt for e in edges for pt in (e.start, e.mid, e.end) if pt]
    xs, ys = [pt.x for pt in points], [pt.y for pt in points]
    short, long = sorted((max(xs) - min(xs), max(ys) - min(ys)))
    assert 10 <= short <= 470  # noqa: PLR2004 — single PCB, mm
    assert long <= 500  # noqa: PLR2004 — single PCB, mm
    assert len(board.copper_layers) == 4  # noqa: PLR2004 — selected stack
    assert board.thickness_mm == 1.6  # noqa: PLR2004 — green ENIG option
    hand = set()
    for fp in board.footprints:
        if fp.lib.startswith("MountingHole:"):
            continue
        assert fp.layer == "F.Cu"
        assert any(t.text == fp.ref and t.layer == "F.SilkS" for t in fp.texts), fp.ref
        if fp.dnp or fp.lib.startswith("TestPoint:"):
            continue
        part = loaded.FindFootprintByReference(fp.ref)
        source = ci_quote.source_for(part.GetValue(), fp.lib)
        if source.tier == Tier.NONE:
            hand.add(fp.ref)
            continue
        assert source.tier in (Tier.BASIC, Tier.EXTENDED)
        ci_quote.check_paste(part)
        _check_package(fp)
    assert hand == {"J1", "J3", "RV1", "RV2", "RV3", "RV4"}


def _check_package(fp: Footprint) -> None:
    # The current chip passives are all 0603 or larger. Review new families.
    if fp.lib.startswith(("Capacitor_SMD:", "Resistor_SMD:", "LED_SMD:", "Oparroy:R_")):
        assert any(size in fp.lib for size in ("_0402_", "_0603_", "_1206_")), fp.ref
    if fp.lib.startswith("Package_"):
        assert "BGA" not in fp.lib, "review ball pitch before adding a BGA"
        pads = [p for p in fp.pads if p.number and "F.Cu" in p.layers]
        pitch = min(
            math.hypot(a.at.x - b.at.x, a.at.y - b.at.y)
            for a, b in combinations(pads, 2)
            if a.number != b.number
        )
        assert round(pitch, 6) >= 0.4, fp.ref  # noqa: PLR2004 — minimum lead pitch, mm


def _challenge_assembly(board: Board, loaded: pcbnew.BOARD) -> None:
    rp = next(fp for fp in board.footprints if "QFN-56-" in fp.lib)
    # Compress the lead pitch while leaving the library name unchanged.
    pads = tuple(replace(p, at=Point(p.at.x * 0.9, p.at.y)) for p in rp.pads)
    with pytest.raises(AssertionError, match=rp.ref):
        _check_package(replace(rp, pads=pads))
    with pytest.raises(AssertionError, match=rp.ref):
        _check_economic(replace(board, footprints=(replace(rp, texts=()),)), loaded)
    with pytest.raises(AssertionError):
        _check_economic(replace(board, thickness_mm=0.8), loaded)
