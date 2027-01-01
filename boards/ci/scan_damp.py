"""Replay the fitted scan branches on front-side X035 boards."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import pcbnew

from boards.ci import scan_paths, scan_si
from boards.ci.scan_paths import Distance, Route, Tree
from design import x035_damp, x035_efuse
from oparroy.dsl import Circuit, KiCadLibraries


def _sum(*steps: Distance) -> Distance:
    return Distance(
        sum(d.front_mm for d in steps),
        sum(d.back_mm for d in steps),
        sum(d.vias for d in steps),
    )


def _combine(parts: list[Route], links: tuple[tuple[str, int], ...]) -> Route:
    """Keep the physical copper length to each IC, excluding resistor bodies."""
    source, trunk, *arms = parts
    lead = source.paths[links[0][0] + ".1"]
    tree = Tree({}, [], links)
    # Match the original replay order, trunk, numbered arms, then source.
    for part in [trunk, *arms, source]:
        if part.tree is None:
            raise ValueError("missing measured copper")
        tree.anchors.update(part.tree.anchors)
        tree.edges.extend(part.tree.edges)
    paths = {
        pin: _sum(lead, trunk.paths[ref + ".1"], distance)
        for (ref, _), arm in zip(links[1:], arms, strict=True)
        for pin, distance in arm.paths.items()
    }
    return Route(source.driver, dict(sorted(paths.items())), [], tree)


def grid_anchors(
    board: pcbnew.BOARD,
    pads: dict[str, scan_paths.Node],
    segments: list[scan_paths.Segment],
) -> dict[str, scan_paths.Node]:
    """Accept a unique 0.1 mm grid endpoint inside the actual pad copper."""
    ends = {p for segment in segments for p in segment}
    anchors = pads.copy()
    half_grid_nm = 50002  # include 2 nm of KiCad coordinate rounding
    for pin, (x, y, layer) in pads.items():
        if pads[pin] in ends:
            continue
        ref, number = pin.split(".")
        pad = board.FindFootprintByReference(ref).FindPadByNumber(number)
        candidates = [
            p
            for p in ends
            if p[2] == layer
            and max(abs(x - p[0]), abs(y - p[1])) <= half_grid_nm
            and pad.HitTest(pcbnew.VECTOR2I(p[0], p[1]))
        ]
        if len(candidates) == 1:
            anchors[pin] = candidates[0]
    return anchors


def routed_tree(
    board: pcbnew.BOARD, refs: dict[str, str], circuit: Circuit, net: str
) -> Route:
    """Require fitted resistors and the exact driver and arm pad sets from the DSL."""
    names = [net + "_src", net, *(f"{net}_{i}" for i in range(1, 5))]
    pads, tracks = scan_paths.geometry(board, frozenset(names))
    links = []
    parts = []
    for name in names:
        expected = {
            f"{refs[p.part.ref]}.{p.number}": p for p in circuit.nets[name].pins
        }
        if expected.keys() != pads[name].keys():
            raise ValueError(f"{name}: wrong scan pads")
        (driver,) = [
            pin
            for pin, p in expected.items()
            if p.part.ref == "SUP/U1"
            or (p.part.ref == "Zguard" and p.number == "6")
            or (p.part.ref.startswith("Y") and p.number == "2")
        ]
        if name == "commit_src" and "Zguard" in refs:
            guard = board.FindFootprintByReference(refs["Zguard"])
            if guard.IsDNP() or guard.GetValue() != expected[driver].part.value:
                raise ValueError("expected fitted COMMIT guard")
        if name != names[0]:
            ref = driver.split(".")[0]
            fp = board.FindFootprintByReference(ref)
            value = expected[driver].part.value
            if fp.IsDNP() or fp.GetValue() != value:
                raise ValueError(f"{ref}: expected fitted {value} ohm resistor")
            links.append((ref, int(str(value))))
        segments, vias = scan_paths._copper(tracks[name])  # noqa: SLF001
        anchors = (
            grid_anchors(board, pads[name], segments)
            if "Zguard" in refs
            else pads[name]
        )
        parts.append(scan_paths.measure(driver, anchors, segments, vias))
    return _combine(parts, tuple(links))


def _capacitive(routes: dict[str, Route], jobs: int) -> list[dict[str, float]]:
    """Cross independent Thevenin drivers with uniform loads, including 10 pF."""
    from boards.ci import scan_drive  # noqa: PLC0415

    drivers = list(product((20, 50), (1, 5)))
    loads = (4, 8, 10)

    def run(job: tuple[str, tuple[int, int], int]) -> dict[str, scan_si.Pulse]:
        net, (ohms, ramp), pf = job
        pulses = scan_si.simulate(routes[net], scan_si.Scenario(ohms, ramp, pf, 0))
        if net == "commit":
            # Invert the linear pulse about VCC so the first edge falls.
            for pulse in pulses.values():
                pulse["rise"], pulse["fall"] = pulse["fall"], pulse["rise"]
        return pulses

    trials = list(product(routes, drivers, loads))
    with ThreadPoolExecutor(jobs) as pool:
        waves = dict(zip(trials, pool.map(run, trials), strict=True))
    return [
        {
            "clock_ohm": clock[0],
            "clock_ramp_ns": clock[1],
            "commit_ohm": commit[0],
            "commit_ramp_ns": commit[1],
            "load_pf": pf,
            **scan_drive.pair_metrics(
                waves["srclk", clock, pf], waves["commit", commit, pf], 250
            ),
        }
        for clock, commit, pf in product(drivers, drivers, loads)
    ]


def _fitted(
    routes: dict[str, Route], text: str, jobs: int, *, guarded: bool, fine: bool
) -> list[dict[str, float]]:
    """Use the fitted RP2040 command only on trees driven by that pad."""
    from boards.ci import scan_drive, scan_dvi  # noqa: PLC0415

    loads = (4, 8, 10) if guarded else (4, 8)
    drivers = list(product((20, 50), (1, 5))) if guarded else []
    commits = {
        (ohms, ramp, load): scan_drive.pulse(
            text,
            routes["commit"],
            load,
            scan_drive.Source(0, ramp, flat=False, ohm=ohms),
            idle_high=True,
            fine=fine,
        )
        for (ohms, ramp), load in product(drivers, loads)
    }

    def run(job: tuple[tuple[int, int, int, bool], int]) -> list[dict[str, float]]:
        (pad, sink, ps, flat), load = job
        src = scan_drive.Source(12, ps / 1000, flat, pad_pf=pad)
        clock = scan_drive.pulse(text, routes["srclk"], load, src, fine=fine)
        row = {
            "pad_pf": pad,
            "sink_pf": sink,
            "command_ps": ps,
            "flat": flat,
            "load_pf": load,
        }
        if guarded:
            return [
                {
                    **row,
                    "commit_ohm": ohms,
                    "commit_ramp_ns": ramp,
                    **scan_drive.pair_metrics(clock, commits[ohms, ramp, load], 250),
                }
                for ohms, ramp in drivers
            ]
        commit = scan_drive.pulse(
            text, routes["commit"], load, src, idle_high=True, fine=fine
        )
        return [{**row, **scan_drive.pair_metrics(clock, commit, 250)}]

    trials = product(scan_dvi.fitted_commands(), loads)
    with ThreadPoolExecutor(jobs) as pool:
        return [row for group in pool.map(run, trials) for row in group]


def main() -> None:
    """Report threshold returns and required timing for all matched cases."""
    from boards.ci import scan_drive  # noqa: PLC0415

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("hc165", type=Path, nargs="?")
    parser.add_argument(
        "--capacitive",
        action="store_true",
        help="use linear drivers and capacitive inputs without IBIS",
    )
    parser.add_argument(
        "--fine", action="store_true", help="halve spatial and time steps"
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.capacitive == (args.hc165 is not None) or (args.capacitive and args.fine):
        parser.error("provide hc165.ibs [--fine] or --capacitive")
    text = "" if args.capacitive else scan_drive.read_model(args.hc165)
    raw = args.board.read_bytes()
    mapping = json.loads(args.board.with_name("placement-map.json").read_text())
    refs = {path: ref for ref, path in mapping.items()}
    board = pcbnew.LoadBoard(str(args.board))
    guarded = "Zguard" in refs
    capture = x035_efuse.capture if guarded else x035_damp.capture
    circuit = capture(KiCadLibraries.from_env())
    routes = {
        net: routed_tree(board, refs, circuit, net) for net in ("srclk", "commit")
    }
    if raw != args.board.read_bytes():
        raise ValueError("board changed during extraction")

    if args.capacitive:
        cases = _capacitive(routes, args.jobs)
    else:
        cases = _fitted(routes, text, args.jobs, guarded=guarded, fine=args.fine)
    report = {
        "board_sha256": hashlib.sha256(raw).hexdigest(),
        "drive_ma": None if args.capacitive else 12,
        "capacitive": args.capacitive,
        "commit_driver": routes["commit"].driver,
        "commit_timing_origin": "HCS08 output command, excludes guard latency"
        if guarded
        else "RP2040 command",
        "fine": args.fine,
        "flagged": sum(bool(c["clock_returns"] or c["commit_returns"]) for c in cases),
        "cases": cases,
    }
    sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
