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

from boards.ci import scan_drive, scan_dvi, scan_paths
from boards.ci.scan_paths import Distance, Route, Tree
from design import x035_damp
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
            or (p.part.ref.startswith("Y") and p.number == "2")
        ]
        if name != names[0]:
            ref = driver.split(".")[0]
            fp = board.FindFootprintByReference(ref)
            value = expected[driver].part.value
            if fp.IsDNP() or fp.GetValue() != value:
                raise ValueError(f"{ref}: expected fitted {value} ohm resistor")
            links.append((ref, int(str(value))))
        parts.append(
            scan_paths.measure(
                driver,
                pads[name],
                *scan_paths._copper(tracks[name]),  # noqa: SLF001
            )
        )
    return _combine(parts, tuple(links))


def main() -> None:
    """Report threshold returns and required timing for all matched cases."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("hc165", type=Path)
    parser.add_argument(
        "--fine", action="store_true", help="halve spatial and time steps"
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    text = scan_drive.read_model(args.hc165)
    raw = args.board.read_bytes()
    mapping = json.loads(args.board.with_name("placement-map.json").read_text())
    refs = {path: ref for ref, path in mapping.items()}
    board = pcbnew.LoadBoard(str(args.board))
    circuit = x035_damp.capture(KiCadLibraries.from_env())
    routes = {
        net: routed_tree(board, refs, circuit, net) for net in ("srclk", "commit")
    }
    if raw != args.board.read_bytes():
        raise ValueError("board changed during extraction")

    def run(job: tuple[tuple[int, int, int, bool], int]) -> dict[str, float]:
        (pad, sink, ps, flat), load = job
        src = scan_drive.Source(12, ps / 1000, flat, pad_pf=pad)
        waves = [
            scan_drive.pulse(
                text, routes[net], load, src, idle_high=net == "commit", fine=args.fine
            )
            for net in ("srclk", "commit")
        ]
        return {
            "pad_pf": pad,
            "sink_pf": sink,
            "command_ps": ps,
            "flat": flat,
            "load_pf": load,
            **scan_drive.pair_metrics(waves[0], waves[1], 250),
        }

    with ThreadPoolExecutor(args.jobs) as pool:
        cases = list(pool.map(run, product(scan_dvi.fitted_commands(), (4, 8))))
    report = {
        "board_sha256": hashlib.sha256(raw).hexdigest(),
        "drive_ma": 12,
        "fine": args.fine,
        "flagged": sum(bool(c["clock_returns"] or c["commit_returns"]) for c in cases),
        "cases": cases,
    }
    sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
