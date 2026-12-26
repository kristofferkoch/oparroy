"""Compare scan orders and bit assignments without editing the captured board."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from functools import cache
from itertools import combinations, pairwise
from pathlib import Path

import pcbnew

type Point = tuple[int, int]
type Edge = tuple[Point, Point]
type Order = tuple[str, ...]
type Pins = dict[str, tuple[str, Point]]
_CONTROL = (15, 1, 2, 3, 4, 5, 6, 7)
_OBSERVE = (11, 12, 13, 14, 3, 4, 5, 6)
_CROSSING_MM = 2.0
_NM = 1_000_000


def length(edge: Edge) -> float:
    """Shortest unobstructed 45-degree path in mm."""
    a, b = edge
    x, y = sorted((abs(a[0] - b[0]), abs(a[1] - b[1])))
    return (y + (math.sqrt(2) - 1) * x) / _NM


def crosses(first: Edge, second: Edge) -> bool:
    """Count proper intersections of straight chords, excluding shared ends."""

    def side(a: Point, b: Point, c: Point) -> int:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    a, b = first
    c, d = second
    if (a[0] < c[0] and a[0] < d[0] and b[0] < c[0] and b[0] < d[0]) or (
        a[0] > c[0] and a[0] > d[0] and b[0] > c[0] and b[0] > d[0]
    ):
        return False
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


@dataclass(frozen=True)
class Chain:
    """Fixed serial input and output pad positions in nm."""

    start: Point
    end: Point
    stages: dict[str, Edge]
    controls: frozenset[str]

    def edges(self, order: Order) -> list[Edge]:
        """Include both controller legs."""
        return [
            (self.start, self.stages[order[0]][0]),
            *((self.stages[a][1], self.stages[b][0]) for a, b in pairwise(order)),
            (self.stages[order[-1]][1], self.end),
        ]

    def shortest(self) -> Order:
        """Exact directed path with a contiguous observe suffix."""

        @cache
        def visit(last: str, remaining: frozenset[str]) -> tuple[float, Order]:
            at = self.stages[last][1] if last else self.start
            if not remaining:
                return length((at, self.end)), ()
            choices = []
            for stage in remaining & self.controls or remaining:
                cost, tail = visit(stage, remaining - {stage})
                choices.append(
                    (length((at, self.stages[stage][0])) + cost, (stage, *tail))
                )
            return min(choices)

        return visit("", frozenset(self.stages))[1]


@dataclass(frozen=True)
class Layout:
    """Scan interfaces and external pads, with coordinates in nm."""

    chain: Chain
    order: Order
    slots: Pins
    targets: dict[str, list[Point]]


def _order(links: dict[str, tuple[str, str]]) -> Order:
    result = []
    net = "sdo"
    while net in links and len(result) < len(links):
        stage, net = links[net]
        result.append(stage)
    if net != "sdi" or len(result) != len(links):
        raise ValueError("incomplete or cyclic scan chain")
    return tuple(result)


def _parallel(
    name: str,
    number: int,
    refs: dict[str, str],
    pads: dict[str, Pins],
    targets: dict[str, list[Point]],
) -> tuple[str, Point]:
    # Preserve the physical register endpoint in the placement proxy,
    # and the upstream signal name in the firmware frame.
    net, point = pads[refs[f"PLANE/{name}/U1"]][str(number)]
    targets[net].remove(point)
    if name.startswith("OBS") and "Zobs0_3" in refs:
        series = refs[f"Zobs{name[3:]}_{number}"]
        if pads[series]["2"][0] != net or targets[net] != [pads[series]["2"][1]]:
            raise ValueError(f"disconnected observe resistor at {name}.{number}")
        net, source = pads[series]["1"]
        targets[net].remove(source)
    return net, point


def layout(board: pcbnew.BOARD, mapping: dict[str, str]) -> Layout:
    """Read physical pad positions and follow the fitted serial nets."""
    refs = {path: ref for ref, path in mapping.items()}
    pads: dict[str, Pins] = defaultdict(dict)
    targets: dict[str, list[Point]] = defaultdict(list)
    for pad in board.GetPads():
        ref = pad.GetParentFootprint().GetReference()
        pos = pad.GetPosition()
        net = pad.GetNetname()
        point = (pos.x, pos.y)
        pads[ref][pad.GetNumber()] = net, point
        targets[net].append(point)

    controls = frozenset([*(f"AUX{i}" for i in range(3)), *(f"T{i}" for i in range(8))])
    stages = {}
    links = {}
    slots = {}
    for name in sorted(controls | {"OBS0", "OBS1"}):
        ref = refs[f"PLANE/{name}/U1"]
        pins = pads[ref]
        incoming, a = pins["14" if name in controls else "10"]
        outgoing, b = pins["9"]
        delay = refs.get(f"Zd_data_{name}")
        if delay:
            if pads[delay]["1"][0] != outgoing:
                raise ValueError(f"disconnected serial delay at {name}")
            outgoing = pads[delay]["2"][0]
        stages[name] = (a, b)
        links[incoming] = name, outgoing
        for number in _CONTROL if name in controls else _OBSERVE:
            slots[f"{name}.{number}"] = _parallel(name, number, refs, pads, targets)
    order = _order(links)
    if set(order[: len(controls)]) != controls or set(order) != set(stages):
        raise ValueError("expected all control stages before observe stages")
    if len({net for net, _ in slots.values()}) != len(slots):
        raise ValueError("duplicate parallel signal")
    for net, _ in slots.values():
        spare = net.startswith("PLANE/") and "_spare" in net
        if not net or bool(targets[net]) == spare:
            raise ValueError(f"invalid parallel target {net}")
    sup = pads[refs["SUP/U1"]]
    (start,) = [pt for net, pt in sup.values() if net == "sdo"]
    (end,) = [pt for net, pt in sup.values() if net == "sdi"]
    return Layout(Chain(start, end, stages, controls), order, slots, targets)


@dataclass(frozen=True)
class Estimate:
    """Geometric proxies and the corresponding physical pin map."""

    serial_mm: float
    longest_serial_mm: float
    parallel_mm: float
    broadcast_mm: float
    crossings: int
    order: Order
    signals: dict[str, str]


def tree(points: list[Point]) -> list[Edge]:
    """Minimum spanning tree over all pads of a net, including pull-downs."""
    pending = set(points)
    if not pending:
        return []
    start = min(pending)
    pending.remove(start)
    nearest = {p: (length((start, p)), start) for p in pending}
    result = []
    while nearest:
        end = min(nearest, key=lambda p: (nearest[p], p))
        _, a = nearest.pop(end)
        result.append((a, end))
        for p, previous in nearest.items():
            nearest[p] = min(previous, (length((end, p)), end))
    return result


def _cost(edges: list[Edge], fixed: list[Edge]) -> float:
    return sum(map(length, edges)) + _CROSSING_MM * (
        sum(crosses(a, b) for a in edges for b in fixed)
        + sum(crosses(a, b) for a, b in combinations(edges, 2))
    )


def estimate(data: Layout, order: Order, steps: int = 0, seed: int = 0) -> Estimate:
    """Anneal within each register family. Keep the best assignment visited."""
    broadcast = [
        e
        for net in ("srclk", "commit", "oe_n", "rclr_n")
        if net != "rclr_n" or net in data.targets
        for e in tree(data.targets[net])
    ]
    serial = data.chain.edges(order)
    names = list(data.slots)
    signals = [data.slots[name][0] for name in names]
    groups = [
        [
            i
            for i, key in enumerate(names)
            if (key.split(".")[0] in data.chain.controls) == control
        ]
        for control in (True, False)
    ]

    @cache
    def lead(i: int, net: str) -> list[Edge]:
        point = data.slots[names[i]][1]
        return tree([point, *data.targets[net]])

    edges = [lead(i, net) for i, net in enumerate(signals)]
    best = signals.copy()
    score = low = 0.0
    rng = random.Random(seed)  # noqa: S311 — reproducible search
    for step in range(steps):
        i, j = rng.sample(rng.choice(groups), 2)
        proposal = [lead(i, signals[j]), lead(j, signals[i])]
        fixed = (
            serial
            + broadcast
            + [
                edge
                for k, group in enumerate(edges)
                if k not in (i, j)
                for edge in group
            ]
        )
        delta = _cost(proposal[0] + proposal[1], fixed) - _cost(
            edges[i] + edges[j], fixed
        )
        temperature = 8.0 * 0.005 ** (step / steps)
        if delta <= 0 or rng.random() < math.exp(-delta / temperature):
            signals[i], signals[j] = signals[j], signals[i]
            edges[i], edges[j] = proposal
            score += delta
            if score < low:
                best = signals.copy()
                low = score
    parallel = [edge for i, net in enumerate(best) for edge in lead(i, net)]
    return Estimate(
        sum(map(length, serial)),
        max(map(length, serial)),
        sum(map(length, parallel)),
        sum(map(length, broadcast)),
        sum(crosses(a, b) for a, b in combinations(serial + broadcast + parallel, 2)),
        order,
        dict(zip(names, best, strict=True)),
    )


def trial_positions(
    board: pcbnew.BOARD, moves: dict[str, tuple[float, float, float]]
) -> None:
    """Move the in-memory footprints only. Reject obvious placement collisions."""
    for ref, (x, y, angle) in moves.items():
        part = board.FindFootprintByReference(ref)
        if not part:
            raise ValueError(f"unknown footprint {ref}")
        part.SetPosition(pcbnew.VECTOR2I(round(x * _NM), round(y * _NM)))
        part.SetOrientationDegrees(angle)
    boxes = {
        f.GetReference(): f.GetBoundingBox(False, False)  # noqa: FBT003 — exclude fields and text
        for f in board.GetFootprints()
    }
    obstacles = [
        zone.GetBoundingBox()
        for zone in board.Zones()
        if zone.GetIsRuleArea() or zone.GetZoneName() == "regulator-thermal-tab"
    ]
    outline = board.GetBoardEdgesBoundingBox()
    outline.Inflate(-pcbnew.FromMM(2))
    for ref in moves:
        box = boxes[ref]
        if not outline.Contains(box) or any(box.Intersects(z) for z in obstacles):
            raise ValueError(f"{ref} outside usable area")
        for other, target in boxes.items():
            if ref != other and box.Intersects(target):
                raise ValueError(f"{ref} overlaps {other}")


def main() -> None:
    """Compare the captured layout with a trial in JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--moves", type=Path)
    parser.add_argument("--steps", type=int, default=8000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.steps < 0:
        parser.error("steps must be nonnegative")
    board = pcbnew.LoadBoard(str(args.board))
    mapping = json.loads(args.board.with_name("placement-map.json").read_text())
    original = layout(board, mapping)
    moves = json.loads(args.moves.read_text()) if args.moves else {}
    trial_positions(board, moves)
    data = layout(board, mapping)
    order = data.chain.shortest()
    json.dump(
        {
            "board_sha256": hashlib.sha256(args.board.read_bytes()).hexdigest(),
            "seed": args.seed,
            "steps": args.steps,
            "moves": moves,
            "baseline": asdict(estimate(original, original.order)),
            "placement_only": asdict(estimate(data, data.order)),
            "reordered": asdict(estimate(data, order)),
            "candidate": asdict(estimate(data, order, args.steps, args.seed)),
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
