"""Measure centerline paths on a routed CI board.

Run `python -m boards.ci.scan_paths PATH/TO/oparroy-ci.kicad_pcb` in the
dev shell. The JSON records planar lengths and through-via counts separately.
Positive adjacent clock delta means the receiving stage has the longer route.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path
from typing import TypedDict

import pcbnew

from boards.ci.route_nets import SCAN_NETS, X035_SCAN_NETS
from design import x035_discrete, x035_full
from design.ci_board import capture
from oparroy.dsl import KiCadLibraries, PinType

type Node = tuple[int, int, int]  # x and y in KiCad nm, then copper layer
type Segment = tuple[Node, Node]
_FACES = (pcbnew.F_Cu, pcbnew.B_Cu)
# Rotated pad centers and SES track endpoints can round independently.
_PAD_ROUNDING_NM = 2


@dataclass(frozen=True)
class Distance:
    """Planar centerline length on each face and count of layer changes."""

    front_mm: float = 0.0
    back_mm: float = 0.0
    vias: int = 0

    @property
    def length_mm(self) -> float:
        """Sum the planar lengths, excluding the via barrels."""
        return self.front_mm + self.back_mm

    def along(self, a: Node, b: Node) -> Distance:
        """Accumulate one edge in the rooted route tree."""
        if a[2] != b[2]:
            return Distance(self.front_mm, self.back_mm, self.vias + 1)
        length = pcbnew.ToMM(math.dist(a[:2], b[:2]))
        if a[2] == pcbnew.F_Cu:
            return Distance(self.front_mm + length, self.back_mm, self.vias)
        return Distance(self.front_mm, self.back_mm + length, self.vias)


@dataclass
class Tree:
    """Pad anchors and undirected edges used to measure the route."""

    anchors: dict[str, Node]
    edges: list[Segment]
    series: tuple[tuple[str, int], ...] = ()  # reference and ohms


@dataclass
class Route:
    """Single-driver route with every pin and geometric branch or stub."""

    driver: str
    paths: dict[str, Distance]
    junctions: list[dict[str, object]]
    tree: Tree | None = None


def _orientation(a: Node, b: Node, c: Node) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _graph(
    segments: list[Segment], vias: list[Segment], points: set[Node]
) -> dict[Node, list[Node]]:
    graph: dict[Node, list[Node]] = {p: [] for p in points}
    edges = vias.copy()
    for index, (a, b) in enumerate(segments):
        if a == b:
            raise ValueError("zero-length track")
        # An interior/interior crossing makes an extra connection. Require
        # explicit segment vertices there before interpreting the tree.
        for c, d in segments[:index]:
            if (
                a[2] == c[2]
                and _orientation(a, b, c) * _orientation(a, b, d) < 0
                and _orientation(c, d, a) * _orientation(c, d, b) < 0
            ):
                raise ValueError("unsplit same-layer crossing")
        inner = sorted(
            p
            for p in points
            if p[2] == a[2]
            and min(a, b) <= p <= max(a, b)
            and _orientation(a, b, p) == 0
        )
        edges.extend(pairwise(inner))
    for a, b in edges:
        graph[a].append(b)
        graph[b].append(a)
    return graph


def measure(
    driver: str, pads: dict[str, Node], segments: list[Segment], vias: list[Segment]
) -> Route:
    """Measure a connected tree of straight outer-layer tracks and through vias."""
    ends = {p for segment in segments for p in segment}
    anchors = {}
    for pin, pad in pads.items():
        nearby = [
            p
            for p in ends
            if p[2] == pad[2] and math.dist(p[:2], pad[:2]) <= _PAD_ROUNDING_NM
        ]
        if len(nearby) > 1:
            raise ValueError(f"ambiguous track endpoints at {pin}")
        anchors[pin] = nearby[0] if nearby else pad
    points = ends | set(anchors.values()) | {p for via in vias for p in via}
    graph = _graph(segments, vias, points)
    root = anchors[driver]
    distances = {root: Distance()}
    stack = [root]
    while stack:
        a = stack.pop()
        for b in graph[a]:
            if b not in distances:
                distances[b] = distances[a].along(a, b)
                stack.append(b)
    if distances.keys() != points:
        raise ValueError("disconnected pin or route copper")
    if sum(map(len, graph.values())) != 2 * (len(points) - 1):
        raise ValueError("loop or overlapping copper")
    pins = set(anchors.values())
    return Route(
        driver,
        {pin: distances[p] for pin, p in sorted(anchors.items()) if pin != driver},
        [
            {
                "xy_nm": [p[0], p[1]],
                "face": "F.Cu" if p[2] == pcbnew.F_Cu else "B.Cu",
                "degree": len(graph[p]),
                "length_mm": distances[p].length_mm,
            }
            for p in sorted(points)
            if len(graph[p]) > 2  # noqa: PLR2004 — a branch has at least three edges
            or (len(graph[p]) == 1 and p not in pins)
        ],
        Tree(anchors, sorted((a, b) for a in graph for b in graph[a] if a < b)),
    )


def _copper(tracks: list[pcbnew.PCB_TRACK]) -> tuple[list[Segment], list[Segment]]:
    segments = []
    vias = []
    for track in tracks:
        if isinstance(track, pcbnew.PCB_VIA):
            if not all(track.IsOnLayer(layer) for layer in _FACES):
                raise ValueError("unsupported buried or blind via")
            p = track.GetPosition()
            vias.append(((p.x, p.y, pcbnew.F_Cu), (p.x, p.y, pcbnew.B_Cu)))
        else:
            layer = track.GetLayer()
            if isinstance(track, pcbnew.PCB_ARC) or layer not in _FACES:
                raise ValueError("unsupported arc or inner-layer track")
            a, b = track.GetStart(), track.GetEnd()
            segments.append(((a.x, a.y, layer), (b.x, b.y, layer)))
    return segments, vias


def _board_pads(
    board: pcbnew.BOARD, nets: frozenset[str] | None = None
) -> dict[str, dict[str, Node]]:
    if nets is None:
        nets = SCAN_NETS
    pads: dict[str, dict[str, Node]] = defaultdict(dict)
    for pad in board.GetPads():
        net = pad.GetNetname()
        if net in nets:
            layer = pad.GetLayer()
            if layer not in _FACES or all(pad.IsOnLayer(face) for face in _FACES):
                raise ValueError(f"{net}: unsupported pad layers")
            pin = f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}"
            if pin in pads[net]:
                raise ValueError(f"{net}: duplicate pad {pin}")
            p = pad.GetPosition()
            pads[net][pin] = (p.x, p.y, layer)
    return pads


def geometry(
    board: pcbnew.BOARD, nets: frozenset[str]
) -> tuple[dict[str, dict[str, Node]], dict[str, list[pcbnew.PCB_TRACK]]]:
    """Read outer-layer scan pads and tracks and reject signal zones."""
    pads = _board_pads(board, nets)
    tracks: dict[str, list[pcbnew.PCB_TRACK]] = defaultdict(list)
    for track in board.GetTracks():
        tracks[track.GetNetname()].append(track)
    for zone in board.Zones():
        if not zone.GetIsRuleArea() and zone.GetNetname() in nets:
            raise ValueError(f"{zone.GetNetname()}: unsupported signal zone")
    return pads, tracks


def scan_routes(board: pcbnew.BOARD, mapping: dict[str, str]) -> dict[str, Route]:
    """Require the capture's scan pads and resolve their drivers on the PCB."""
    refs = {path: ref for ref, path in mapping.items()}
    x035 = "T0/CORE/U1" in refs
    nets = X035_SCAN_NETS if x035 else SCAN_NETS
    pads, tracks = geometry(board, nets)
    libs = KiCadLibraries.from_env()
    if "SUP/RP1" in refs:
        circuit = x035_discrete.selected(libs)
    else:
        circuit = x035_full.capture(libs) if x035 else capture(libs).flatten()
    routes = {}
    for net in sorted(nets):
        pins = circuit.nets[net].pins
        names = {f"{refs[p.part.ref]}.{p.number}": p for p in pins}
        if names.keys() != pads[net].keys():
            mismatch = sorted(names.keys() ^ pads[net].keys())
            raise ValueError(f"{net}: unexpected or missing pads {mismatch}")
        drivers = [
            name
            for name, p in names.items()
            if p.type == PinType.OUTPUT or (p.part.ref == "SUP/U1" and net != "sdi")
        ]
        if len(drivers) != 1:
            raise ValueError(f"{net}: expected one scan driver, found {drivers}")
        try:
            routes[net] = measure(drivers[0], pads[net], *_copper(tracks[net]))
        except ValueError as exc:
            raise ValueError(f"{net}: {exc}") from exc
    return routes


class ClockComparison(TypedDict):
    """Signed SRCLK planar length difference across a serial data link."""

    data_net: str
    launch_clock_pin: str
    capture_clock_pin: str
    launch_mm: float
    capture_mm: float
    capture_minus_launch_mm: float


def adjacent_clocks(routes: dict[str, Route]) -> list[ClockComparison]:
    """Compare SRCLK paths at the two ends of every inter-stage data link."""
    clocks = {
        pin.split(".")[0]: (pin, d.length_mm)
        for pin, d in routes["srclk"].paths.items()
    }
    rows: list[ClockComparison] = []
    for net, route in routes.items():
        if net.startswith("PLANE/chain_"):
            (receiver,) = route.paths
            launch_pin, launch = clocks[route.driver.split(".")[0]]
            capture_pin, capture_length = clocks[receiver.split(".")[0]]
            rows.append(
                {
                    "data_net": net,
                    "launch_clock_pin": launch_pin,
                    "capture_clock_pin": capture_pin,
                    "launch_mm": launch,
                    "capture_mm": capture_length,
                    "capture_minus_launch_mm": capture_length - launch,
                }
            )
    return sorted(
        rows,
        key=lambda row: abs(row["capture_minus_launch_mm"]),
        reverse=True,
    )


def main() -> None:
    """Write the measured path report for the given board and adjacent map."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    args = parser.parse_args()
    digest = hashlib.sha256(args.board.read_bytes()).hexdigest()
    board = pcbnew.LoadBoard(str(args.board))
    mapping = json.loads(args.board.with_name("placement-map.json").read_text())
    try:
        routes = scan_routes(board, mapping)
    except ValueError as exc:
        parser.exit(1, f"scan path extraction failed: {exc}\n")
    if hashlib.sha256(args.board.read_bytes()).hexdigest() != digest:
        parser.exit(1, "board changed during extraction\n")
    report = {
        "board_sha256": digest,
        "nets": {
            net: {
                "driver": r.driver,
                "paths": {
                    pin: {**asdict(d), "length_mm": d.length_mm}
                    for pin, d in r.paths.items()
                },
                "junctions": r.junctions,
            }
            for net, r in routes.items()
        },
        "adjacent_clocks": adjacent_clocks(routes),
    }
    sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
