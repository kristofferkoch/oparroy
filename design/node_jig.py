"""Compare the saved V003 board with the three-probe programming fixture."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import pcbnew

BOARD = Path(__file__).resolve().parents[1] / "boards/node/oparroy-node.kicad_pcb"
# docs/node-layout.md#placement
_CONTACTS = (("TP1", "swio"), ("TP2", "3V3"), ("TP3", "GND"))
_PITCH = 2.54
_SIDE = 1.5


def review(board: pcbnew.BOARD) -> dict[str, object]:
    """Measure pad centres in front view. Accept any rigid rotation of the strip."""
    issues = []
    centres = []
    for ref, net in _CONTACTS:
        parts = [fp for fp in board.GetFootprints() if fp.GetReference() == ref]
        if len(parts) != 1 or len(list(parts[0].Pads())) != 1:
            raise ValueError(f"expected exactly one single-pad {ref}")
        pad = next(iter(parts[0].Pads()))
        if pad.GetNumber() != "1" or pad.GetNetname() != net:
            issues.append(f"{ref}.1 must carry {net}")
        if (
            pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD
            or pad.GetShape() != pcbnew.PAD_SHAPE_RECT
            or pcbnew.ToMM(pad.GetSize()) != (_SIDE, _SIDE)
            or not pad.IsOnLayer(pcbnew.F_Cu)
            or not pad.IsOnLayer(pcbnew.F_Mask)
            or pad.IsOnLayer(pcbnew.F_Paste)
        ):
            issues.append(
                f"{ref} needs a front 1.5 mm square with mask opening and no paste"
            )
        centres.append(pcbnew.ToMM(pad.GetPosition()))
    # Extrapolate the first step to catch a bent or reversed second step.
    for origin, step, actual in zip(*centres, strict=True):
        if not math.isclose(actual - step, step - origin, abs_tol=0.000002):
            issues.append("TP2 must be the midpoint of TP1 and TP3")
            break
    for index, (ref, _) in enumerate(_CONTACTS[1:], start=1):
        if not math.isclose(
            math.dist(centres[index - 1], centres[index]), _PITCH, abs_tol=0.000002
        ):
            issues.append(f"{ref} must be 2.54 mm from the preceding probe")
    return {
        "fixture_mm": {net: (i * _PITCH, 0.0) for i, (_, net) in enumerate(_CONTACTS)},
        "board_mm": dict(zip((ref for ref, _ in _CONTACTS), centres, strict=True)),
        "issues": issues,
    }


def main() -> int:
    """Print nominal probe coordinates and measured board centres."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", nargs="?", type=Path, default=BOARD)
    args = parser.parse_args()
    result = review(pcbnew.LoadBoard(str(args.board)))
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return int(bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
