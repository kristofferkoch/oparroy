"""Replay the local NFET reset trial on the programmable board."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import x035_copper, x035_discrete_route, x035_program_route, x035_route
from design import x035_local

CHANGES = Path(__file__).with_name("candidates") / "x035-local.txt"
_FIXED = "80e177ad6dd4ff4e377aa90b129ee1c8f96bca5a90427e5b2d821a9f4cb1755c"
_RETURNS = "e929e06d44bb5e11802207e53ed38d28a94fa36c7581eecfcf04229faa10bd80"
_SIGNALS = "e23bb1c6158924995529bdcf4f58265ef9bf7bf8e04b0af9f021f91c078b0b3c"


def generate(directory: Path, *, returns: bool = False) -> Path:
    """Check both snapshots against the DSL before filling and stitching."""
    path = x035_local.placement_board(directory, returns=returns)
    extra = (
        {key: (a, b) for key, (_, a, b) in x035_local.RETURNS.items()}
        if returns
        else None
    )
    x035_route.route(path, extra_returns=extra)
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(
            x035_discrete_route.overlay(x035_program_route.CHANGES, CHANGES)
        )
        x035_copper.replay(
            path, snapshot, _RETURNS if returns else _FIXED, _SIGNALS, outer_ground=True
        )
    if returns:
        # The extra capacitor moves Q20's label into the control's R338 field.
        board = pcbnew.LoadBoard(str(path))
        board.FindFootprintByReference("R338").Reference().SetPosition(
            pcbnew.VECTOR2I_MM(188.5, 9.2)
        )
        if not pcbnew.SaveBoard(str(path), board):
            raise OSError(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--returns",
        action="store_true",
        help="fit the front-side reset transfer capacitors",
    )
    args = parser.parse_args()
    generate(args.directory, returns=args.returns)
