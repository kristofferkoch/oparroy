"""Unrouted 55 mm input cell. Compare transformed KiCad lands and courtyards."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from itertools import combinations
from math import dist
from pathlib import Path

import pcbnew

from design import ci_pcb, x035_array, x035_full, x035_input
from design.x035_tile import CELL_MM, Pose
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    annotate,
    apply_annotation,
    emit_netlist,
    emit_pcb,
    emit_project,
)

# Cable probes and TVSs stay together on the tile side of the break switches.
_FIXED: dict[str, Pose] = {
    "TPA1": (2, 19, 0),
    "AC/D3": (4.6, 19, 0),
    "TPA2": (1.6, 34, 0),
    "AC/D1": (1.6, 31, -90),
    "TPA3": (40, 26, 0),
    "AC/D2": (42.55, 26, 0),
    "TPA4": (40, 34, 0),
    "AC/D4": (42.55, 34, 0),
}
_RX: dict[str, Pose] = {
    "U1": (16, 23, 0),
    "C1": (18.6, 23, -90),
    "D7": (12.1, 22, 0),
    "D8": (12.1, 26, 0),
    "D9": (16.6, 26.8, 180),
    "C5": (8.3, 21.8, 0),
    "C6": (8.3, 25.8, 0),
    "R5": (8.3, 23.8, 0),
    "R6": (8.3, 27.8, 0),
    "R3": (4.7, 21.8, 0),
    "R4": (4.7, 25.8, 0),
    "D10": (4.7, 30, 0),
    "D11": (4.7, 32.3, 0),
    "C3": (4.7, 34.5, 0),
    "R11": (8.3, 30, 0),
    "R12": (8.3, 32.3, 0),
    "C4": (8.3, 34.5, 0),
}
_TX: dict[str, Pose] = {
    "U2": (16, 31, 180),
    "C2": (16, 33.3, 0),
    "D5": (12.1, 34, 0),
    "D6": (12.1, 30, 0),
    "R1": (18.6, 31, 90),
    "R2": (16, 35.5, 180),
}
_ARRAY: dict[str, Pose] = {"west": (21.3, 31, 180), "east": (34, 30.6, 0)}
_PAYLOAD: dict[str, Pose] = {"filter": (21, 15.2, -90), "buttons": (30, 13.8, 90)}
_LAYOUTS = ("west", "split", "south")


def placement(board: Circuit, layout: str, array: str, payload: str) -> dict[str, Pose]:
    """Preserve fixture coordinates except for the declared group moves."""
    original = x035_full.placement()
    cx, cy, _ = original["T1/CORE/U1"]
    sites = {
        k: (x - cx + CELL_MM / 2, y - cy + CELL_MM / 2, a)
        for k, (x, y, a) in original.items()
        if k in board.parts
    }
    if layout not in _LAYOUTS:
        raise ValueError(layout)
    if layout == "south":
        for key, (x, y, a) in list(sites.items()):
            if key.startswith("T1/SL1/"):
                sites[key] = (x - 16, y - 8, a)
            if key.startswith("PLANE/R_"):
                sites[key] = (x, 52, a)
    return sites | interface(layout, array, payload)


def interface(layout: str, array: str, payload: str) -> dict[str, Pose]:
    """Local AC, probe and optional filter-pack sites for either board size."""
    sites = _FIXED.copy()
    sites["AC/RN1"] = _ARRAY[array]
    if payload != "singles":
        sites["RN2"] = _PAYLOAD[payload]
    for ref, pose in (_RX | _TX).items():
        sites[f"AC/{ref}"] = _position(layout, ref, pose)
    return sites


def _position(layout: str, ref: str, pose: Pose) -> Pose:
    x, y, angle = pose
    if layout == "south":
        return x + 18, y + 12.5, angle
    if layout == "split" and ref in _TX:
        return 53.4 - x, 75.1 - y, (angle + 180) % 360
    return pose


type Point = tuple[float, float]
type Edge = tuple[Point, Point]


def _tree(points: list[Point]) -> list[Edge]:
    """Euclidean minimum spanning tree of distinct connected land centres."""
    remaining = set(points)
    used = {min(remaining)}
    remaining -= used
    edges = []
    while remaining:
        _, a, b = min((dist(a, b), a, b) for a in used for b in remaining)
        edges.append((a, b))
        used.add(b)
        remaining.remove(b)
    return edges


def _crosses(first: Edge, second: Edge) -> bool:
    def side(edge: Edge, p: Point) -> float:
        (x, y), (u, v) = edge
        return (u - x) * (p[1] - y) - (v - y) * (p[0] - x)

    return all(
        side(a, b[0]) * side(a, b[1]) < 0 for a, b in ((first, second), (second, first))
    )


def measure(board: pcbnew.BOARD, refs: dict[str, str]) -> dict[str, float]:
    """Reject overlapping or out-of-cell courtyards and score actual pad positions."""
    boxes = {}
    pads = {}
    nets: dict[str, list[Point]] = {}
    for key, ref in refs.items():
        fp = board.FindFootprintByReference(ref)
        box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        limit = pcbnew.FromMM(CELL_MM)
        if not (
            0 < box.GetLeft() < box.GetRight() < limit
            and 0 < box.GetTop() < box.GetBottom() < limit
        ):
            raise ValueError(f"{key} courtyard outside cell")
        for other, existing in boxes.items():
            if box.Intersects(existing):
                raise ValueError(f"{key} overlaps {other}")
        boxes[key] = box
        for pad in fp.Pads():
            point = pcbnew.ToMM(pad.GetPosition())
            pads[key, pad.GetNumber()] = point
            name = pad.GetNetname()
            if name and name not in {"GND", "3V3", "3V3N"}:
                nets.setdefault(name, []).append(point)
    trees = {name: _tree(points) for name, points in nets.items()}
    lengths = {name: sum(dist(a, b) for a, b in edges) for name, edges in trees.items()}
    crossings = sum(
        _crosses(a, b)
        for first, second in combinations(trees.values(), 2)
        for a in first
        for b in second
    )
    return {
        "sites": len(refs),
        "uart": sum(lengths[n] for n in ("rx_a", "rx_b", "tx_a", "tx_b")),
        "clamp": max(
            dist(pads["AC/U2", u], pads[d, "3"])
            for u, d in (("6", "AC/D5"), ("4", "AC/D6"))
        ),
        "front": sum(v for n, v in lengths.items() if n.startswith("AC/")),
        "guard": lengths["AC/guard"],
        "filter": lengths["H1_filt"],
        "buttons": lengths["btn_a"] + lengths["btn_b"],
        "bypass": max(
            dist(pads[f"AC/U{i}", "5"], pads[f"AC/C{i}", "1"]) for i in (1, 2)
        ),
        "total": sum(lengths.values()),
        "crossings": crossings,
    }


def _write(folder: Path, board: Circuit, sites: dict[str, Pose]) -> dict[str, float]:
    refs = annotate(board)
    base = ci_pcb.spec()
    classes = tuple(
        replace(
            c,
            nets=("3V3N",)
            if c.name == "LocalPower"
            else tuple(n for n in c.nets if n in board.nets),
        )
        for c in base.net_classes
        if c.name != "USB"
    )
    spec = replace(base, name=board.name, net_classes=classes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{board.name}.kicad_pcb"
    path.with_suffix(".net").write_text(emit_netlist(apply_annotation(board, refs)))
    path.with_suffix(".json").write_text(refs.to_json())
    path.with_suffix(".kicad_pro").write_text(emit_project(spec))
    path.write_text(emit_pcb(spec))
    pcb = pcbnew.LoadBoard(str(path))
    outline = pcbnew.PCB_SHAPE(pcb)
    outline.SetShape(pcbnew.SHAPE_T_RECT)
    outline.SetLayer(pcbnew.Edge_Cuts)
    outline.SetStart(pcbnew.VECTOR2I_MM(0, 0))
    outline.SetEnd(pcbnew.VECTOR2I_MM(CELL_MM, CELL_MM))
    outline.SetWidth(pcbnew.FromMM(0.05))
    pcb.Add(outline)
    x035_array.populate(pcb, board, refs.refs, sites)
    metrics = measure(pcb, refs.refs)
    if not pcbnew.SaveBoard(str(path), pcb):
        raise OSError(path)
    return metrics


def generate(folder: Path) -> None:
    """Write all variants and machine-readable length estimates in mm."""
    libs = KiCadLibraries.from_env()
    results = {}
    for packed in (False, True):
        board = x035_input.capture(libs, packed=packed)
        for layout in _LAYOUTS:
            for array in _ARRAY:
                for payload in _PAYLOAD if packed else ("singles",):
                    name = f"{layout}-{array}-{payload}"
                    sites = placement(board, layout, array, payload)
                    results[name] = _write(folder / name, board, sites)
    (folder / "comparison.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
