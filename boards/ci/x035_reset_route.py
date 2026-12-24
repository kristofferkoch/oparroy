"""Replay the octal reset trial on the programmable board."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from boards.ci import x035_copper, x035_discrete_route, x035_program_route, x035_route
from design import x035_reset

CHANGES = Path(__file__).with_name("candidates") / "x035-reset.txt"
_FIXED = "d65204365b60214897a1253982273946900c8ea5ed79a9edc1bf218b41cb6a5c"
_SIGNALS = "a3f7142018f059be424036a52c4ce2f17882a6e79ed81ac499a245473a2bc27e"


def generate(directory: Path) -> Path:
    """Check both snapshots against the DSL before filling and stitching."""
    path = x035_reset.placement_board(directory)
    x035_route.route(path)
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(
            x035_discrete_route.overlay(x035_program_route.CHANGES, CHANGES)
        )
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
