"""Replay the front-side scan damping trial on the local reset board."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from boards.ci import (
    x035_copper,
    x035_discrete_route,
    x035_local_route,
    x035_program_route,
    x035_route,
)
from design import x035_damp
from design.x035_tile import Pose

CHANGES = Path(__file__).with_name("candidates") / "x035-damp.txt"
SITES: dict[str, Pose] = {
    "Y0": (59.6, 100.475, 270),
    "Y1": (98.175, 95.3, 180),
    "Y2": (107.6, 88.075, 90),
    "Y3": (114.65, 89.375, 90),
    "Y4": (116.725, 91.75, 0),
    "Y5": (62.275, 99.45, 0),
    "Y6": (106.65, 106.025, 270),
    "Y7": (107.975, 94.35, 180),
    "Y8": (111.925, 94.4, 0),
    "Y9": (111.25, 101.675, 270),
}
_FIXED = "b0e32a96b7ce813535fe8c4df47c12859de9393924645d0446c8b6ea764a793a"
_SIGNALS = "a234205035224a029d832bb3932bd82e18c3642de7c1c5e10707053fbc0b4174"


def generate(directory: Path) -> Path:
    """Check both snapshots against the DSL before filling and stitching."""
    path = x035_damp.placement_board(directory, SITES)
    x035_route.route(path)
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(
            x035_discrete_route.overlay(
                x035_program_route.CHANGES, x035_local_route.CHANGES, CHANGES
            )
        )
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
