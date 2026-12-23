"""Generate an unrouted X035 CI placement study from solved DSL captures."""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import replace
from importlib import import_module
from pathlib import Path

import pcbnew

from design import ci_board, ci_pcb, x035_array, x035_band, x035_clock, x035_periphery
from design.bins import C0603
from design.ci_tiles import MEASUREMENT_TILE
from design.node import TestPoint
from design.x035_core import X035Symbols
from design.x035_models import embed_models
from design.x035_pins import G8R6
from design.x035_tile import Pose
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    annotate,
    apply_annotation,
    emit_netlist,
    emit_pcb,
    emit_project,
    raise_on_errors,
    solve,
)

_NAME = "x035-ci-placement"
_LEGACY = Path(__file__).resolve().parents[1] / "boards/ci"
# Remove the internal comparator divider, feedback and legacy probe set.
_REPLACED = {
    "U1",
    "C1",
    "C2",
    "TP1",
    "TP2",
    "TP3",
    "TP4",
    "PHY1/Rth1",
    "PHY1/Rth2",
    "PHY1/Rfb",
}
_PORTS = {
    "rx_a": "opa_p",
    "rx_b": "opa_p_b",
    "tx_a": "txa_drv",
    "tx_b": "txb_drv",
    "VDD": "3V3N",
    "sdi_data": "swio",
}
# Keep independent RP2040 recovery separate from the tile probe.
_CONTACTS: dict[str, tuple[str, Pose]] = {
    "TPrun": ("sup_run", (52, 98.5, 0)),
    "TPswdio": ("sup_swdio", (54.6, 98.35, 0)),
    "TPswclk": ("sup_swclk", (57.5, 100.4, 0)),
    "TPground": ("GND", (55.5, 104, 0)),
    "TPvref": ("3V3", (58.5, 104, 0)),
    "TPboot": ("usb_boot", (81.5, 84, 0)),
    "TPbootgnd": ("GND", (84.5, 84, 0)),
    "TPwatch0": ("swio_a0", (91, 105.55, 0)),
    "TPwatch1": ("swio_a1", (87.5, 96.95, 0)),
    "TPwatch2": ("swio_a2", (132.85, 101, 0)),
    "TPwatchOE": ("oe_n", (91, 120.8, 0)),
}
_BAND_TOP = 65
_INSET = 6
_MOUNTS = {
    f"H{i}": (x, y, 0)
    for i, (x, y) in enumerate(
        (
            (x, y)
            for y in (_INSET, x035_array.HEIGHT - _INSET)
            for x in (_INSET, x035_array.WIDTH / 2, x035_array.WIDTH - _INSET)
        ),
        start=1,
    )
}
# Keep the stitching pool clear of the moved timer, buzzer, injection and
# measurement parts. Re-evaluate return transitions after routing.
_MOVES: dict[str, Pose] = {
    "SUP/X1": (52.25, 91.75, 180),
    "SUP/C2": (55.5, 90.125, 90),
    "SUP/C3": (49.3, 91.5, 90),
    "SUP/R5": (55.95, 92.5, 180),
    "ViaC4": (178, 151, 90),
    "ViaC9": (82, 139, 90),
    "ViaC10": (70, 44, 0),
    "ViaC12": (65, 40, 90),
    "ViaC17": (211, 81, 90),
    "ViaC26": (197, 75, 90),
    "ViaC27": (47, 69, 90),
    # Dedicate this 100 nF 3V3 bypass to flash pin 8.
    "ViaC28": (80.65, 88.43, 0),
}
# The legacy fixture supplies ViaC1..30. Only the X035 needs these extra
# 100 nF parts for debug and scan transfers (ci-layout.md#x035-return-paths).
_EXTRA_RETURNS: dict[str, Pose] = {
    "ViaC31": (121.4, 51.9, 0),
    "ViaC32": (153.9, 73.8, 90),
    "ViaC33": (151.4, 26.75, 180),
    "ViaC34": (183.9, 32.1, 180),
    "ViaC35": (198.2, 26.75, 0),
    "ViaC36": (142.1, 153.2, 0),
    "ViaC37": (93.5, 153.2, 0),
    "ViaC38": (41.2, 153.1, 0),
}
# Pair each routed return with 3V3 and GND drops. ViaC28 stays at the flash.
RETURN_SITES: dict[str, Pose] = {
    "ViaC1": (58.2, 115.85, 180),
    "ViaC2": (115.45, 95.2, 0),
    "ViaC3": (88.4, 111.05, 180),
    "ViaC4": (88.3, 100.5, 270),
    "ViaC5": (71.45, 114.4, 0),
    "ViaC6": (115.3, 105.6, 270),
    "ViaC7": (48.5, 99.15, 180),
    "ViaC8": (121.85, 75.55, 0),
    "ViaC9": (162.35, 68.6, 180),
    "ViaC10": (117.85, 115.65, 180),
    "ViaC11": (76.75, 60, 90),
    "ViaC12": (130.8, 91.2, 90),
    "ViaC13": (82.15, 107.3, 180),
    "ViaC14": (138.8, 107.5, 90),
    "ViaC15": (104.85, 119.3, 270),
    "ViaC16": (121.25, 93.2, 180),
    "ViaC17": (162.5, 121.9, 0),
    "ViaC18": (92.45, 75.2, 90),
    "ViaC19": (197.6, 153.1, 0),
    "ViaC20": (139.1, 72.7, 0),
    "ViaC21": (77.1, 132.7, 180),
    "ViaC22": (78.3, 102.1, 90),
    "ViaC23": (54.1, 77.8, 0),
    "ViaC24": (42.45, 75.3, 180),
    "ViaC25": (180, 64.1, 0),
    "ViaC26": (43.7, 26.8, 180),
    "ViaC27": (115.9, 66.1, 90),
    "ViaC29": (99.7, 26.8, 180),
    "ViaC30": (123.65, 106.15, 90),
    **_EXTRA_RETURNS,
}
_TILES = {f"T{i}" for i in range(8)}


def _retain(path: str) -> bool:
    root, _, local = path.partition("/")
    if root in _TILES:
        return local not in _REPLACED and not local.startswith("SL1/")
    return path != "SWIO/RUR"


def _bind(name: str) -> str:
    tile, _, port = name.partition("_")
    if tile in _TILES and port not in {"boot", "reset", "sdi_clock"}:
        return f"{tile}/{_PORTS.get(port, port)}"
    return name


def bind_watchdog(tile: str, wiring: dict[str, str]) -> None:
    """Reserve the trial watchdog drive and bypass sense leads on CI only."""
    for pad, net in (
        ("PB6", "ka" if tile == f"T{MEASUREMENT_TILE}" else "ka#a"),
        ("PB7", "sel"),
    ):
        lead = str(G8R6.pad(pad).pin)
        if lead in wiring:
            raise ValueError(f"{tile} already uses {pad}")
        wiring[lead] = f"{tile}/{net}"


def capture(libs: KiCadLibraries) -> Circuit:
    """Bind the selected physical pin assignment without running the optimizer."""
    return x035_band.remap(
        clustered_capture(libs), libs, _NAME, x035_band.ORDER, x035_band.signals()
    )


def clustered_capture(libs: KiCadLibraries) -> Circuit:
    """Join the physical endpoints without inheriting the V003 safety proofs."""
    result = Circuit(_NAME, X035Symbols(libs))
    for ref in _MOUNTS:
        result.part(
            ref,
            symbol="Mechanical:MountingHole",
            value="M3",
            footprint="MountingHole:MountingHole_3.2mm_M3",
        )
    fixture = ci_board.capture(libs, tlv1117lv=True)
    clusters = x035_array.capture(libs)
    clock = x035_clock.capture(libs)
    for source in (fixture, clusters, clock):
        raise_on_errors(solve(source).issues)
        for path, part in source.flatten().parts.items():
            if source is fixture and not _retain(path):
                continue
            wiring = {pin.number: pin.net.name for pin in part.pins if pin.net}
            if source is clusters:
                wiring = {number: _bind(name) for number, name in wiring.items()}
                if path.endswith("/CORE/U1"):
                    tile = path.split("/")[0]
                    # CI-only trial GPIOs for the watchdog drive and bypass sense.
                    bind_watchdog(tile, wiring)
            if path == "SWIO/SW1":
                wiring["4"] = "sdi_data_tree"
            if path == "SUP/U1":
                # The G8R6 has no V003 OPA output on the old supervisor tap.
                wiring = {n: v for n, v in wiring.items() if v != "T0/opo"}
                # Leave GPIO12 off the externally driven tile data bus.
                del wiring["15"]
                wiring.update({"24": "sup_swclk", "25": "sup_swdio", "26": "sup_run"})
            result.layout_part(part, wiring)
    _add_fixture_parts(result)
    return result


def _add_fixture_parts(result: Circuit) -> None:
    rails = result.nets
    for key, (net, _) in _CONTACTS.items():
        result.part(key, TestPoint(net, p=rails[net]))
    for key in _EXTRA_RETURNS:
        result.part(
            key,
            C0603("100n", a=rails["3V3"], b=rails["GND"]),
            note="X035 signal return stitching",
        )


def placement() -> dict[str, Pose]:
    """Distribute the AUX and observe groups across the centre band."""
    return clustered_placement() | x035_band.moves("band") | RETURN_SITES


def clustered_placement() -> dict[str, Pose]:
    """Keep fixed connectors and move the supervisor island as a unit."""
    sites = {
        **_MOUNTS,
        **{key: pose for key, (_, pose) in _CONTACTS.items()},
        **x035_array.placement(),
        **x035_periphery.placement(),
        **x035_clock.placement(),
    }
    original = pcbnew.LoadBoard(str(_LEGACY / "oparroy-ci.kicad_pcb"))
    paths = json.loads((_LEGACY / "placement-map.json").read_text())
    for fp in original.GetFootprints():
        path = paths[fp.GetReference()]
        if path in sites or not _retain(path):
            continue
        x, y = pcbnew.ToMM(fp.GetPosition())
        if path.startswith("SUP/") and y < _BAND_TOP:
            x += 17
            y += 40
        sites[path] = (x, y, fp.GetOrientationDegrees())
    # Pin 16 is the upper right pad for both shift register types.
    for group in ("AUX0", "AUX1", "AUX2", "OBS0", "OBS1"):
        x, y, _ = sites[f"PLANE/{group}/U1"]
        sites[f"PLANE/{group}/C1"] = (x + 5.75, y - 4.445, 0)
    sites.update(_MOVES)
    sites.update(_EXTRA_RETURNS)
    return sites


def _mount_keepouts(board: pcbnew.BOARD) -> None:
    """Reserve a 9 mm square on every copper layer for each standoff."""
    for ref, (x, y, _) in _MOUNTS.items():
        zone = pcbnew.ZONE(board)
        zone.SetZoneName(f"{ref} standoff")
        layers = pcbnew.LSET()
        for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            layers.addLayer(layer)
        zone.SetLayerSet(layers)
        zone.SetIsRuleArea(True)  # noqa: FBT003 — pcbnew API
        zone.SetDoNotAllowTracks(True)  # noqa: FBT003
        zone.SetDoNotAllowVias(True)  # noqa: FBT003
        # KiCad treats the NPTH drill itself as a pad. Check body clearance separately.
        zone.SetDoNotAllowPads(False)  # noqa: FBT003
        zone.SetDoNotAllowZoneFills(True)  # noqa: FBT003
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            zone.AppendCorner(pcbnew.VECTOR2I_MM(x + 4.5 * dx, y + 4.5 * dy), -1)
        board.Add(zone)


def _guides(board: pcbnew.BOARD, name: str) -> None:
    def label(name: str, x: float, y: float) -> None:
        text = pcbnew.PCB_TEXT(board)
        text.SetLayer(pcbnew.Dwgs_User)
        text.SetTextSize(pcbnew.VECTOR2I_MM(1.5, 1.5))
        text.SetTextThickness(pcbnew.FromMM(0.25))
        text.SetText(name)
        text.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        board.Add(text)

    for tile in range(8):
        x, y, _ = x035_array.placement()[f"T{tile}/CORE/U1"]
        box = pcbnew.PCB_SHAPE(board)
        box.SetShape(pcbnew.SHAPE_T_RECT)
        box.SetLayer(pcbnew.Dwgs_User)
        box.SetWidth(pcbnew.FromMM(0.1))
        box.SetStart(pcbnew.VECTOR2I_MM(x - 27.5, y - 27.5))
        box.SetEnd(pcbnew.VECTOR2I_MM(x + 27.5, y + 27.5))
        board.Add(box)
        role = "INPUT" if tile in ci_board.INPUT_TILES else "OUTPUT"
        if tile == MEASUREMENT_TILE:
            role = "MEASUREMENT"
        if tile == 0:
            role = "BOUNDARY"
        label(f"T{tile}  /  {role}", x, 5 if y < _BAND_TOP else 175)
    label("RP2040", 62, 106)
    label("SDI", 106, 106)
    label("UART", 144, 106)
    if name == _NAME:
        label("CENTRE BAND", 207, 106)
    else:
        label(name.upper(), 207, 106)


def bundle_libraries(directory: Path, full: Circuit) -> None:
    """Bundle only the land patterns used, so DRC works without global tables."""
    footprints = {str(part.footprint) for part in full.parts.values()}
    entries = [
        f'  (lib (name "{lib}") (type "KiCad") '
        f'(uri "${{KIPRJMOD}}/footprints/{lib}.pretty") (options "") (descr ""))'
        for lib in sorted({name.split(":")[0] for name in footprints})
    ]
    table = directory / "fp-lib-table"
    content = "(fp_lib_table\n  (version 7)\n" + "\n".join(entries) + "\n)\n"
    if table.exists() and table.read_text() != content:
        raise FileExistsError(f"Use a separate placement directory to preserve {table}")
    table.write_text(content)
    for name in sorted(footprints):
        lib, item = name.split(":")
        source = x035_array.library_path(lib) / f"{item}.kicad_mod"
        dest = directory / "footprints" / source.parent.name / source.name
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, dest)


def generate(directory: Path) -> Path:
    """Emit the editable KiCad sketch and a matching capture path index."""
    path = emit(directory, capture(KiCadLibraries.from_env()), placement())
    frame = {
        "order": x035_band.ORDER,
        "signals": x035_band.signals(),
        "tx": x035_band.TX,
        "rx": x035_band.RX,
    }
    path.with_suffix(".scan.json").write_text(json.dumps(frame, indent=2) + "\n")
    (directory / "x035_scan.hpp").write_text(x035_band.header())
    return path


def emit(directory: Path, full: Circuit, sites: dict[str, Pose]) -> Path:
    """Write a named placement study from one capture and its matching sites."""
    refs = annotate(full)
    annotated = apply_annotation(full, refs)
    base = ci_pcb.spec()
    classes = tuple(
        replace(c, nets=tuple(n for n in c.nets if n in full.nets))
        for c in base.net_classes
    )
    spec = replace(base, name=full.name, net_classes=classes)
    directory.mkdir(exist_ok=True, parents=True)
    bundle_libraries(directory, full)
    path = directory / f"{full.name}.kicad_pcb"
    path.with_suffix(".net").write_text(emit_netlist(annotated))
    path.with_suffix(".json").write_text(ci_board.placement_map_json(annotated))
    path.with_suffix(".kicad_pro").write_text(emit_project(spec))
    path.write_text(emit_pcb(spec))
    board = pcbnew.LoadBoard(str(path))
    x035_array.outline(board)
    _mount_keepouts(board)
    _guides(board, full.name)
    x035_array.populate(board, full, refs.refs, sites)
    for fp in board.GetFootprints():
        if not fp.GetFPIDAsString().startswith("MountingHole:"):
            fp.Reference().SetLayer(pcbnew.F_SilkS)
            fp.Reference().SetVisible(True)  # noqa: FBT003 — pcbnew positional API
    import_module("boards.ci.grid-layout").place_references(board)
    if not pcbnew.SaveBoard(str(path), board):
        raise OSError(path)
    embed_models(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
