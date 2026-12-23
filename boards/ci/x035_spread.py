"""Replay distributed AUX/OBS placement experiments on an X035 CI sketch."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import pcbnew

from boards.ci import scan_order
from design import x035_array, x035_band, x035_full
from oparroy.dsl import KiCadLibraries, annotate


def verify(path: Path, choice: scan_order.Estimate) -> scan_order.Estimate:
    """Read back the KiCad chain, parallel pin map and estimated geometry."""
    actual = scan_order.layout(
        pcbnew.LoadBoard(str(path)), json.loads(path.with_suffix(".json").read_text())
    )
    saved = scan_order.estimate(actual, actual.order)
    if saved != choice:
        raise ValueError("Saved scan assignment differs from the search result")
    return saved


def generate(directory: Path, trial: str, seed: int, steps: int = 8000) -> Path:
    """Search fixed positions, then verify the saved order and physical pins."""
    libs = KiCadLibraries.from_env()
    source = x035_full.clustered_capture(libs)
    refs = annotate(source).refs
    mapping = {r: k for k, r in refs.items()}
    sites = x035_full.clustered_placement()
    board = pcbnew.BOARD()
    x035_array.outline(board)
    x035_array.populate(board, source, refs, sites)
    positions = x035_band.moves(trial)
    scan_order.trial_positions(board, {refs[k]: v for k, v in positions.items()})
    data = scan_order.layout(board, mapping)
    choice = scan_order.estimate(data, data.chain.shortest(), steps, seed)
    path = x035_full.emit(
        directory,
        x035_band.remap(
            source, libs, f"x035-scan-{trial}", choice.order, choice.signals
        ),
        sites | positions,
    )
    saved = verify(path, choice)
    path.with_suffix(".scan.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "steps": steps,
                "moves": positions,
                "candidate": asdict(saved),
            },
            indent=2,
        )
        + "\n"
    )
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("trial", choices=x035_band.GROUPS)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    generate(args.directory, args.trial, args.seed)
