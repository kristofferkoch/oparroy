"""Place the CI board as a deterministic, editable first layout sketch.

Run with KiCad's Python (inside the nix dev shell)::

    python boards/ci/grid-layout.py

The default input is the sibling ``oparroy-ci.kicad_pcb`` and the board is
updated in place. Pass another board path, or ``--output FILE``, to stage the
result elsewhere. ``placement-map.json`` must be current; capture paths, not
reference designators, drive placement.

This is a placement aid, not an autorouter. T0-T3 run left-to-right across the
top and T7-T4 run left-to-right across the bottom, so the logical ring follows
a horseshoe. Each MCU sits in the middle of its cell, its PHY follows signal
order, and its scan register and pull-downs form an inner-edge array. The
center carries the supervisor, power, debug trees, and aux/observe registers.
The bottom row mirrors local X coordinates but stays on the front side.

The script replaces the board's single rectangular Edge.Cuts outline and owns
the ``grid-layout`` documentation group and ``critical-routes`` tracks, vias,
and zones. Existing scan-plane labels follow their footprints. Nets, reference
designators, footprint layers, project settings, and routing objects outside
those groups are otherwise untouched. Save manual work before running in place;
re-running is deterministic.
"""

from __future__ import annotations

import argparse
import heapq
import itertools
import json
import math
import subprocess
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import pcbnew

_BOARD_WIDTH = 240.0
_BOARD_HEIGHT = 180.0
_TILE_WIDTH = 55.0
_TILE_HEIGHT = 55.0
_BOARD_MARGIN = 10.0
_CENTER_Y = 65.0
_GROUP_NAME = "grid-layout"
_ROUTING_GROUP_NAME = "critical-routes"
_TEXT_MM = 1.5
_ROUTE_UUID_NS = uuid.uuid5(uuid.NAMESPACE_URL, "https://oparroy.koch.no/ci/routes")
_ROUTE_GRID_MM = 0.25
_ROUTE_NODE_LIMIT = 50_000
_MIN_ROUTE_POINTS = 2
_CLEARANCE_PROBE_LIMIT_MM = 0.01
_COORDINATE_TOLERANCE_MM = 0.001
_BACK_ORTHOGONAL_LIMIT_MM = 5.0


@dataclass(frozen=True, slots=True)
class _Point:
    x: float
    y: float
    angle: float = 0.0

    def distance(self, other: _Point) -> float:
        return math.hypot(self.x - other.x, self.y - other.y)


class _Layout:
    def __init__(self, board: pcbnew.BOARD, mapping: dict[str, str]) -> None:
        self.board = board
        self.parts = {
            path: board.FindFootprintByReference(ref) for ref, path in mapping.items()
        }
        self.placed: set[str] = set()

    def place(self, path: str, point: _Point) -> None:
        if path in self.placed:
            msg = f"placement rule used {path} twice"
            raise RuntimeError(msg)
        footprint = self.parts.get(path)
        if footprint is None:
            msg = f"placement rule names missing footprint {path}"
            raise RuntimeError(msg)
        footprint.SetPosition(
            pcbnew.VECTOR2I(pcbnew.FromMM(point.x), pcbnew.FromMM(point.y))
        )
        footprint.SetOrientationDegrees(point.angle)
        self.placed.add(path)

    def optional(self, path: str, point: _Point) -> None:
        if path in self.parts:
            self.place(path, point)

    def grid(
        self,
        paths: list[str],
        *,
        xs: list[float],
        ys: list[float],
        transform: Callable[[_Point], _Point] | None = None,
        angle: float = 0.0,
    ) -> None:
        if len(paths) > len(xs) * len(ys):
            msg = f"grid has {len(xs) * len(ys)} slots for {len(paths)} parts"
            raise RuntimeError(msg)
        for index, path in enumerate(paths):
            point = _Point(xs[index % len(xs)], ys[index // len(xs)], angle)
            # Reserve the original filter slot so neighbouring parts stay put.
            if path == "T6/FI1/CFC":
                self.place(path, _Point(81, 144.275, 90))
            else:
                self.place(path, transform(point) if transform else point)

    def finish(self) -> None:
        missing = sorted(set(self.parts) - self.placed)
        if missing:
            msg = f"no placement rule for {len(missing)} parts: {', '.join(missing)}"
            raise RuntimeError(msg)


def _tile_layout(  # noqa: PLR0915 — explicit deterministic part slots
    layout: _Layout, tile: int, column: int, *, bottom: bool
) -> None:
    root = f"T{tile}"
    ox = _BOARD_MARGIN + column * _TILE_WIDTH
    oy = _BOARD_MARGIN if not bottom else _CENTER_Y + 50.0
    base_angle = 180.0 if bottom else 0.0

    def point(x: float, y: float, angle: float = 0.0) -> _Point:
        return _Point(
            ox + (_TILE_WIDTH - x if bottom else x),
            oy + y,
            (base_angle + angle) % 360.0,
        )

    def place(path: str, x: float, y: float, angle: float = 0.0) -> None:
        layout.place(path, point(x, y, angle))

    def optional(path: str, x: float, y: float, angle: float = 0.0) -> None:
        layout.optional(path, point(x, y, angle))

    place(f"{root}/U1", 27.5, 32.0)
    place(f"{root}/C1", 23.5, 26.5)
    place(f"{root}/C2", 31.5, 26.5)
    for index in range(4):
        place(f"{root}/TP{index + 1}", 28.0 + 6.0 * index, 20.0)

    # Ring A reads upstream to downstream; ring B reads in the return direction.
    place(f"{root}/PHY1/Rar", 4.0, 28.0)
    place(f"{root}/PHY1/SW1", 11.0, 28.0)
    place(f"{root}/PHY1/Rat", 18.0, 28.0)
    place(f"{root}/PHY1/Rbr", 4.0, 33.0)
    place(f"{root}/PHY1/Rbt", 18.0, 33.0)
    if tile == 0:
        place(f"{root}/PHY1/Rsel", 14.0, 46.0)
        place(f"{root}/PHY1/Rth2", 9.0, 43.0)
        place(f"{root}/PHY1/Rth1", 13.0, 40.0)
    optional(f"{root}/PHY1/Dar", 2.0, 21.0)
    optional(f"{root}/PHY1/Dbt", 6.0, 21.0)
    phy_rest = sorted(
        path
        for path in layout.parts
        if path.startswith(f"{root}/PHY1/") and path not in layout.placed
    )
    layout.grid(
        phy_rest,
        xs=[4.0, 11.0, 18.0],
        ys=[38.0, 43.0],
        transform=lambda p: point(p.x, p.y, p.angle),
    )

    if tile == 0:
        place(f"{root}/FI1/SWAB", 36.0, 50.5)
        place(f"{root}/FI1/SWKA", 54.0, 51.0)
        place(f"{root}/FI1/SWWD", 54.0, 43.0)
        place(f"{root}/FI1/SWBV", 54.0, 38.0)
    fi_parts = sorted(
        path
        for path in layout.parts
        if path.startswith(f"{root}/FI1/") and path not in layout.placed
    )
    layout.grid(
        fi_parts,
        xs=[36.0, 42.0, 48.0, 54.0],
        ys=[23.0, 27.0, 31.0, 35.0, 39.0, 43.0],
        transform=lambda p: point(p.x, p.y, p.angle),
    )
    if tile == 0:
        place(f"{root}/WD1/Cs", 15.0, 48.0)
        place(f"{root}/WD1/Cp", 15.0, 43.0)
        place(f"{root}/WD1/D1", 22.0, 58.0)
        place(f"{root}/WD1/Rb", 21.0, 46.0)
        place(f"{root}/WD1/Rs", 20.0, 43.0)
    watchdog = sorted(
        path
        for path in layout.parts
        if path.startswith(f"{root}/WD1/") and path not in layout.placed
    )
    layout.grid(
        watchdog,
        xs=[23.0, 27.5, 31.5],
        ys=[38.0, 43.0],
        transform=lambda p: point(p.x, p.y, p.angle),
    )

    leds = sorted(path for path in layout.parts if path.startswith(f"{root}/SL1/"))
    layout.grid(
        leds,
        xs=[3.0, 9.0, 15.0, 21.0, 27.0, 33.0, 39.0],
        ys=[3.0],
        transform=lambda p: point(p.x, p.y, p.angle),
    )
    for name, x in (("POT1", 10.0), ("SWA", 30.0), ("SWB", 45.0)):
        optional(f"{root}/{name}", x, 13.0, -base_angle if name == "POT1" else 0.0)
    optional(f"{root}/BZ1", 42.0, 11.0)
    if tile == 0:
        place("T0/RBZ", 32.9, 32.15, 90.0)
    optional(f"{root}/J1", 4.0, 13.0, 90.0)

    tile_scan = f"PLANE/{root}"
    place(f"{tile_scan}/U1", 7.0, 51.0)
    place(f"{tile_scan}/C1", 14.0, 51.0)
    pulls = sorted(path for path in layout.parts if path.startswith(f"PLANE/R_{root}_"))
    layout.grid(
        pulls,
        xs=[21.0 + 4.5 * index for index in range(7)],
        ys=[54.0],
        transform=lambda p: point(p.x, p.y, 90.0),
    )

    special = {f"{root}/U1", f"{root}/C1", f"{root}/C2", f"{root}/J1"}
    special.update(f"{root}/TP{index + 1}" for index in range(4))
    special.update(f"{root}/{name}" for name in ("POT1", "SWA", "SWB", "BZ1"))
    payload_rest = sorted(
        path
        for path in layout.parts
        if path.startswith(f"{root}/")
        and "/" not in path[len(root) + 1 :]
        and path not in layout.placed
        and path not in special
    )
    layout.grid(
        payload_rest,
        xs=[4.0, 10.0, 16.0, 22.0, 28.0],
        ys=[23.5],
        transform=lambda p: point(p.x, p.y, p.angle),
    )


# Group scan and ADC transitions within 5 mm of both pads.
_STITCHING = {
    "ViaC1": _Point(66.5, 167),
    "ViaC2": _Point(36.5, 67),
    "ViaC3": _Point(79, 78.75),
    "ViaC4": _Point(181, 158.75),
    "ViaC5": _Point(187.5, 88.5),
    "ViaC6": _Point(187, 78.25, 90),
    "ViaC7": _Point(34.5, 53.25),
    "ViaC8": _Point(64, 66.375),
    "ViaC9": _Point(75.375, 142.75, 90),
    "ViaC10": _Point(73, 48.75),
    "ViaC11": _Point(55.75, 60.5, -90),
    "ViaC12": _Point(64.25, 44.725, -45),
    "ViaC13": _Point(24.625, 68.25),
    "ViaC14": _Point(32, 75.75),
    "ViaC15": _Point(84.625, 89),
    "ViaC16": _Point(212.75, 87.625, 90),
    "ViaC17": _Point(208, 79.75, 90),
    "ViaC18": _Point(64.875, 56.25, 90),
    "ViaC19": _Point(65.25, 63.75),
    "ViaC20": _Point(142.125, 77.5, 90),
    "ViaC21": _Point(26.875, 63.125, 90),
    "ViaC22": _Point(32, 90.125),
    "ViaC23": _Point(129.375, 75.125),
    "ViaC24": _Point(156.75, 114.5),
    "ViaC25": _Point(161.8, 68.5),
    "ViaC26": _Point(196.65, 70.36, 90),
    "ViaC27": _Point(47.75, 72, 90),
    "ViaC28": _Point(76.375, 89),
    "ViaC29": _Point(174.5, 70.25),
    "ViaC30": _Point(77.225, 64.3),
}

# Via offsets from the two lands, left to right or top to bottom.
_STITCH_ESCAPES = {
    "ViaC13": ((-1.1, 0), (0, -0.975)),
    "ViaC17": ((-1, 0), (-1, 0)),
    "ViaC18": ((1, 0), (1, 0)),
    "ViaC19": ((0, 0.975), (0, -0.975)),
    "ViaC21": ((-1, 0), (-1, 0)),
    "ViaC26": ((1, 0), (0.975, 0)),
    "ViaC27": ((-1, 0), (-1, 0)),
    "ViaC29": ((0, 0.975), (0, 0.975)),
    "ViaC30": ((0.65, 0.975), (0, 0.975)),
}


def _center_layout(layout: _Layout) -> None:
    def point(x: float, y: float, angle: float = 0.0) -> _Point:
        return _Point(x, y, angle)

    layout.place("J0", point(12.0, 75.0, 90.0))
    layout.place("PWR/J1", point(3.5, 108.0, -90.0))
    layout.place("PWR/U1", point(22.0, 103.0))
    layout.place("PWR/Cin", point(14.0, 100.0))
    layout.place("PWR/Cout", point(24.0, 93.0))
    layout.place("PWR/Rcc1", point(10.0, 96.0))
    layout.place("PWR/Rcc2", point(14.0, 112.0))

    sup_fi = sorted(path for path in layout.parts if path.startswith("SUP/FI1/"))
    layout.grid(sup_fi, xs=[34.0, 40.0, 46.0], ys=[78.0, 86.0, 94.0, 102.0])
    layout.place("SUP/U1", point(45.0, 52.5, 270.0))
    layout.place("SUP/U2", point(56.45, 47.24, -45.0))
    layout.place("SUP/X1", point(36.1, 49.5, 180.0))
    layout.place("SUP/R1", point(59.5, 43.87))
    layout.place("SUP/R2", point(61.0, 45.4))
    layout.place("SUP/R5", point(38.85, 52.6, 180.0))
    layout.place("SUP/C2", point(39.35, 50.0, 90.0))
    layout.place("SUP/C3", point(32.9, 50.6, 90.0))
    layout.place("SUP/R6", point(60.3, 56.0, 90.0))
    layout.place("SUP/R7", point(58.4, 56.0, 90.0))
    layout.place("SUP/Rat", point(50.0, 72.0))
    layout.place("SUP/Rbr", point(54.0, 76.0))
    layout.place("SUP/Rar", point(58.0, 72.0))
    layout.place("SUP/Rbt", point(62.0, 76.0))
    layout.place("SUP/Dat", point(12.0, 84.0))
    layout.place("SUP/Dbr", point(16.0, 84.0))
    sup_caps = {
        "C_adc": (49.95, 59.25, -90),
        "C_dvdd23": (38.975, 54.4, 180),
        "C_dvdd50": (51.95, 52.5, 0),
        "C_io1": (48.375, 46.8, 0),
        "C_io10": (43.225, 45.9, 180),
        "C_io22": (38.975, 56.2, 180),
        "C_io33": (44.375, 57.85, 0),
        "C_io42": (47.6, 57.8, 180),
        "C_io49": (53.04, 55.425, -90),
        "C_usb": (51.55, 56.175, -90),
        "C_vreg_in": (51.5, 59.25, -90),
        "C_vreg_out": (49.95, 56.1, -90),
    }
    for cap, coords in sup_caps.items():
        layout.place(f"SUP/{cap}", point(*coords))
    sup_rest = sorted(
        path
        for path in layout.parts
        if path.startswith("SUP/")
        and "/" not in path[len("SUP/") :]
        and path not in layout.placed
    )
    layout.grid(sup_rest, xs=[58.0, 66.0, 74.0, 82.0], ys=[82.0, 98.0, 113.0])

    _tree_layout(layout, "SWIO", 96.0, 106.0, 116.0)
    layout.place("SWIO/RUR", point(90.0, 104.0))
    for index in range(8):
        layout.place(
            f"SWIO/RU{index}",
            point(
                120.0 + 5.0 * (index // 4),
                (70.0, 80.0, 100.0, 110.0)[index % 4],
                90.0,
            ),
        )
    _tree_layout(layout, "DBG", 135.0, 145.0, 155.0)

    for index, stage in enumerate(("AUX0", "AUX1", "AUX2", "OBS0", "OBS1")):
        x = 168.0 + 12.0 * index
        layout.place(f"PLANE/{stage}/U1", point(x, 73.0))
        layout.place(f"PLANE/{stage}/C1", point(x, 80.0))
        prefixes = {
            "AUX0": ("PLANE/R_SUP_", "PLANE/R_SWIO_A0", "PLANE/R_SWIO_A1"),
            "AUX1": (
                "PLANE/R_SWIO_A2",
                "PLANE/R_WD_DEFEAT",
                "PLANE/R_POT_SEL1",
                "PLANE/R_POT_SEL3",
            ),
            "AUX2": ("PLANE/R_POT_SEL5", "PLANE/R_POT_SEL7"),
        }.get(stage, ())
        pulls = sorted(
            path
            for path in layout.parts
            if any(path.startswith(prefix) for prefix in prefixes)
        )
        layout.grid(
            pulls,
            xs=[x],
            ys=[88.0 + 3.5 * row for row in range(9)],
            angle=90.0,
        )
    layout.place("PLANE/R_OE", point(160.0, 114.0, 90.0))


def _tree_layout(layout: _Layout, root: str, x1: float, x2: float, x3: float) -> None:
    layout.place(f"{root}/SW1", _Point(x1, 90.0))
    for index, y in enumerate((78.0, 102.0)):
        layout.place(f"{root}/SW{index + 2}", _Point(x2, y))
    for index, y in enumerate((70.0, 80.0, 100.0, 110.0)):
        layout.place(f"{root}/SW{index + 4}", _Point(x3, y))


def _drawing_group(board: pcbnew.BOARD) -> pcbnew.PCB_GROUP:
    group = next((g for g in board.Groups() if g.GetName() == _GROUP_NAME), None)
    if group is None:
        group = pcbnew.PCB_GROUP(board)
        group.SetName(_GROUP_NAME)
        board.Add(group)
    return group


def _draw_guides(board: pcbnew.BOARD) -> None:
    group = _drawing_group(board)
    old_shapes = sorted(
        (item for item in group.GetItems() if isinstance(item, pcbnew.PCB_SHAPE)),
        key=lambda item: (item.GetStart().y, item.GetStart().x),
    )
    old_texts = sorted(
        (item for item in group.GetItems() if isinstance(item, pcbnew.PCB_TEXT)),
        key=lambda item: item.GetText(),
    )
    boxes = [
        (
            _BOARD_MARGIN + column * _TILE_WIDTH,
            _BOARD_MARGIN if row == 0 else _CENTER_Y + 50.0,
            f"T{tile}",
        )
        for row, tiles in enumerate(((0, 1, 2, 3), (4, 5, 6, 7)))
        for column, tile in enumerate(tiles)
    ]
    while len(old_shapes) < len(boxes):
        shape = pcbnew.PCB_SHAPE(board)
        shape.SetShape(pcbnew.SHAPE_T_RECT)
        shape.SetLayer(pcbnew.Dwgs_User)
        shape.SetWidth(pcbnew.FromMM(0.1))
        board.Add(shape)
        group.AddItem(shape)
        old_shapes.append(shape)
    while len(old_texts) < len(boxes):
        text = pcbnew.PCB_TEXT(board)
        text.SetLayer(pcbnew.Dwgs_User)
        text.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        size = pcbnew.FromMM(_TEXT_MM)
        text.SetTextSize(pcbnew.VECTOR2I(size, size))
        board.Add(text)
        group.AddItem(text)
        old_texts.append(text)
    if len(old_shapes) != len(boxes) or len(old_texts) != len(boxes):
        msg = f"{_GROUP_NAME} group has unexpected drawings; remove it and rerun"
        raise RuntimeError(msg)
    for shape, text, (x, y, name) in zip(old_shapes, old_texts, boxes, strict=True):
        shape.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        shape.SetEnd(
            pcbnew.VECTOR2I(
                pcbnew.FromMM(x + _TILE_WIDTH), pcbnew.FromMM(y + _TILE_HEIGHT)
            )
        )
        text.SetText(name)
        text.SetPosition(
            pcbnew.VECTOR2I(pcbnew.FromMM(x + _TILE_WIDTH / 2), pcbnew.FromMM(y + 1.5))
        )


def _set_outline(board: pcbnew.BOARD) -> None:
    edges = [
        drawing
        for drawing in board.GetDrawings()
        if drawing.GetLayer() == pcbnew.Edge_Cuts
    ]
    if len(edges) != 1 or edges[0].GetShape() != pcbnew.SHAPE_T_RECT:
        msg = "grid sketch expects one rectangular Edge.Cuts outline"
        raise RuntimeError(msg)
    edges[0].SetStart(pcbnew.VECTOR2I(0, 0))
    edges[0].SetEnd(
        pcbnew.VECTOR2I(pcbnew.FromMM(_BOARD_WIDTH), pcbnew.FromMM(_BOARD_HEIGHT))
    )


def _follow_scan_labels(board: pcbnew.BOARD, mapping: dict[str, str]) -> None:
    stage_refs = {
        path.split("/")[1]: ref
        for ref, path in mapping.items()
        if path.startswith("PLANE/") and path.endswith("/U1")
    }
    group = next((g for g in board.Groups() if g.GetName() == "scan-labels"), None)
    if group is None:
        return
    for label in group.GetItems():
        ref = stage_refs.get(label.GetText())
        if ref is None:
            continue
        position = board.FindFootprintByReference(ref).GetPosition()
        label.SetPosition(pcbnew.VECTOR2I(position.x, position.y - pcbnew.FromMM(4.0)))


def place_references(board: pcbnew.BOARD) -> None:
    """Pack visible front references around the component bodies in board units."""
    edge = board.GetBoardEdgesBoundingBox()
    margin = pcbnew.FromMM(0.4)
    gap = pcbnew.FromMM(0.15)
    step = pcbnew.FromMM(0.4)
    footprints = list(board.GetFootprints())
    boxes = []
    for fp in footprints:
        box = fp.GetBoundingBox(False, False)  # noqa: FBT003 — pcbnew API
        boxes.append((box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom()))
    # Wider labels have fewer options. Never use the old text position as
    # an input, so a second placement gives identical geometry.
    fields = [
        (fp, field)
        for fp in footprints
        for field in fp.GetFields()
        if field.IsVisible() and field.GetLayer() == pcbnew.F_SilkS
    ]
    for fp, ref in sorted(
        fields,
        key=lambda pair: (
            pair[1].GetName() != "Reference",
            -len(pair[1].GetText()),
            pair[0].GetReference(),
        ),
    ):
        center = fp.GetPosition()
        x, y = center.x, center.y
        radius = pcbnew.FromMM(50)
        nearby = [
            (a, b, c, d)
            for a, b, c, d in boxes
            if a < x + radius and c > x - radius and b < y + radius and d > y - radius
        ]
        size = pcbnew.FromMM(1.0)
        ref.SetTextSize(pcbnew.VECTOR2I(size, size))
        ref.SetTextThickness(pcbnew.FromMM(0.15))
        rect = ref.GetBoundingBox()
        w = rect.GetWidth() // 2
        h = rect.GetHeight() // 2
        for ring in range(1, 70):
            offsets = [(i, j) for i in range(-ring, ring + 1) for j in (-ring, ring)]
            offsets.extend((i, j) for i in (-ring, ring) for j in range(1 - ring, ring))
            for dx, dy in sorted(offsets, key=lambda pt: pt[0] ** 2 + pt[1] ** 2):
                px, py = x + dx * step, y + dy * step
                left, top, right, bottom = px - w, py - h, px + w, py + h
                if (
                    left < edge.GetLeft() + margin
                    or top < edge.GetTop() + margin
                    or right > edge.GetRight() - margin
                    or bottom > edge.GetBottom() - margin
                ):
                    continue
                if any(
                    left < c + gap
                    and right > a - gap
                    and top < d + gap
                    and bottom > b - gap
                    for a, b, c, d in nearby
                ):
                    continue
                ref.SetPosition(pcbnew.VECTOR2I(px, py))
                boxes.append((left, top, right, bottom))
                break
            else:
                continue
            break
        else:
            msg = f"No free reference position for {fp.GetReference()}"
            raise RuntimeError(msg)


def _validate(board: pcbnew.BOARD, usb: pcbnew.FOOTPRINT) -> None:
    boxes = []
    for footprint in board.GetFootprints():
        box = footprint.GetBoundingBox(False, False)  # noqa: FBT003 — pcbnew API
        if (
            (box.GetLeft() < 0 and footprint.GetReference() != usb.GetReference())
            or box.GetTop() < 0
            or box.GetRight() > pcbnew.FromMM(_BOARD_WIDTH)
            or box.GetBottom() > pcbnew.FromMM(_BOARD_HEIGHT)
        ):
            msg = f"{footprint.GetReference()} lies outside the board outline"
            raise RuntimeError(msg)
        boxes.append((footprint, box))
    overlaps = []
    for index, (ref_a, a) in enumerate(boxes):
        for ref_b, b in boxes[index + 1 :]:
            if (
                a.GetLeft() < b.GetRight()
                and a.GetRight() > b.GetLeft()
                and a.GetTop() < b.GetBottom()
                and a.GetBottom() > b.GetTop()
            ):
                # A rotated body can leave large empty corners in its box.
                # Keep the conservative box check if either courtyard is absent.
                ca = ref_a.GetCourtyard(pcbnew.F_CrtYd)
                cb = ref_b.GetCourtyard(pcbnew.F_CrtYd)
                if ca.OutlineCount() and cb.OutlineCount() and not ca.Collide(cb):
                    continue
                overlaps.append(f"{ref_a.GetReference()}/{ref_b.GetReference()}")
    if overlaps:
        msg = f"{len(overlaps)} footprint overlaps: {', '.join(overlaps[:30])}"
        raise RuntimeError(msg)


def _via_dimensions(net: str) -> tuple[float, float]:
    if net in {
        "3V3",
        "5V",
        "UNREG",
        "PLANE/chain_t0",
        "USB_DP",
        "USB_DM",
        "SUP/usb_dp_r",
        "SUP/usb_dm_r",
    }:
        return 0.6, 0.3
    if net == "GND":
        return 0.6, 0.3
    if net == "SUP/dvdd" or net.endswith("/3V3N"):
        return 0.45, 0.2
    return 0.45, 0.2


def _routing_group(board: pcbnew.BOARD) -> tuple[pcbnew.PCB_GROUP, list[pcbnew.ZONE]]:
    group = next(
        (g for g in board.Groups() if g.GetName() == _ROUTING_GROUP_NAME), None
    )
    if group is not None:
        # Detach without Remove setting thisown=1 on borrowed group wrappers:
        # https://github.com/swig/swig/issues/3600
        board.RemoveNative(group)
    zones = list(board.Zones())
    group = pcbnew.PCB_GROUP(board)
    group.SetName(_ROUTING_GROUP_NAME)
    group.SetUuid(pcbnew.KIID(str(uuid.uuid5(_ROUTE_UUID_NS, "group"))))
    board.Add(group)
    return group, zones


def _point_segment_distance(point: _Point, start: _Point, end: _Point) -> float:
    dx, dy = end.x - start.x, end.y - start.y
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return math.hypot(point.x - start.x, point.y - start.y)
    fraction = ((point.x - start.x) * dx + (point.y - start.y) * dy) / length2
    fraction = max(0.0, min(1.0, fraction))
    return math.hypot(
        point.x - start.x - fraction * dx, point.y - start.y - fraction * dy
    )


def _orientation(a: _Point, b: _Point, c: _Point) -> float:
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def _segments_cross(a: _Point, b: _Point, c: _Point, d: _Point) -> bool:
    o1, o2 = _orientation(a, b, c), _orientation(a, b, d)
    o3, o4 = _orientation(c, d, a), _orientation(c, d, b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return True

    def on_segment(start: _Point, end: _Point, point: _Point) -> bool:
        return min(start.x, end.x) <= point.x <= max(start.x, end.x) and min(
            start.y, end.y
        ) <= point.y <= max(start.y, end.y)

    return (
        (o1 == 0 and on_segment(a, b, c))
        or (o2 == 0 and on_segment(a, b, d))
        or (o3 == 0 and on_segment(c, d, a))
        or (o4 == 0 and on_segment(c, d, b))
    )


def _segment_distance(a: _Point, b: _Point, c: _Point, d: _Point) -> float:
    if _segments_cross(a, b, c, d):
        return 0.0
    return min(
        _point_segment_distance(a, c, d),
        _point_segment_distance(b, c, d),
        _point_segment_distance(c, a, b),
        _point_segment_distance(d, a, b),
    )


def _escape_offsets(
    net: str, point: _Point, offsets: tuple[tuple[float, float], ...]
) -> tuple[tuple[float, float], ...]:
    # Shift U14.10's 3V3 via south to clear SRCLK and ADC select on B.Cu.
    if (
        net == "3V3"
        and point.distance(_Point(74.475, 64.175)) < _COORDINATE_TOLERANCE_MM
    ):
        return ((-1.4, 0.65),)
    return offsets


class _Routing:
    def __init__(self, board: pcbnew.BOARD, mapping: dict[str, str]) -> None:
        self.board = board
        self.parts = {
            path: board.FindFootprintByReference(ref) for ref, path in mapping.items()
        }
        self.group, self.zones = _routing_group(board)
        self.serial = 0
        self.pad_obstacles = [
            (
                pad.GetNetname(),
                pcbnew.ToMM(box.GetLeft()),
                pcbnew.ToMM(box.GetTop()),
                pcbnew.ToMM(box.GetRight()),
                pcbnew.ToMM(box.GetBottom()),
            )
            for footprint in self.board.GetFootprints()
            for pad in footprint.Pads()
            if pad.IsOnLayer(pcbnew.F_Cu) and (box := pad.GetBoundingBox()) is not None
        ]
        self.track_obstacles = [
            (
                track.GetNetname(),
                _Point(
                    pcbnew.ToMM(track.GetStart().x), pcbnew.ToMM(track.GetStart().y)
                ),
                _Point(pcbnew.ToMM(track.GetEnd().x), pcbnew.ToMM(track.GetEnd().y)),
                pcbnew.ToMM(
                    track.GetWidth(pcbnew.F_Cu)
                    if isinstance(track, pcbnew.PCB_VIA)
                    else track.GetWidth()
                ),
                -1 if isinstance(track, pcbnew.PCB_VIA) else track.GetLayer(),
            )
            for track in self.board.GetTracks()
            if isinstance(track, pcbnew.PCB_VIA)
            or track.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)
        ]
        self.active_pads = self.pad_obstacles
        self.active_tracks = self.track_obstacles

    @staticmethod
    def vector(point: _Point) -> pcbnew.VECTOR2I:
        return pcbnew.VECTOR2I(pcbnew.FromMM(point.x), pcbnew.FromMM(point.y))

    def stamp(self, item: pcbnew.BOARD_ITEM, key: str) -> None:
        self.serial += 1
        item.SetUuid(
            pcbnew.KIID(str(uuid.uuid5(_ROUTE_UUID_NS, f"{self.serial}/{key}")))
        )
        self.board.Add(item)
        # Zones persist when the track group is stripped for regeneration.
        if not isinstance(item, pcbnew.ZONE):
            self.group.AddItem(item)

    def segment(
        self,
        net: str,
        start: _Point,
        end: _Point,
        width: float = 0.2,
        layer: int = pcbnew.F_Cu,
    ) -> None:
        if start == end or (net, start, end, width, layer) in self.track_obstacles:
            return
        track = pcbnew.PCB_TRACK(self.board)
        track.SetStart(self.vector(start))
        track.SetEnd(self.vector(end))
        track.SetWidth(pcbnew.FromMM(width))
        track.SetLayer(layer)
        track.SetNetCode(self.board.FindNet(net).GetNetCode())
        key = f"track/{net}/{start}/{end}/{width}"
        self.stamp(track, key)
        obstacle = net, start, end, width, layer
        self.track_obstacles.append(obstacle)
        if self.active_tracks is not self.track_obstacles:
            self.active_tracks.append(obstacle)

    def polyline(
        self,
        net: str,
        points: list[_Point],
        width: float = 0.2,
        layer: int = pcbnew.F_Cu,
    ) -> None:
        for start, end in itertools.pairwise(points):
            self.segment(net, start, end, width, layer)

    def via(self, at: _Point, net: str = "GND") -> None:
        for existing in self.board.GetTracks():
            if (
                isinstance(existing, pcbnew.PCB_VIA)
                and existing.GetNetname() == net
                and math.hypot(
                    at.x - pcbnew.ToMM(existing.GetPosition().x),
                    at.y - pcbnew.ToMM(existing.GetPosition().y),
                )
                < _COORDINATE_TOLERANCE_MM
            ):
                return
        via = pcbnew.PCB_VIA(self.board)
        via.SetPosition(self.vector(at))
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        diameter, drill = _via_dimensions(net)
        via.SetWidth(pcbnew.FromMM(diameter))
        via.SetDrill(pcbnew.FromMM(drill))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.In1_Cu)
        via.SetNetCode(self.board.FindNet(net).GetNetCode())
        self.stamp(via, f"via/{net}/{at}")
        obstacle = net, at, at, diameter, -1
        self.track_obstacles.append(obstacle)
        if self.active_tracks is not self.track_obstacles:
            self.active_tracks.append(obstacle)

    def zone(
        self,
        name: str,
        net: str | None,
        layers: list[int],
        points: list[_Point],
        *,
        keepout: Literal["vias", "pours"] | None = None,
    ) -> None:
        zone = next(
            (item for item in self.zones if item.GetZoneName() == name),
            None,
        )
        fresh = zone is None
        if fresh:
            zone = pcbnew.ZONE(self.board)
        else:
            self.serial += 1
            zone.Outline().RemoveAllContours()
        layer_set = pcbnew.LSET()
        for layer in layers:
            layer_set.addLayer(layer)
        zone.SetLayerSet(layer_set)
        zone.SetZoneName(name)
        if name in {"ground-return", "board-3v3"}:
            zone.SetLocalClearance(pcbnew.FromMM(0.15))
            zone.SetMinThickness(pcbnew.FromMM(0.15))
            zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        zone.SetNetCode(0 if net is None else self.board.FindNet(net).GetNetCode())
        zone.SetIsRuleArea(keepout is not None)
        zone.SetDoNotAllowTracks(False)  # noqa: FBT003 — pcbnew API
        zone.SetDoNotAllowVias(keepout == "vias")
        zone.SetDoNotAllowPads(False)  # noqa: FBT003 — pcbnew API
        zone.SetDoNotAllowZoneFills(keepout == "pours")
        zone.SetDoNotAllowFootprints(False)  # noqa: FBT003 — pcbnew API
        for point in points:
            zone.AppendCorner(self.vector(point), -1)
        if fresh:
            self.stamp(zone, f"zone/{name}")

    def pads(self, path: str, net: str) -> list[_Point]:
        footprint = self.parts[path]
        return [
            _Point(pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y))
            for pad in footprint.Pads()
            if pad.GetNetname() == net
        ]

    def clear(  # noqa: PLR0913 — layer and pad policy are geometry inputs
        self,
        net: str,
        start: _Point,
        end: _Point,
        width: float,
        layer: int = pcbnew.F_Cu,
        *,
        physical_pads: bool = False,
    ) -> bool:
        clearance = 0.15
        edge = 0.3 + width / 2
        if any(
            not (
                edge <= p.x <= _BOARD_WIDTH - edge
                and edge <= p.y <= _BOARD_HEIGHT - edge
            )
            for p in (start, end)
        ):
            return False
        extra = (
            0.0 if physical_pads or width <= _CLEARANCE_PROBE_LIMIT_MM else clearance
        )
        pad_expansion = width / 2 + extra - 0.001
        track_expansion = clearance + width / 2 - 0.001
        pad_obstacles = self.active_pads if layer == pcbnew.F_Cu else ()
        for pad_net, left, top, right, bottom in pad_obstacles:
            if pad_net == net:
                continue
            rectangle = [
                _Point(left - pad_expansion, top - pad_expansion),
                _Point(right + pad_expansion, top - pad_expansion),
                _Point(right + pad_expansion, bottom + pad_expansion),
                _Point(left - pad_expansion, bottom + pad_expansion),
            ]
            if all(
                left - pad_expansion <= point.x <= right + pad_expansion
                and top - pad_expansion <= point.y <= bottom + pad_expansion
                for point in (start, end)
            ):
                return False
            if any(
                _segment_distance(start, end, corner, rectangle[(index + 1) % 4]) == 0
                for index, corner in enumerate(rectangle)
            ):
                return False
        for (
            other_net,
            other_start,
            other_end,
            other_width,
            other_layer,
        ) in self.active_tracks:
            if other_net == net or other_layer not in (layer, -1):
                continue
            required = track_expansion + other_width / 2
            if _segment_distance(start, end, other_start, other_end) < required:
                return False
        return True

    @staticmethod
    def grid_cells(point: _Point) -> list[tuple[int, int]]:
        x, y = point.x / _ROUTE_GRID_MM, point.y / _ROUTE_GRID_MM
        return [
            (cx, cy)
            for cx in sorted({math.floor(x), math.ceil(x)})
            for cy in sorted({math.floor(y), math.ceil(y)})
        ]

    def grid_moves(
        self,
        net: str,
        current: tuple[int, int],
        width: float,
        bounds: tuple[int, int, int, int],
        layer: int,
    ) -> list[tuple[int, int]]:
        grid = _ROUTE_GRID_MM
        xmin, xmax, ymin, ymax = bounds
        moves = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            following = current[0] + dx, current[1] + dy
            if not (xmin <= following[0] <= xmax and ymin <= following[1] <= ymax):
                continue
            a = _Point(current[0] * grid, current[1] * grid)
            b = _Point(following[0] * grid, following[1] * grid)
            if self.clear(net, a, b, width, layer):
                moves.append(following)
        return moves

    def grid_path(
        self, net: str, start: _Point, end: _Point, width: float, layer: int
    ) -> list[_Point]:
        grid = _ROUTE_GRID_MM
        targets = set(self.grid_cells(end))
        margin = 12
        xmin = math.floor((min(start.x, end.x) - margin) / grid)
        xmax = math.ceil((max(start.x, end.x) + margin) / grid)
        ymin = math.floor((min(start.y, end.y) - margin) / grid)
        ymax = math.ceil((max(start.y, end.y) + margin) / grid)
        counter = itertools.count()
        queue: list[tuple[float, int, tuple[int, int]]] = []
        costs: dict[tuple[int, int], float] = {}
        previous: dict[tuple[int, int], tuple[int, int]] = {}
        for source in self.grid_cells(start):
            point = _Point(source[0] * grid, source[1] * grid)
            cost = start.distance(point)
            if self.clear(net, start, point, width, layer):
                costs[source] = cost
                heapq.heappush(queue, (cost, next(counter), source))
        goal = None
        visited = 0
        while queue and visited < _ROUTE_NODE_LIMIT:
            _, _, current = heapq.heappop(queue)
            visited += 1
            if current in targets:
                point = _Point(current[0] * grid, current[1] * grid)
                if self.clear(net, point, end, width, layer):
                    goal = current
                    break
            bounds = xmin, xmax, ymin, ymax
            for following in self.grid_moves(net, current, width, bounds, layer):
                cost = costs[current] + grid
                if cost < costs.get(following, math.inf):
                    costs[following] = cost
                    previous[following] = current
                    heuristic = (
                        min(
                            abs(following[0] - target[0])
                            + abs(following[1] - target[1])
                            for target in targets
                        )
                        * grid
                    )
                    heapq.heappush(queue, (cost + heuristic, next(counter), following))
        if goal is None:
            msg = f"no clear local route for {net} from {start} to {end}"
            raise RuntimeError(msg)
        cells = [goal]
        while cells[-1] in previous:
            cells.append(previous[cells[-1]])
        cells.reverse()
        return [start, *(_Point(x * grid, y * grid) for x, y in cells), end]

    @staticmethod
    def simplified(points: list[_Point]) -> list[_Point]:
        result = [points[0]]
        for index in range(1, len(points) - 1):
            before, current, after = points[index - 1], points[index], points[index + 1]
            if _orientation(before, current, after) != 0:
                result.append(current)
        result.append(points[-1])
        return result

    def activate_obstacles(self, start: _Point, end: _Point) -> None:
        margin = 13.0
        xmin, xmax = sorted((start.x, end.x))
        ymin, ymax = sorted((start.y, end.y))
        xmin, xmax = xmin - margin, xmax + margin
        ymin, ymax = ymin - margin, ymax + margin
        self.active_pads = [
            obstacle
            for obstacle in self.pad_obstacles
            if not (
                obstacle[3] < xmin
                or obstacle[1] > xmax
                or obstacle[4] < ymin
                or obstacle[2] > ymax
            )
        ]
        self.active_tracks = [
            obstacle
            for obstacle in self.track_obstacles
            if not (
                max(obstacle[1].x, obstacle[2].x) < xmin
                or min(obstacle[1].x, obstacle[2].x) > xmax
                or max(obstacle[1].y, obstacle[2].y) < ymin
                or min(obstacle[1].y, obstacle[2].y) > ymax
            )
        ]

    def route(
        self,
        net: str,
        start: _Point,
        end: _Point,
        width: float = 0.2,
        layer: int = pcbnew.F_Cu,
    ) -> None:
        self.activate_obstacles(start, end)
        try:
            if self.clear(net, start, end, width, layer) or self.clear(
                net, start, end, width, layer, physical_pads=True
            ):
                self.segment(net, start, end, width, layer)
                return
            points = self.grid_path(net, start, end, width, layer)
            self.polyline(net, self.simplified(points), width, layer)
        finally:
            self.active_pads = self.pad_obstacles
            self.active_tracks = self.track_obstacles

    def direct(self, net: str, source: str, target: str, width: float = 0.2) -> None:
        sources = self.pads(source, net)
        targets = self.pads(target, net)
        if not sources or not targets:
            msg = f"critical route {net} has no pads at {source} / {target}"
            raise RuntimeError(msg)
        pairs = sorted(
            ((a, b) for a in sources for b in targets),
            key=lambda pair: pair[0].distance(pair[1]),
        )
        failure = None
        for start, end in pairs:
            try:
                self.route(net, start, end, width)
            except RuntimeError as error:
                failure = error
            else:
                return
        if failure is None:
            msg = f"no route candidates for {net} at {source} / {target}"
            raise RuntimeError(msg)
        raise failure

    def back_route(
        self, net: str, start: _Point, end: _Point, width: float, *, orthogonal: bool
    ) -> None:
        if not orthogonal and start.distance(end) > _BACK_ORTHOGONAL_LIMIT_MM:
            self.route(net, start, end, width, pcbnew.B_Cu)
            return
        if self.clear(net, start, end, width, pcbnew.B_Cu):
            if start.x == end.x or start.y == end.y:
                self.segment(net, start, end, width, pcbnew.B_Cu)
                return
            for midpoint in (_Point(end.x, start.y), _Point(start.x, end.y)):
                if self.clear(net, start, midpoint, width, pcbnew.B_Cu) and self.clear(
                    net, midpoint, end, width, pcbnew.B_Cu
                ):
                    self.polyline(net, [start, midpoint, end], width, pcbnew.B_Cu)
                    return
        self.route(net, start, end, width, pcbnew.B_Cu)

    def back_direct(
        self,
        net: str,
        source: str,
        target: str,
        width: float = 0.2,
        *,
        grid: bool = True,
    ) -> None:
        sources = self.pads(source, net)
        targets = self.pads(target, net)
        pairs = sorted(
            ((a, b) for a in sources for b in targets),
            key=lambda pair: pair[0].distance(pair[1]),
        )
        failure = None
        for start, end in pairs:
            try:
                self.back_pair(
                    net,
                    start,
                    end,
                    width,
                    grid=grid,
                    escape_width=0.2 if target == "SUP/U1" and net == "3V3" else width,
                )
            except RuntimeError as error:
                failure = error
            else:
                return
        if failure is None:
            msg = f"no back-side route candidates for {net} at {source} / {target}"
            raise RuntimeError(msg)
        raise failure

    def _via_off_pads(self, point: _Point, net: str) -> bool:
        # Same-net copper is legal in DRC but a drilled land wicks solder.
        diameter, _ = _via_dimensions(net)
        radius = diameter / 2
        return not any(
            pad_net == net
            and left - radius <= point.x <= right + radius
            and top - radius <= point.y <= bottom + radius
            for pad_net, left, top, right, bottom in self.pad_obstacles
        )

    def back_pair(  # noqa: PLR0913 — back trace and pad escape have distinct widths
        self,
        net: str,
        start: _Point,
        end: _Point,
        width: float,
        *,
        grid: bool,
        escape_width: float,
    ) -> None:
        offsets = tuple(
            (dx, dy)
            for radius in (
                (1.3, 1.4, 2.0) if escape_width != width else (1.4, 2.0, 2.5)
            )
            for dx, dy in ((0.0, -radius), (-radius, 0.0), (0.0, radius), (radius, 0.0))
        )

        def via_site(point: _Point, escape_width: float) -> _Point:
            choices = _escape_offsets(net, point, offsets)
            for dx, dy in choices:
                candidate = _Point(point.x + dx, point.y + dy)
                via_width, _ = _via_dimensions(net)
                clear_of_vias = True
                for via in self.board.GetTracks():
                    if not isinstance(via, pcbnew.PCB_VIA):
                        continue
                    distance = math.hypot(
                        candidate.x - pcbnew.ToMM(via.GetPosition().x),
                        candidate.y - pcbnew.ToMM(via.GetPosition().y),
                    )
                    required = (
                        via_width + pcbnew.ToMM(via.GetWidth(pcbnew.F_Cu))
                    ) / 2 + 0.15
                    if distance < required and not (
                        via.GetNetname() == net and distance < _COORDINATE_TOLERANCE_MM
                    ):
                        clear_of_vias = False
                        break
                if (
                    clear_of_vias
                    and self._via_off_pads(candidate, net)
                    and self.clear(
                        net, candidate, candidate, via_width, physical_pads=True
                    )
                    and self.clear(net, candidate, candidate, via_width, pcbnew.B_Cu)
                    and self.clear(
                        net, point, candidate, escape_width, physical_pads=True
                    )
                ):
                    return candidate
            msg = f"no via escape for {net} at {point}"
            raise RuntimeError(msg)

        start_via, end_via = via_site(start, 0.002), via_site(end, escape_width)
        if self.clear(net, start, start_via, 0.002):
            self.segment(net, start, start_via, width)
        else:
            self.route(net, start, start_via, width)
        self.via(start_via, net)
        self.join_vias(
            net, start_via, end_via, width, grid=grid, orthogonal=escape_width != width
        )
        self.via(end_via, net)
        if self.clear(net, end_via, end, 0.002):
            self.segment(net, end_via, end, escape_width)
        else:
            self.route(net, end_via, end, width)

    def join_vias(  # noqa: PLR0913 — layer path and escape policy
        self,
        net: str,
        start_via: _Point,
        end_via: _Point,
        width: float,
        *,
        grid: bool,
        orthogonal: bool,
    ) -> None:
        if net == "SEG1_A":
            # Leave space for the adjacent RP2040 supply escape.
            self.polyline(
                net,
                [start_via, _Point(43.43, 55.4), _Point(43.43, 54.2), end_via],
                width,
                pcbnew.B_Cu,
            )
        elif grid:
            self.back_route(net, start_via, end_via, width, orthogonal=orthogonal)
        else:
            self.segment(net, start_via, end_via, width, pcbnew.B_Cu)

    def plane_fanout(self, *, x035: bool = False) -> None:
        """Escape isolated surface lands to the two internal supply planes."""
        for path, part in sorted(self.parts.items()):
            if x035 and path.startswith("Zd_"):
                continue  # Dedicated scan drops replayed with their receiver traces.
            if not x035 and path in _STITCHING:
                continue  # Dedicated plane connections follow the fixed routes.
            for pad in part.Pads():
                net = pad.GetNetname()
                if (
                    net not in {"GND", "3V3"}
                    or pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
                ):
                    continue
                point = _Point(*pcbnew.ToMM(pad.GetPosition()))
                self.activate_obstacles(point, point)
                if any(
                    other == net and point in (a, b)
                    for other, a, b, _, _ in self.active_tracks
                ):
                    continue
                width = 0.2 if net == "GND" or path == "SUP/U1" else 0.5
                widths = (width,)
                if x035:
                    widths = (0.5, 0.25, 0.2) if net == "3V3" else (0.25, 0.2)
                if not any(self.escape_supply(point, net, w) for w in widths):
                    msg = f"no plane escape for {path}.{pad.GetNumber()} ({net})"
                    raise RuntimeError(msg)
        self.active_tracks = self.track_obstacles
        self.active_pads = self.pad_obstacles

    def escape_supply(self, point: _Point, net: str, width: float) -> bool:
        reuse_distance = 1.8
        via_pitch = 0.8
        vias = [(name, a) for name, a, _, _, layer in self.active_tracks if layer == -1]
        for name, via in sorted(vias, key=lambda item: point.distance(item[1])):
            if (
                name == net
                and point.distance(via) <= reuse_distance
                and self.clear(net, point, via, width)
            ):
                self.segment(net, point, via, width)
                return True
        for radius in (
            0.75,
            0.9,
            1.0,
            1.15,
            1.3,
            1.5,
            1.8,
            2.0,
            2.5,
            3.0,
            3.5,
            4.0,
            4.75,
            5.0,
            5.5,
            6.0,
            7.0,
        ):
            for dx, dy in (
                (1, 0),
                (-1, 0),
                (0, 1),
                (0, -1),
                (1, 1),
                (-1, 1),
                (1, -1),
                (-1, -1),
            ):
                candidate = _Point(point.x + radius * dx, point.y + radius * dy)
                if (
                    self._via_off_pads(candidate, net)
                    and all(candidate.distance(via) >= via_pitch for _, via in vias)
                    and self.clear(net, candidate, candidate, 0.6)
                    and self.clear(net, candidate, candidate, 0.6, pcbnew.B_Cu)
                    and self.clear(net, point, candidate, width)
                    and not any(
                        z.GetIsRuleArea()
                        and z.GetBoundingBox()
                        .GetInflated(pcbnew.FromMM(0.31))
                        .Contains(self.vector(candidate))
                        for z in self.zones
                    )
                ):
                    self.segment(net, point, candidate, width)
                    self.via(candidate, net)
                    return True
        return False

    def ground_via(self, capacitor: str) -> None:
        ground = self.pads(capacitor, "GND")[0]
        occupied = [
            _Point(pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y))
            for footprint in self.board.GetFootprints()
            for pad in footprint.Pads()
            if pad.GetNetname() != "GND"
        ]
        occupied.extend(
            _Point(pcbnew.ToMM(via.GetPosition().x), pcbnew.ToMM(via.GetPosition().y))
            for via in self.board.GetTracks()
            if isinstance(via, pcbnew.PCB_VIA)
        )
        candidates = [
            _Point(ground.x + dx, ground.y + dy)
            for radius in (1.5, 2.0, 2.5, 3.0)
            for dx, dy in ((0, radius), (0, -radius), (radius, 0), (-radius, 0))
        ]
        for candidate in candidates:
            if not (
                1.0 < candidate.x < _BOARD_WIDTH - 1.0
                and 1.0 < candidate.y < _BOARD_HEIGHT - 1.0
            ):
                continue
            if (
                all(
                    math.hypot(candidate.x - other.x, candidate.y - other.y) >= 1.0
                    for other in occupied
                )
                and self._via_off_pads(candidate, "GND")
                and self.clear("GND", candidate, candidate, 0.6, physical_pads=True)
                and self.clear("GND", candidate, candidate, 0.6, pcbnew.B_Cu)
                and self.clear("GND", ground, candidate, 0.3, physical_pads=True)
            ):
                self.segment("GND", ground, candidate, 0.3)
                self.via(candidate)
                return
        msg = f"no ground-via site within 3 mm of {capacitor}"
        raise RuntimeError(msg)

    def decoupling(self, capacitor: str, target: str, supply: str) -> None:
        width = 0.5 if supply in {"3V3", "5V"} else 0.3
        self.back_direct(
            supply, capacitor, target, width, grid=capacitor != "SUP/C_vreg_out"
        )
        self.ground_via(capacitor)

    def tree(self, net: str, points: list[_Point], width: float = 0.2) -> None:
        remaining = sorted(set(points), key=lambda point: (point.x, point.y))
        if len(remaining) < _MIN_ROUTE_POINTS:
            return
        connected = [remaining.pop(0)]
        while remaining:
            start, end = min(
                ((a, b) for a in connected for b in remaining),
                key=lambda pair: math.hypot(
                    pair[0].x - pair[1].x, pair[0].y - pair[1].y
                ),
            )
            self.route(net, start, end, width)
            connected.append(end)
            remaining.remove(end)


def _rect(x1: float, y1: float, x2: float, y2: float) -> list[_Point]:
    return [_Point(x1, y1), _Point(x2, y1), _Point(x2, y2), _Point(x1, y2)]


def _add_zones(routing: _Routing) -> None:
    all_layers = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
    board_outline = _rect(0.5, 0.5, _BOARD_WIDTH - 0.5, _BOARD_HEIGHT - 0.5)
    routing.zone("ground-return", "GND", [pcbnew.In1_Cu], board_outline)
    routing.zone("board-3v3", "3V3", [pcbnew.In2_Cu], board_outline)
    routing.zone(
        "regulator-thermal-tab",
        "3V3",
        [pcbnew.F_Cu],
        _rect(10.0, 90.0, 36.0, 114.0),
    )
    for name, rectangle in _boundary_areas():
        routing.zone(name, None, all_layers, rectangle, keepout="vias")
    routing.zone(
        "usb-connector-keepout",
        None,
        all_layers,
        _rect(0.5, 100.0, 10.0, 116.0),
        keepout="vias",
    )


def _boundary_areas() -> tuple[tuple[str, list[_Point]], ...]:
    return (
        ("boundary-supervisor-keepout", _rect(4.0, 67.0, 22.0, 85.0)),
        ("boundary-tile-keepout", _rect(6.0, 15.0, 24.0, 32.0)),
    )


def _add_supervisor_power(routing: _Routing) -> None:
    """Keep each RP2040 bypass tied to its own supply pin."""
    point = _Point

    def pad(pin: str) -> _Point:
        pinpad = routing.parts["SUP/U1"].FindPadByNumber(pin)
        return point(*pcbnew.ToMM(pinpad.GetPosition()))

    def capacitor(name: str, net: str, gnd: _Point) -> _Point:
        path = f"SUP/C_{name}"
        routing.segment("GND", routing.pads(path, "GND")[0], gnd)
        routing.via(gnd)
        return routing.pads(path, net)[0]

    def bypass(
        name: str, pin: str, via: _Point, gnd: _Point, back: _Point | None = None
    ) -> None:
        land = capacitor(name, "3V3", gnd)
        routing.segment("3V3", pad(pin), via)
        routing.via(via, "3V3")
        if back is not None:
            routing.segment("3V3", via, back, 0.5, pcbnew.B_Cu)
            routing.via(back, "3V3")
        routing.segment("3V3", back or via, land, 0.5)

    # Take the outer escapes directly to their capacitors. Cross the
    # oscillator and USB routing on the back for the remaining pins.
    bypass("io1", "1", point(47.6, 47.79), point(49.15, 47.8))
    bypass("io10", "10", point(44.11, 47.2), point(42.45, 44.9))
    bypass("io33", "33", point(44, 56.95), point(45.15, 56.95))
    bypass("io42", "42", point(47.6, 56.95), point(46.825, 56.85))
    bypass("io22", "22", point(42.6, 52.7), point(37.1, 56.2), point(40.8, 56.2))
    bypass("io49", "49", point(49.475, 52.92), point(54, 56.725), point(51.55, 54.55))
    bypass("usb", "48", point(49.475, 52.92), point(52.45, 57.45), point(51.55, 54.55))
    bypass("adc", "43", point(47.05, 55.05), point(49.95, 61.0), point(50.725, 57.65))
    bypass(
        "vreg_in", "44", point(47.05, 55.05), point(51.5, 61.0), point(50.725, 57.65)
    )

    # Keep the regulator output and both core bypasses on the front.
    # The back trace distributes DVDD under the package.
    net = "SUP/dvdd"
    west = point(40.62, 53.1)
    east = point(47.15, 52.3)
    regulator = point(47.15, 54.3)
    for via in (west, east, regulator):
        routing.via(via, net)
    dvdd23 = capacitor("dvdd23", net, point(37.1, 54.4))
    dvdd50 = capacitor("dvdd50", net, point(53.7, 52.5))
    vreg_out = capacitor("vreg_out", net, point(50.75, 56.725))
    routing.polyline(net, [pad("23"), west, dvdd23], 0.3)
    routing.polyline(net, [east, pad("50"), point(50.975, 52.3), dvdd50], 0.3)
    routing.polyline(
        net,
        [regulator, pad("45"), point(49.1, 54.3), point(49.95, 55.15), vreg_out],
        0.3,
    )
    routing.polyline(
        net,
        [west, point(41.8, 49.7), point(43.35, 49.7), point(44.85, 51.2), east],
        0.3,
        pcbnew.B_Cu,
    )
    routing.polyline(
        net, [east, point(46.15, 52.3), point(46.15, 54.3), regulator], 0.3, pcbnew.B_Cu
    )


def _add_decoupling(routing: _Routing) -> None:
    for tile in range(8):
        for cap in ("C1", "C2"):
            routing.decoupling(f"T{tile}/{cap}", f"T{tile}/U1", f"T{tile}/3V3N")
        for cap, target in (("CIM", "UIM"), ("CAD1", "UAD"), ("CAD2", "UAD")):
            path = f"T{tile}/FI1/{cap}"
            if path in routing.parts:
                routing.decoupling(path, f"T{tile}/FI1/{target}", "3V3")
    for stage in (
        *(f"T{tile}" for tile in range(8)),
        "AUX0",
        "AUX1",
        "AUX2",
        "OBS0",
        "OBS1",
    ):
        routing.decoupling(f"PLANE/{stage}/C1", f"PLANE/{stage}/U1", "3V3")
    _add_supervisor_power(routing)
    routing.decoupling("PWR/Cin", "PWR/U1", "5V")
    routing.decoupling("PWR/Cout", "PWR/U1", "3V3")


def _add_phy_routes(routing: _Routing) -> None:
    local_names = (
        "opa_p",
        "opa_p_b",
        "opo",
        "opa_n",
        "txa_drv",
        "txb_drv",
        "PHY1/txa_sw",
        "PHY1/sel_sw",
        "sel",
    )
    for tile in range(8):
        root = f"T{tile}"
        allowed = (f"{root}/PHY1/", f"{root}/U1", f"{root}/SL1/Rw")
        nets = {
            pad.GetNetname()
            for path, footprint in routing.parts.items()
            if path.startswith(allowed)
            for pad in footprint.Pads()
        }
        for local in local_names:
            net = f"{root}/{local}"
            if net not in nets:
                continue
            points = [
                point
                for path in allowed
                if path in routing.parts
                for point in routing.pads(path, net)
            ]
            routing.tree(net, points)
    for net, tvs, resistor in (
        ("CABLE_A", "T0/PHY1/Dar", "T0/PHY1/Rar"),
        ("CABLE_B", "T0/PHY1/Dbt", "T0/PHY1/Rbt"),
    ):
        routing.tree(
            net,
            routing.pads("T0/J1", net)
            + routing.pads(tvs, net)
            + routing.pads(resistor, net),
        )
    for net, tvs in (("SEG0_A", "SUP/Dat"), ("SEG0_B", "SUP/Dbr")):
        routing.tree(net, routing.pads("J0", net) + routing.pads(tvs, net))


def _add_tap_routes(routing: _Routing) -> None:
    for net, source in (
        ("T0/opo", "T0/U1"),
        ("T0/opa_p", "T0/U1"),
        ("SEG1_A", "T0/FI1/SWAB"),
    ):
        routing.back_direct(net, source, "SUP/U1")

    # Keep the heartbeat escape clear of the adjacent 3V3N route.
    led = "T0/led_work"
    (pin,) = routing.pads("T0/U1", led)
    escape = _Point(33.2375, 43.625)
    routing.segment(led, pin, escape)
    routing.via(escape, led)

    # Approach GPIO11 from the west, clear of the SWIO/debug corridor.
    rx_b = "T0/opa_p_b"
    (end,) = routing.pads("SUP/U1", rx_b)
    routing.via(_RX_B_ENTRY, rx_b)
    routing.via(_RX_B_EXIT, rx_b)
    routing.segment(rx_b, _RX_B_EXIT, end)


_RX_B_ENTRY = _Point(35.75, 43.25)
_RX_B_EXIT = _Point(41.875, 49.0625)


def _finish_rx_b_tap(routing: _Routing) -> None:
    # Append the extra PD7 escape tracks after the existing routes so
    # unrelated fixed copper keeps its UUIDs.
    rx_b = "T0/opa_p_b"
    (start,) = routing.pads("T0/U1", rx_b)
    routing.polyline(
        rx_b,
        [
            start,
            _Point(35.3, 41.025),
            _Point(35.65, 41.375),
            _Point(35.65, 43.15),
            _RX_B_ENTRY,
        ],
    )
    routing.polyline(
        rx_b, [_RX_B_ENTRY, _Point(36.0625, 43.25), _RX_B_EXIT], layer=pcbnew.B_Cu
    )


def _add_usb_routes(routing: _Routing) -> None:
    dp = routing.pads("PWR/J1", "USB_DP")
    dm = routing.pads("PWR/J1", "USB_DM")
    dp_start, dp_end = sorted(dp, key=lambda pad: pad.y)
    dm_start, dm_end = sorted(dm, key=lambda pad: pad.y)
    # Bridge the duplicate contacts on opposite sides of the pad row.
    routing.polyline(
        "USB_DP",
        [
            dp_end,
            _Point(8.3, dp_end.y),
            _Point(8.3, dp_start.y),
            dp_start,
        ],
    )
    routing.polyline(
        "USB_DM",
        [
            dm_end,
            _Point(6.2, dm_end.y),
            _Point(6.2, dm_start.y),
            dm_start,
        ],
    )
    routing.polyline(
        "USB_DM",
        [
            dm_start,
            _Point(9.25, dm_start.y),
            _Point(9.5, 107.0),
            _Point(26.0, 107.0),
            _Point(28.0, 105.0),
            _Point(28.0, 64.05),
            _Point(30.0, 62.05),
            _Point(56.4, 62.05),
            _Point(58.4, 60.05),
            _Point(58.4, 56.825),
        ],
    )
    routing.polyline(
        "USB_DP",
        [
            _Point(8.3, dp_start.y),
            _Point(9.25, dp_start.y),
            _Point(9.65, 107.35),
            _Point(26.145, 107.35),
            _Point(28.35, 105.145),
            _Point(28.35, 64.195),
            _Point(30.145, 62.4),
            _Point(56.545, 62.4),
            _Point(58.75, 60.195),
            _Point(58.75, 59.375),
            _Point(60.3, 57.825),
            _Point(60.3, 56.825),
        ],
    )
    routing.polyline(
        "SUP/usb_dp_r",
        [
            _Point(60.3, 55.175),
            _Point(60.3, 54.8),
            _Point(59.0, 53.5),
            _Point(48.4375, 53.5),
        ],
    )
    routing.polyline(
        "SUP/usb_dm_r",
        [
            _Point(58.4, 55.175),
            _Point(58.4, 54.7),
            _Point(57.6, 53.9),
            _Point(48.4375, 53.9),
        ],
    )


def _add_supervisor_signals(routing: _Routing) -> None:
    """Escape the flash in pin order and keep the oscillator loop on F.Cu."""

    def trace(name: str, *points: tuple[float, float]) -> None:
        routing.polyline(f"SUP/{name}", [_Point(x, y) for x, y in points])

    trace(
        "xin",
        (41.5625, 51.9),
        (40.475, 51.9),
        (39.35, 50.775),
        (38.9, 50.775),
        (38.9, 50.15),
        (37.4, 48.65),
        (37.2, 48.65),
    )
    trace("xout", (41.5625, 52.3), (39.975, 52.3), (39.675, 52.6))
    trace(
        "xosc",
        (38.025, 52.6),
        (37.25, 52.6),
        (35, 50.35),
        (34.8, 50.35),
        (33.775, 51.375),
        (32.9, 51.375),
    )
    # Keep QSPI on F.Cu. The clock and SD3 wrap around flash pad 5.
    trace(
        "qspi_ss",
        (48.4375, 49.9),
        (49.04, 49.9),
        (50.31, 48.63),
        (50.31, 43.316216),
        (51.01, 42.616216),
        (54.520293, 42.616216),
        (55.260293, 43.356216),
        (55.774077, 43.87),
        (58.675, 43.87),
        (60.175, 45.37),
        (60.175, 45.4),
    )
    trace(
        "qspi_sd1",
        (48.4375, 50.3),
        (49.2, 50.3),
        (50.79, 48.71),
        (50.79, 44.214242),
        (51.49, 43.514242),
        (53.622267, 43.514242),
        (54.362267, 44.254242),
    )
    trace(
        "qspi_sd2",
        (48.4375, 50.7),
        (49.36, 50.7),
        (51.27, 48.79),
        (51.27, 44.822267),
        (51.97, 44.122267),
        (52.434242, 44.122267),
        (53.464242, 45.152267),
    )
    trace(
        "qspi_sd0",
        (48.4375, 51.1),
        (49.52, 51.1),
        (50.32, 50.3),
        (56.815923, 50.3),
        (57.639707, 51.123784),
    )
    trace(
        "qspi_sclk",
        (48.4375, 51.5),
        (49.68, 51.5),
        (50.48, 50.7),
        (55.55, 50.7),
        (57.14, 52.29),
        (58.717733, 52.29),
        (59.457733, 51.55),
        (59.457733, 51.145758),
        (58.537733, 50.225758),
    )
    trace(
        "qspi_sd3",
        (48.4375, 51.9),
        (49.84, 51.9),
        (50.64, 51.1),
        (55.1, 51.1),
        (56.75, 52.75),
        (58.995758, 52.75),
        (60.355758, 51.39),
        (60.355758, 50.247733),
        (59.435758, 49.327733),
    )

    for net, pin, via in (
        ("GND", _Point(52.566216, 46.050293), _Point(53.666216, 47.150293)),
        ("3V3", _Point(60.333784, 48.429707), _Point(59.233784, 47.329707)),
        ("3V3", _Point(61.825, 45.4), _Point(61.825, 46.42)),
    ):
        routing.segment(net, pin, via, 0.5)
        routing.via(via, net)


def _add_ring_escapes(routing: _Routing) -> None:
    """Fan the four ring lanes past the IO10 bypass via on F.Cu."""
    for name, x, y, lane, bend, end_x in (
        ("txb", 44.4, 48.25, 44.8, 44.9, 44.0),
        ("rxa", 44.8, 48.36, 45.2, 44.7, 45.0),
        ("rxb", 45.2, 48.47, 45.6, 44.7, 46.0),
        ("txa", 45.6, 48.58, 46.0, 44.9, 47.0),
    ):
        routing.polyline(
            f"SUP/ring_{name}",
            [
                _Point(x, 49.0625),
                _Point(x, y),
                _Point(lane, y - 0.4),
                _Point(lane, bend),
                _Point(end_x, bend - abs(end_x - lane)),
            ],
            width=0.2,
        )


def _add_pwm_escapes(routing: _Routing) -> None:
    """Bring RP2040 pins 15..18 north between C16 and the LED tap."""
    for net, coords in (
        (
            "swio",
            [
                (41.5625, 49.9),
                (41.36, 49.9),
                (41.36, 47.35),
                (41.86, 46.85),
                (42.9, 46.85),
            ],
        ),
        (
            "dbg_rx",
            [
                (41.5625, 50.3),
                (40.855, 50.3),
                (40.855, 46.4),
                (41.55, 45.705),
                (41.55, 45.3),
            ],
        ),
        (
            "T1/POT_PWM",
            [
                (41.5625, 50.7),
                (40.74, 50.7),
                (40.49, 50.45),
                (40.49, 46.73),
                (39.76, 46.0),
            ],
        ),
        (
            "T3/POT_PWM",
            [
                (41.5625, 51.1),
                (40.63, 51.1),
                (40.125, 50.595),
                (40.125, 47.32),
                (38.605, 45.8),
            ],
        ),
    ):
        routing.polyline(net, [_Point(x, y) for x, y in coords])


def _add_scan_escapes(routing: _Routing) -> None:
    """Take commit past the IO33 bypass on F.Cu above the ground plane."""
    (start,) = routing.pads("SUP/U1", "commit")
    routing.polyline(
        "commit",
        [start, _Point(43.6, 56.45), _Point(42.8, 57.25), _Point(42.8, 59.25)],
    )


def _add_scan_links(routing: _Routing) -> None:
    """Route same-row serial links on F.Cu except where T0 crosses USB."""
    for tile in (1, 2, 4, 5, 6):
        net = f"PLANE/chain_t{tile}"
        (source,) = routing.pads(f"PLANE/T{tile}/U1", net)
        (target,) = routing.pads(f"PLANE/T{tile + 1}/U1", net)
        sign = 1 if source.x < target.x else -1
        points = [source]
        lane = source.y
        if sign > 0:
            # Pass below the upper row of pull-downs.
            lane = 66.0
            x = source.x + 1.5
            points.extend([_Point(x, source.y), _Point(x + lane - source.y, lane)])
        # Enter between pins 4 and 5, leaving the control pins free on the
        # opposite side. The lower row rotates the packages by 180 degrees.
        entry = target.y + sign * 1.905
        turn = target.x - sign * 9
        points.extend(
            [
                _Point(turn - (lane - entry), lane),
                _Point(turn, entry),
                _Point(target.x - sign * 3.425, entry),
                _Point(target.x - sign * 1.52, target.y),
                target,
            ]
        )
        routing.polyline(net, points)
    # T0 crosses the USB trunk. Put both reference changes by the stage bypasses.
    net = "PLANE/chain_t0"
    (source,) = routing.pads("PLANE/T0/U1", net)
    (target,) = routing.pads("PLANE/T1/U1", net)
    first = _Point(23.225, source.y)
    last = _Point(76.15, target.y)
    routing.segment(net, source, first)
    routing.via(first, net)
    routing.polyline(
        net,
        [first, _Point(65, source.y), _Point(71.35, target.y), last],
        layer=pcbnew.B_Cu,
    )
    routing.via(last, net)
    routing.segment(net, last, target)


def _add_aux_links(routing: _Routing) -> None:
    """Pass the serial links between the receiving shift register's pads."""
    for index, x in enumerate((170.475, 182.475)):
        routing.polyline(
            f"PLANE/chain_aux{index}",
            [
                _Point(x, 77.445),
                _Point(x + 1.35, 77.445),
                _Point(x + 5.795, 73.0),
                _Point(x + 8.525, 73.0),
                _Point(x + 10.43, 71.095),
                _Point(x + 12.0, 71.095),
            ],
        )
    routing.polyline(
        "PLANE/chain_obs0",
        [
            _Point(206.475, 77.445),
            _Point(208.0, 77.445),
            _Point(208.635, 76.81),
            _Point(215.0, 76.81),
            _Point(215.635, 76.175),
            _Point(218.475, 76.175),
        ],
    )


def add_x035_power(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    """Feed the tab, bridge both USB supply pairs and escape the X035 lands."""
    routes = _Routing(board, {ref: path for path, ref in refs.items()})
    routes.zone("regulator-thermal-tab", "3V3", [pcbnew.F_Cu], _rect(10, 90, 36, 114))
    for name, rectangle in (
        *_boundary_areas(),
        ("usb-connector-keepout", _rect(0.5, 100, 10, 116)),
    ):
        routes.zone(
            name,
            None,
            [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu],
            rectangle,
            keepout="vias",
        )
    routes.zones = list(board.Zones())
    _add_cc_routes(routes)
    routes.polyline(
        "3V3", [_Point(11.46, 26.8), _Point(11.46, 23), _Point(5.5, 23)], 0.5
    )
    routes.via(_Point(5.5, 23), "3V3")
    protected = "Uin" in refs
    if protected != bool(board.FindNet("FUSED_5V")):
        raise ValueError("inlet and protected rail must be fitted together")
    if protected:
        # Split the old J2-to-LDO trunk at the inlet. Escape the two
        # internal RPW strips separately before widening to 0.5 mm.
        routes.polyline(
            "5V",
            [_Point(11, 105.6), _Point(11.625, 104.975), _Point(11.625, 99.7)],
            0.5,
        )
        routes.polyline(
            "5V",
            [
                _Point(11.625, 99.7),
                _Point(11.925, 99.7),
                _Point(13.75, 97.875),
                _Point(13.75, 97.4),
            ],
            0.3,
        )
        routes.polyline(
            "FUSED_5V",
            [
                _Point(14.25, 97.4),
                _Point(14.25, 98.1),
                _Point(13.225, 99.125),
                _Point(13.225, 100),
            ],
            0.3,
        )
    else:
        routes.segment("5V", _Point(13.225, 100), _Point(13.225, 105.6), 0.5)
    routes.polyline(
        "FUSED_5V" if protected else "5V",
        [
            _Point(13.225, 100) if protected else _Point(11, 105.6),
            _Point(13.225, 105.6),
            _Point(15.7, 105.6),
            _Point(16, 105.3),
            _Point(18.85, 105.3),
        ],
        0.5,
    )
    for y in (105.6, 110.4):
        routes.segment("5V", _Point(7.285, y), _Point(11, y), 0.5)
        routes.via(_Point(11, y), "5V")
    routes.segment("5V", _Point(11, 105.6), _Point(11, 110.4), 0.5, pcbnew.B_Cu)
    for x in (23, 27.3):
        for y in (101.5, 103, 104.5):
            routes.via(_Point(x, y), "3V3")
    routes.plane_fanout(x035=True)


def _add_power_entry(routing: _Routing) -> None:
    routing.direct("5V", "PWR/J1", "PWR/Cin", 0.5)
    _add_cc_routes(routing)


def _add_cc_routes(routing: _Routing) -> None:
    routing.polyline(
        "PWR/cc1",
        [
            *routing.pads("PWR/J1", "PWR/cc1"),
            _Point(6.2, 106.75),
            _Point(5.25, 105.8),
            _Point(5.25, 103.0),
            _Point(9.175, 99.075),
            *routing.pads("PWR/Rcc1", "PWR/cc1"),
        ],
    )
    routing.direct("PWR/cc2", "PWR/J1", "PWR/Rcc2")


def _add_stitching(routing: _Routing) -> None:
    """Give each 0603 land a dedicated plane via clear of the land."""
    for path, center in _STITCHING.items():
        for pad in routing.parts[path].Pads():
            start = _Point(*pcbnew.ToMM(pad.GetPosition()))
            end = _Point(
                center.x + (start.x - center.x) * 1.85 / 0.775,
                center.y + (start.y - center.y) * 1.85 / 0.775,
            )
            if path == "ViaC9":
                end = _Point(start.x - 1.125, start.y)
            elif path == "ViaC10":
                end = _Point(start.x, start.y - 1)
            elif path == "ViaC11":
                end = _Point(start.x + (1 if start.y < center.y else -1), start.y)
            elif path == "ViaC12":
                end = (
                    _Point(start.x - 0.69, start.y + 0.69)
                    if start.y < center.y
                    else _Point(start.x + 0.975, start.y)
                )
            elif path in _STITCH_ESCAPES:
                side = int(start.x + start.y > center.x + center.y)
                dx, dy = _STITCH_ESCAPES[path][side]
                end = _Point(start.x + dx, start.y + dy)
            routing.segment(pad.GetNetname(), start, end, 0.5)
            routing.via(end, pad.GetNetname())


def _add_critical_routes(board: pcbnew.BOARD, mapping: dict[str, str]) -> None:
    routing = _Routing(board, mapping)
    _add_zones(routing)
    _add_usb_routes(routing)
    _add_supervisor_signals(routing)
    routing.segment("T0/buzzer", _Point(40.3625, 42.975), _Point(42.9, 42.975))
    _add_power_entry(routing)
    _add_tap_routes(routing)
    _add_decoupling(routing)
    # Escape the TVS before routing its signal past the ground land.
    routing.segment("GND", _Point(17.05, 31), _Point(17.05, 32.6))
    routing.via(_Point(17.05, 32.6))
    routing.polyline(
        "3V3", [_Point(11.46, 26.8), _Point(11.46, 23.0), _Point(5.5, 23.0)], 0.5
    )
    routing.via(_Point(5.5, 23.0), "3V3")
    routing.segment("GND", _Point(45, 52.5), _Point(42.4625, 51.5))
    _add_phy_routes(routing)
    _add_scan_escapes(routing)
    _add_pwm_escapes(routing)
    _add_ring_escapes(routing)
    routing.plane_fanout()
    _add_aux_links(routing)
    _add_scan_links(routing)
    _add_stitching(routing)
    # Append these areas to preserve existing routing UUIDs.
    for name, rectangle in _boundary_areas():
        routing.zone(
            f"{name}-outer",
            None,
            [pcbnew.F_Cu, pcbnew.B_Cu],
            rectangle,
            keepout="pours",
        )
    _finish_rx_b_tap(routing)


def _strip_critical_routes(board_path: Path, stripped: Path) -> bool:
    board = pcbnew.LoadBoard(str(board_path))
    group = next(
        (g for g in board.Groups() if g.GetName() == _ROUTING_GROUP_NAME), None
    )
    if group is None:
        return False
    items = list(group.GetItems())
    # RemoveNative detaches without Remove's thisown=1 capsule drain:
    # https://github.com/swig/swig/issues/3600
    board.RemoveNative(group)
    for item in items:
        if isinstance(item, pcbnew.PCB_TRACK):
            board.RemoveNative(item)
    pcbnew.SaveBoard(str(stripped), board)
    return True


def main() -> None:
    """Place a board from its placement map and save the sketch."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", nargs="?", type=Path, help="input .kicad_pcb")
    parser.add_argument("--output", type=Path, help="output path (default: in place)")
    parser.add_argument("--map", dest="map_path", type=Path, help="placement-map.json")
    parser.add_argument("--no-strip", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--strip-output", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    board_path = args.board or Path(__file__).with_name("oparroy-ci.kicad_pcb")
    map_path = args.map_path or board_path.with_name("placement-map.json")
    output_path = args.output or board_path
    if args.strip_output is not None:
        if not _strip_critical_routes(board_path, args.strip_output):
            msg = f"no {_ROUTING_GROUP_NAME} group in {board_path}"
            raise RuntimeError(msg)
        return

    if not args.no_strip and _ROUTING_GROUP_NAME in board_path.read_text(
        encoding="utf-8"
    ):
        with TemporaryDirectory() as staging:
            stripped = Path(staging) / board_path.name
            subprocess.run(  # noqa: S603 — isolate pcbnew strip teardown
                [
                    sys.executable,
                    str(Path(__file__)),
                    str(board_path),
                    "--strip-output",
                    str(stripped),
                ],
                check=True,
            )
            subprocess.run(  # noqa: S603 — fresh pcbnew bindings are required
                [
                    sys.executable,
                    str(Path(__file__)),
                    str(stripped),
                    "--output",
                    str(output_path),
                    "--map",
                    str(map_path),
                    "--no-strip",
                ],
                check=True,
            )
            return
    board = pcbnew.LoadBoard(str(board_path))
    mapping = json.loads(map_path.read_text(encoding="utf-8"))
    board_refs = {footprint.GetReference() for footprint in board.GetFootprints()}
    if board_refs != set(mapping):
        msg = (
            "placement map and board differ: "
            f"map-only={sorted(set(mapping) - board_refs)}, "
            f"board-only={sorted(board_refs - set(mapping))}"
        )
        raise RuntimeError(msg)

    layout = _Layout(board, mapping)
    for column, tile in enumerate(range(4)):
        _tile_layout(layout, tile, column, bottom=False)
    for column, tile in enumerate((7, 6, 5, 4)):
        _tile_layout(layout, tile, column, bottom=True)
    _center_layout(layout)
    for path, point in _STITCHING.items():
        layout.place(path, point)
    layout.finish()
    _set_outline(board)
    _draw_guides(board)
    _follow_scan_labels(board, mapping)
    place_references(board)
    _add_critical_routes(board, mapping)
    _validate(board, layout.parts["PWR/J1"])
    # Publish only the PCB. SaveBoard otherwise writes project defaults
    # alongside the board when the stripped input lacks a project.
    with TemporaryDirectory(dir=output_path.parent) as staging:
        staged = Path(staging) / output_path.name
        if not pcbnew.SaveBoard(str(staged), board, aSkipSettings=True):
            msg = f"cannot save board {staged}"
            raise RuntimeError(msg)
        staged.replace(output_path)
    sys.stdout.write(
        f"placed {len(layout.placed)} footprints on a "
        f"{_BOARD_WIDTH:g} x {_BOARD_HEIGHT:g} mm grid: {output_path}\n"
    )


if __name__ == "__main__":
    main()
