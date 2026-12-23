"""Replay distributed AUX/OBS placement experiments on an X035 CI sketch."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import pcbnew

from boards.ci import scan_order
from design import x035_array, x035_full
from design.x035_core import X035Symbols
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries, annotate

_STAGES = ("AUX0", "AUX1", "AUX2", "OBS0", "OBS1")
_PULLS = (
    (
        "SUP_BRK_A",
        "SUP_BRK_B",
        "SUP_SHG_A",
        "SUP_SHG_B",
        "SUP_SHV_A",
        "SUP_SHV_B",
        "SWIO_A0",
        "SWIO_A1",
    ),
    ("SWIO_A2", "WD_DEFEAT", "POT_SEL1", "POT_SEL3"),
    ("POT_SEL5", "POT_SEL7"),
    (),
    (),
)
# Centre x/y and quarter-turn sign. All positions are mm on the front.
_GROUPS = {
    "prior": ((54, 102, 1), (169, 58, 1), (70, 156, -1), (114, 56, -1), (116, 160, -1)),
    "band": ((45, 104, 1), (163, 74, 1), (73, 108, -1), (132, 70, -1), (132, 110, 1)),
    "wide": ((42, 104, 1), (169, 61, 1), (72, 119, -1), (175, 91, -1), (77, 102, 1)),
}


def moves(trial: str) -> dict[str, Pose]:
    """Rotate each bypass with its VCC pad and bank the associated pulls."""
    result: dict[str, Pose] = {}
    for name, pulls, (x, y, s) in zip(_STAGES, _PULLS, _GROUPS[trial], strict=True):
        group = f"PLANE/{name}"
        result[f"{group}/U1"] = (x, y, 90 * s)
        result[f"{group}/C1"] = (x - s * 4.445, y - s * 5.75, 90 * s)
        for index, signal in enumerate(pulls):
            row, col = divmod(index, 4)
            result[f"PLANE/R_{signal}"] = (
                x + s * (2.5 * col - 3.75),
                y + s * (5.8 + 3.8 * row),
                -90 * s,
            )
    return result


def remap(
    source: Circuit, libs: KiCadLibraries, trial: str, candidate: scan_order.Estimate
) -> Circuit:
    """Keep the fixture and all non-scan connections in the physical DSL."""
    result = Circuit(f"x035-scan-{trial}", X035Symbols(libs))
    links = (
        "sdo",
        *(f"PLANE/chain_{stage.lower()}" for stage in candidate.order[:-1]),
        "sdi",
    )
    changes: dict[str, dict[str, str]] = {}
    for i, stage in enumerate(candidate.order):
        serial_in = "10" if stage.startswith("OBS") else "14"
        changes[f"PLANE/{stage}/U1"] = {serial_in: links[i], "9": links[i + 1]}
    for slot, net in candidate.signals.items():
        stage, number = slot.split(".")
        changes[f"PLANE/{stage}/U1"][number] = net
    for name, part in source.parts.items():
        pins = {p.number: p.net.name for p in part.pins if p.net}
        result.layout_part(part, pins | changes.get(name, {}))
    return result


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
    source = x035_full.capture(libs)
    refs = annotate(source).refs
    mapping = {r: k for k, r in refs.items()}
    sites = x035_full.placement()
    board = pcbnew.BOARD()
    x035_array.outline(board)
    x035_array.populate(board, source, refs, sites)
    positions = moves(trial)
    scan_order.trial_positions(board, {refs[k]: v for k, v in positions.items()})
    data = scan_order.layout(board, mapping)
    choice = scan_order.estimate(data, data.chain.shortest(), steps, seed)
    path = x035_full.emit(
        directory, remap(source, libs, trial, choice), sites | positions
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
    parser.add_argument("trial", choices=_GROUPS)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    generate(args.directory, args.trial, args.seed)
