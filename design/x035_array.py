"""Build the eight X035 local clusters for CI placement review."""

from __future__ import annotations

import argparse
import os
from dataclasses import replace
from pathlib import Path

import pcbnew

from design import ci_pcb, x035_node, x035_tile
from design.ci_tiles import CI_STATUS_LEDS
from design.x035_core import X035Symbols
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    annotate,
    apply_annotation,
    check,
    emit_netlist,
    emit_pcb,
    emit_project,
    raise_on_errors,
    solve,
)
from oparroy.dsl.kicad_emit import part_tstamp

_NAME = "x035-ci-clusters"
_COLUMNS = 4
_MARGIN = 10
_BAND = 50


def capture(libs: KiCadLibraries) -> Circuit:
    """Reserve independent supplies and I/O, with only ground shared."""
    array = Circuit(_NAME, X035Symbols(libs))
    ground = array.net("GND")
    ports = x035_node.capture(libs, status_leds=CI_STATUS_LEDS).ports
    for tile in range(8):
        root = f"T{tile}"
        connections = {
            name: ground if name == "GND" else array.port(f"{root}_{name}")
            for name in ports
        }
        array.instance(
            root, x035_node.X035Node(status_leds=CI_STATUS_LEDS), **connections
        )
    return array


def placement() -> dict[str, x035_tile.Pose]:
    """Follow ring order clockwise around the reserved supervisor band."""
    result = {}
    for tile in range(8):
        bottom = tile >= _COLUMNS
        column = 7 - tile if bottom else tile
        ox = _MARGIN + column * x035_tile.CELL_MM
        oy = _MARGIN + (x035_tile.CELL_MM + _BAND if bottom else 0)
        for path, (x, y, angle) in x035_tile.placement(bottom=bottom).items():
            result[f"T{tile}/{path}"] = ox + x, oy + y, angle
    return result


def _outline(board: pcbnew.BOARD) -> None:
    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(pcbnew.FromMM(0.05))
    edge.SetStart(pcbnew.VECTOR2I(0, 0))
    width = 2 * _MARGIN + _COLUMNS * x035_tile.CELL_MM
    height = 2 * _MARGIN + 2 * x035_tile.CELL_MM + _BAND
    edge.SetEnd(pcbnew.VECTOR2I_MM(width, height))
    board.Add(edge)


def _populate(board: pcbnew.BOARD, flat: Circuit, refs: dict[str, str]) -> None:
    nets = {}
    for name in flat.nets:
        net = board.FindNet(name)
        if not net:
            net = pcbnew.NETINFO_ITEM(board, name)
            board.Add(net)
        nets[name] = net
    positions = placement()
    if positions.keys() != flat.parts.keys():
        raise ValueError("CI cluster placement differs from capture")
    root = Path(os.environ["OPARROY_KICAD_FOOTPRINT_DIR"])
    for path, part in flat.parts.items():
        lib, item = str(part.footprint).split(":")
        fp = pcbnew.FootprintLoad(str(root / f"{lib}.pretty"), item)
        fp.SetFPID(pcbnew.LIB_ID(lib, item))
        fp.SetReference(refs[path])
        fp.SetValue(part.value)
        fp.Reference().SetVisible(False)  # noqa: FBT003 — pcbnew positional API
        fp.Value().SetVisible(False)  # noqa: FBT003 — pcbnew positional API
        fp.SetPath(pcbnew.KIID_PATH("/" + str(part_tstamp(flat.name, path))))
        x, y, angle = positions[path]
        fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        fp.SetOrientationDegrees(angle)
        board.Add(fp)
        for pin in part.pins:
            if pin.net:
                fp.FindPadByNumber(pin.number).SetNet(nets[pin.net.name])


def generate(directory: Path) -> Path:
    """Emit a new placement-only project without touching the legacy layout."""
    libs = KiCadLibraries.from_env()
    array = capture(libs)
    raise_on_errors(solve(array).issues)
    raise_on_errors(check(array, footprints=libs))
    annotation = annotate(array)
    base = ci_pcb.spec()
    classes = tuple(
        replace(c, nets=tuple(f"T{i}_VDD" for i in range(8)))
        if c.name == "LocalPower"
        else c
        for c in base.net_classes
        if c.name in {"Default", "LocalPower"}
    )
    spec = replace(base, name=_NAME, net_classes=classes)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{_NAME}.kicad_pcb"
    path.with_suffix(".net").write_text(
        emit_netlist(apply_annotation(array, annotation))
    )
    path.with_suffix(".kicad_pro").write_text(emit_project(spec))
    path.write_text(emit_pcb(spec))
    board = pcbnew.LoadBoard(str(path))
    _outline(board)
    _populate(board, array.flatten(), annotation.refs)
    if not pcbnew.SaveBoard(str(path), board):
        raise OSError(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
