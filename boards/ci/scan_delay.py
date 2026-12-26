"""Extract the fitted 1 MHz scan networks and screen serial setup and hold."""

import argparse
import json
import math
import random
import sys
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import scan_damp, scan_margin, scan_paths, scan_si, x035_ac_search
from design import x035_delay
from oparroy.dsl import Circuit, KiCadLibraries, Net


@dataclass
class Network:
    """One measured tree, including passive branches to all IC inputs."""

    route: scan_paths.Route
    loads: list[str]
    pull: str = ""
    cap: str = ""


_HALF_GRID = 50_002  # 0.1 mm router grid with 2 nm rounding allowance.
_BIT_NS = 800


def _tree(
    board: pcbnew.BOARD, seen: set[str], resistors: list[tuple[str, int]]
) -> scan_paths.Tree:
    pads, tracks = scan_paths.geometry(board, frozenset(seen))
    tree = scan_paths.Tree({}, [], tuple(resistors))
    for key in sorted(seen):
        seg, via = scan_paths._copper(tracks[key])  # noqa: SLF001
        try:
            points = scan_damp.grid_anchors(board, pads[key], seg)
            ends = [p for e in seg + via for p in e]
            for keypin, (x, y, z) in points.items():
                if (x, y, z) in ends:
                    continue
                candidates = [
                    p
                    for p in ends
                    if p[2] == z
                    and max(abs(x - p[0]), abs(y - p[1])) <= _HALF_GRID
                    and ends.count(p) == 1
                ]
                # Cleanup can leave the tee on a pad away from its centre.
                if not candidates:
                    ref, num = keypin.split(".")
                    pad = board.FindFootprintByReference(ref).FindPadByNumber(num)
                    candidates = [
                        p
                        for p in set(ends)
                        if p[2] == z and pad.HitTest(pcbnew.VECTOR2I(*p[:2]))
                    ]
                if len(candidates) == 1:
                    points[keypin] = candidates[0]
            part = scan_paths.measure(next(iter(points)), points, seg, via)
        except ValueError as exc:
            raise ValueError(key) from exc
        if part.tree is None:
            raise ValueError(key)
        tree.anchors.update(part.tree.anchors)
        tree.edges.extend(part.tree.edges)
    return tree


def _connected(net: Net | None, pin: str) -> Net:
    if net is None:
        raise ValueError(f"open terminal at {pin}")
    return net


def _network(
    board: pcbnew.BOARD, c: Circuit, refs: dict[str, str], source: str, number: int
) -> Network:
    root = _connected(c.parts[source].pin(number).net, source)
    todo = [root]
    seen = set()
    resistors = []
    loads = []
    pull = cap = ""
    while todo:
        net = todo.pop()
        if net.name in seen:
            continue
        seen.add(net.name)
        for p in net.pins:
            ref = refs[p.part.ref]
            pin = ref + "." + p.number
            if (p.part.ref, p.number) == (source, str(number)):
                continue
            if ref.startswith("R") and p.number == "1":
                other = _connected(p.part.pin(2).net, pin)
                if other.name == "GND":
                    pull = pin
                else:
                    resistors.append(
                        (ref, int(str(p.part.value).replace("1k", "1000")))
                    )
                    todo.append(other)
            if ref.startswith("U"):
                loads.append(pin)
            if ref.startswith("C"):
                cap = pin
    tree = _tree(board, seen, resistors)
    route = scan_paths.Route(refs[source] + "." + str(number), {}, [], tree)
    _verify(board, c, refs, tree)
    return Network(route, sorted(loads), pull, cap)


def _verify(
    board: pcbnew.BOARD, c: Circuit, refs: dict[str, str], tree: scan_paths.Tree
) -> None:
    refs_inverse = {v: k for k, v in refs.items()}
    for endpoint in tree.anchors:
        ref = endpoint.split(".")[0]
        fp = board.FindFootprintByReference(ref)
        if fp.IsDNP() or fp.GetValue() != str(c.parts[refs_inverse[ref]].value):
            raise ValueError(endpoint)


def extract(path: Path) -> dict[str, Network]:
    """Check all fitted values and pad nets before following the series resistors."""
    board = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    c = x035_delay.capture(KiCadLibraries.from_env())
    x035_ac_search.verify_pads(board, mapping, c)
    refs = {v: k for k, v in mapping.items()}
    nets = {}

    def network(name: str, source: str, number: int) -> None:
        nets[name] = _network(board, c, refs, source, number)

    network("srclk", "SUP/U1", 29)
    network("commit", "Zguard", 6)
    network("rclr_n", "Xinhibit", 8)
    for kind, pkg, pin in (("north", 0, 6), ("south", 0, 4), ("middle", 1, 6)):
        network(kind, f"Zd_buf{pkg}", pin)
    for i, (stage, pin) in enumerate(((2, 7), (2, 2), (1, 1))):
        network(f"a{i}", f"PLANE/AUX{stage}/U1", pin)
    for stage in (*x035_delay.STAGES, "OBS1"):
        network(stage, f"PLANE/{stage}/U1", 9)
    return nets


def _serial(row: dict, ns: list[float], wave: list[float]) -> None:
    # Returning after an isolated short bit can advance the first crossing.
    # Keep the isolated step for the latest setup crossing.

    j = bisect_left(ns, _BIT_NS)
    if wave[j] < 0.7 * 3.3:
        raise ValueError("serial bit never reached a valid high")
    row["residual"] = abs(3.3 - wave[j])
    # Bound unmodelled tail by the largest residual in the sampled tail.
    residual = max(abs(3.3 - v) for v in wave[bisect_left(ns, _BIT_NS - 2) :])
    row["early_ns"] = scan_si.edge(ns, [v + residual for v in wave]).first_ns
    row["rise_ns"] = (
        ns[next(i for i, v in enumerate(wave) if v >= 0.9 * 3.3)]
        - ns[next(i for i, v in enumerate(wave) if v >= 0.1 * 3.3) - 1]
    )


@dataclass
class _Corner:
    sign: int
    pf: int
    switch: bool
    pair: tuple[str, str] | None


def _load(
    lines: list[str],
    nodes: dict[str, str],
    net: Network,
    rng: random.Random,
    corner: _Corner,
) -> None:
    sign, pf, switch, pair = corner.sign, corner.pf, corner.switch, corner.pair
    serial = bool(net.cap)
    for i, line in enumerate(lines):
        if line.startswith("Rlink"):
            body, val = line.rsplit(" ", 1)
            tol = sign if serial else rng.choice((-1, 1))
            lines[i] = f"{body} {float(val) * (1 + tol * 0.01)}"
    for i, pin in enumerate(net.loads):
        load = pf if serial else rng.randint(2, 6) if switch else rng.randint(4, 10)
        if pair:
            load = {pair[0]: 4, pair[1]: 10}.get(pin.split(".")[0], 7)
        lines.append(f"Cin{i} {nodes[pin]} 0 {load}p")
    if net.pull:
        lines.append(f"Rbias {nodes[net.pull]} 0 47k")
    if serial:
        lines.append(f"Crc {nodes[net.cap]} 0 {82 * (1 + 0.05 * sign)}p")


def trial(
    net: Network,
    name: str,
    seed: int,
    pair: tuple[str, str] | None = None,
    *,
    schmitt: frozenset[str] = frozenset(),
) -> dict:
    """Simulate one normalized edge and include residual charge for serial hold."""
    rng = random.Random(seed)  # noqa: S311 — deterministic load sweep
    serial = bool(net.cap)
    switch = name in ("north", "south", "middle", "a2")
    buffered = name in ("north", "south", "middle")
    supply = 3.2 if switch else 3.3
    if serial:
        driver, ramp, pf, sign = list(product((20, 50, 100), (1, 5), (4, 10), (-1, 1)))[
            seed
        ]
    else:
        driver = rng.choice(
            (15, 25, 35)
            if buffered
            else (50, 100, 150)
            if name.startswith("a")
            else (20, 35, 50)
        )
        ramp = rng.choice((1, 5) if name.startswith("a") else (0.5, 1, 3, 5))
        sign = 0
    if pair:
        driver, ramp = ((20, 0.5), (50, 5))[seed]
    lines, nodes = scan_si.ladder(net.route, fine=True)
    _load(lines, nodes, net, rng, _Corner(sign, pf if serial else 0, switch, pair))
    deck = [
        "Scan delay",
        f"Vsrc src 0 PWL(0 0 2n 0 {2 + ramp}n {supply})",
        f"Rsrc src {nodes[net.route.driver]} {driver}",
        *lines,
    ]
    with TemporaryDirectory() as tmp:
        times, current, *waves = scan_si.transient(
            deck,
            ["i(Vsrc)", *[f"v({nodes[p]})" for p in net.loads]],
            Path(tmp),
            850 if serial else 125,
            0.1 if serial else 0.025,
        )
    ns = [t * 1e9 - 2 for t in times]
    row: dict = {"name": name, "case": seed, "peak_ma": max(map(abs, current)) * 1000}
    if pair:
        row["light_heavy"] = pair
    if serial or name == "srclk" or (schmitt and name == "commit"):
        row["edges"] = {}
        if schmitt and name == "srclk":
            row["rising"] = {}
        for pin, wave in zip(net.loads, waves, strict=True):
            # Mirror a 15% falling threshold onto the rising step.
            upper = 0.85 if pin.split(".")[0] in schmitt else 0.7
            edge = scan_si.edge(ns, wave, upper=upper)
            if "rising" in row:
                # Only rising edges clock the registers. Retain the mirrored
                # falling threshold for high/low pulse widths in edges.
                ref = pin.split(".")[0]
                rise = scan_si.edge(ns, wave, upper=0.75) if ref in schmitt else edge
                row["rising"][ref] = [
                    rise.first_ns,
                    rise.settled_ns,
                    rise.midpoint_ns,
                    rise.reversals,
                ]
            row["edges"][pin.split(".")[0]] = [
                edge.first_ns,
                edge.settled_ns,
                edge.midpoint_ns,
                edge.reversals,
            ]
    if serial:
        row["source"] = net.route.driver.split(".")[0]
        row["ramp"] = ramp
        _serial(row, ns, waves[0])
    else:
        dc = supply * 47000 / (47000 + driver) if net.pull else supply
        row.update(
            scan_margin.metrics(
                ns,
                net.loads,
                waves,
                (0.3 * supply, 2.4 if switch else 0.7 * supply),
                dc if switch else None,
            )
        )
    return row


def budget(rows: list[dict]) -> dict:
    """Stress with zero internal minimum delay and 310 ns launch plus setup."""
    result = {}
    clocks = [r.get("rising", r["edges"]) for r in rows if r["name"] == "srclk"]
    for name in sorted({r["name"] for r in rows if "source" in r}):
        data = [r for r in rows if r["name"] == name]
        a = data[0]["source"]
        (b,) = data[0]["edges"]
        early = min(r["early_ns"] for r in data)
        late = max(r["edges"][b][1] for r in data)
        result[name] = {
            "launch": a,
            "capture": b,
            "hold": early - 5 - max(c[b][1] - c[a][0] for c in clocks),
            "setup": 1000 - 310 - late + min(c[b][0] - c[a][1] for c in clocks),
        }
    return result


def clock_pulses(rows: list[dict]) -> dict[str, float]:
    """Minimum source high and low widths in ns for each SRCLK receiver.

    Pair independent edge corners at the same pin. The linear ladder
    mirrors rising edges for falling edges. Use the slower 2 V HC594
    pulse requirement for both families (docs/x035-delay.md).
    """
    clocks = [r["edges"] for r in rows if r["name"] == "srclk"]
    if not clocks or not clocks[0] or any(c.keys() != clocks[0].keys() for c in clocks):
        raise ValueError("missing SRCLK receivers")
    widths = {}
    for pin in clocks[0]:
        windows = [c[pin] for c in clocks]
        for first, settled, _, reversals in windows:
            if not (
                math.isfinite(first) and math.isfinite(settled) and first <= settled
            ):
                raise ValueError(f"invalid SRCLK window at {pin}")
            if reversals:
                raise ValueError(f"SRCLK recrossing at {pin}")
        widths[pin] = 125 + max(w[1] for w in windows) - min(w[0] for w in windows)
    return widths


def stress(
    nets: dict[str, Network], *, schmitt: frozenset[str] = frozenset()
) -> list[dict]:
    """Put the lightest clock load at launch and the heaviest at capture."""
    return [
        trial(
            nets["srclk"],
            "srclk",
            seed,
            (n.route.driver.split(".")[0], n.loads[0].split(".")[0]),
            schmitt=schmitt,
        )
        for n in nets.values()
        if n.cap
        for seed in range(2)
    ]


def main() -> None:
    """Run the complete serial matrix and sampled broadcast trials."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--cases", type=int, default=64)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument(
        "--schmitt",
        action="store_true",
        help="screen both observe registers with a wider input threshold band",
    )
    args = parser.parse_args()
    nets = extract(args.board)
    schmitt: frozenset[str] = frozenset()
    mapping = json.loads(args.board.with_suffix(".json").read_text())
    if args.schmitt or "Zobs0_3" in mapping.values():
        schmitt = frozenset(
            ref
            for ref, key in mapping.items()
            if key in {"PLANE/OBS0/U1", "PLANE/OBS1/U1"}
        )

    def run(job: tuple[str, int]) -> dict:
        name, i = job
        return trial(nets[name], name, i, schmitt=schmitt)

    cases = [
        (name, i)
        for name, n in nets.items()
        for i in range(24 if n.cap else args.cases)
    ]
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, cases))
    rows.extend(stress(nets, schmitt=schmitt))
    sys.stdout.write(
        json.dumps(
            {
                "schmitt_screen": sorted(schmitt),
                "budget": budget(rows),
                "min_source_pulse_ns": clock_pulses(rows),
                "rows": rows,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
