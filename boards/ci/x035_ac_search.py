"""Compare both AC bills of materials using identical scan search budgets."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import combinations
from pathlib import Path

import pcbnew

from boards.ci import scan_order as scan
from boards.ci import x035_spread
from design import x035_ac_board as ac
from design import x035_array, x035_band, x035_discrete, x035_full
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries, annotate

STEPS = 8000
SEEDS = range(4)


def layouts(
    board: Circuit, sites: dict[str, Pose] | None = None
) -> dict[str, scan.Layout]:
    """Measure the original and moved groups on one actual footprint set."""
    refs = annotate(board).refs
    mapping = {v: k for k, v in refs.items()}
    pcb = pcbnew.BOARD()
    x035_array.outline(pcb)
    x035_array.populate(
        pcb, board, refs, ac.placement(board) if sites is None else sites
    )
    result = {}
    for trial, groups in ac.TRIALS.items():
        if trial != "band":
            scan.trial_positions(
                pcb, {refs[k]: v for k, v in x035_band.group_sites(groups).items()}
            )
        result[trial] = scan.layout(pcb, mapping)
    return result


def search(folder: Path, jobs: int, *, discrete: bool = False) -> None:
    """Save every physical map, including the fixed-pin controls."""
    libs = KiCadLibraries.from_env()
    source = x035_full.capture(libs)
    folder.mkdir(parents=True, exist_ok=True)
    if discrete:
        board = x035_discrete.capture(source, libs)
        cases = [(board, x035_discrete.placement(board))]
    else:
        cases = [
            (ac.capture(source, libs, packed=packed), None) for packed in (False, True)
        ]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        tasks = {}
        for board, sites in cases:
            for trial, data in layouts(board, sites).items():
                order = data.chain.shortest()
                for label, sequence, steps, seed in (
                    ("placed", data.order, 0, 0),
                    ("ordered", order, 0, 0),
                    *((f"seed{i}", order, STEPS, i) for i in SEEDS),
                ):
                    key = f"{board.name}-{trial}-{label}"
                    tasks[key] = pool.submit(scan.estimate, data, sequence, steps, seed)
        for key, task in tasks.items():
            estimate = task.result()
            (folder / f"{key}.json").write_text(
                json.dumps(asdict(estimate), indent=2) + "\n"
            )


def score(choice: scan.Estimate) -> float:
    """Use the scan search's 2 mm penalty per chord intersection."""
    return (
        choice.serial_mm
        + choice.parallel_mm
        + choice.broadcast_mm
        + 2 * choice.crossings
    )


def replay(data: scan.Layout, choice: scan.Estimate) -> scan.Estimate:
    """Rescore a map against either set of target pads, preserving family membership."""
    if (
        choice.order != data.chain.shortest()
        or choice.signals.keys() != data.slots.keys()
    ):
        raise ValueError("unexpected scan order or pad set")
    slots = {
        slot: (choice.signals[slot], point) for slot, (_, point) in data.slots.items()
    }
    for observe in (False, True):

        def family(pins: scan.Pins, *, obs: bool = observe) -> list[str]:
            return sorted(
                net for key, (net, _) in pins.items() if key.startswith("OBS") == obs
            )

        if family(slots) != family(data.slots):
            raise ValueError("scan family mismatch")
    return scan.estimate(replace(data, slots=slots), choice.order)


def frame(choice: scan.Estimate) -> tuple[tuple[str | None, ...], tuple[str, ...]]:
    """Shift from SDO, sampling the tail before each rising edge."""
    controls = tuple(
        choice.signals[f"{stage}.{pin}"]
        for stage in choice.order[:-2]
        for pin in (15, 1, 2, 3, 4, 5, 6, 7)
    )
    observe = tuple(
        choice.signals[f"{stage}.{pin}"]
        for stage in choice.order[-2:]
        for pin in (11, 12, 13, 14, 3, 4, 5, 6)
    )
    tx = (None,) * len(observe) + tuple(
        None if "_spare" in net else net for net in reversed(controls)
    )
    return tx, observe[::-1]


def measure(pcb: pcbnew.BOARD) -> dict[str, float]:
    """Count all non-plane signal chords once, including the raw input escapes."""
    nets: dict[str, list[scan.Point]] = defaultdict(list)
    for pad in pcb.GetPads():
        name = pad.GetNetname()
        if not name or name in {"3V3", "GND", "UNREG", "5V"} or name.endswith("/3V3N"):
            continue
        point = pad.GetPosition()
        nets[name].append((point.x, point.y))
    edges = [(net, e) for net in sorted(nets) for e in scan.tree(nets[net])]
    result = {
        "signal_mm": sum(scan.length(e) for _, e in edges),
        "signal_crossings": sum(
            a != b and scan.crosses(e, f) for (a, e), (b, f) in combinations(edges, 2)
        ),
    }
    for key, suffix in (
        ("buttons", ("/btn_a", "/btn_b")),
        ("filter", ("/H1_filt",)),
        ("pwm", ("/POT_PWM",)),
    ):
        result[key + "_mm"] = sum(
            scan.length(e) for net, e in edges if net.endswith(suffix)
        )
    return result


def verify_pads(pcb: pcbnew.BOARD, mapping: dict[str, str], selected: Circuit) -> None:
    """Require every annotated site and its connected pads to survive export."""
    actual = {
        mapping[fp.GetReference()]: {
            p.GetNumber(): p.GetNetname() for p in fp.Pads() if p.GetNetname()
        }
        for fp in pcb.GetFootprints()
    }
    expected = {
        k: {p.number: p.net.name for p in v.pins if p.net}
        for k, v in selected.parts.items()
    }
    if actual != expected:
        raise ValueError("pad map differs from DSL")


def emit(
    directory: Path,
    source: Circuit,
    libs: KiCadLibraries,
    trial: str,
    choice: scan.Estimate,
) -> Path:
    """Regenerate from the DSL, then remeasure the saved chain and all pad nets."""
    moves = x035_band.group_sites(ac.TRIALS[trial])
    selected = x035_band.remap(source, libs, source.name, choice.order, choice.signals)
    path = x035_full.emit(directory, selected, ac.placement(selected) | moves)
    x035_spread.verify(path, choice)
    pcb = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    verify_pads(pcb, mapping, selected)
    tx, rx = frame(choice)
    report = {
        "moves": moves,
        "candidate": asdict(choice),
        "tx": tx,
        "rx": rx,
        "sites": len(pcb.GetFootprints()),
        "geometry": measure(pcb),
        "sha256": {
            file.name: sha256(file.read_bytes()).hexdigest()
            for file in (path, path.with_suffix(".json"), path.with_suffix(".net"))
        },
    }
    path.with_suffix(".scan.json").write_text(json.dumps(report, indent=2) + "\n")
    (directory / "x035_scan.hpp").write_text(
        x035_band.frame_header(tx, rx, "boards.ci.x035_ac_search")
    )
    return path


def verify_search(data: scan.Layout, choice: scan.Estimate) -> None:
    """Reject scores from different pad positions before choosing a shared map."""
    if replay(data, choice) != choice:
        raise ValueError("stale search result")


def compare(folder: Path, trials: tuple[str, ...]) -> None:
    """Minimize the sum over both boards so both can use one supervisor frame."""
    libs = KiCadLibraries.from_env()
    source = x035_full.capture(libs)
    boards = [ac.capture(source, libs, packed=flag) for flag in (False, True)]
    data = {b.name: layouts(b) for b in boards}
    for trial in trials:
        candidates = {}
        for board in boards:
            for seed in SEEDS:
                key = f"{board.name}-{trial}-seed{seed}"
                saved = json.loads((folder / f"{key}.json").read_text())
                saved["order"] = tuple(saved["order"])
                choice = scan.Estimate(**saved)
                pair = {
                    name: replay(positions[trial], choice)
                    for name, positions in data.items()
                }
                verify_search(data[board.name][trial], choice)
                candidates[key] = pair
        winner = min(
            candidates, key=lambda k: sum(score(m) for m in candidates[k].values())
        )
        (folder / f"{trial}-shared.json").write_text(
            json.dumps(
                {"winner": winner, "pairs": candidates}, default=asdict, indent=2
            )
            + "\n"
        )
        for board in boards:
            emit(
                folder / trial / board.name,
                board,
                libs,
                trial,
                candidates[winner][board.name],
            )
            if trial == "band":
                base = data[board.name][trial]
                emit(
                    folder / "control" / board.name,
                    board,
                    libs,
                    trial,
                    scan.estimate(base, base.order),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument(
        "--trial", choices=ac.TRIALS, help="limit board export to one trial"
    )
    parser.add_argument(
        "--discrete", action="store_true", help="rerun the all-0603 search only"
    )
    args = parser.parse_args()
    if args.discrete:
        search(args.folder, args.jobs, discrete=True)
        raise SystemExit
    if not args.replay:
        search(args.folder, args.jobs)
    compare(args.folder, (args.trial,) if args.trial else tuple(ac.TRIALS))
