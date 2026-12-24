"""Replay the programmable CI board with the matching scan and GPIO headers."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from boards.ci import x035_copper, x035_discrete_route, x035_route
from design import x035_program

_CHANGES = Path(__file__).with_name("candidates") / "x035-program.txt"
_FIXED = "a2c2a9236d3a10d5f1defc1268b9c0c1b4ac631842fc8435f174bb827812d409"
_SIGNALS = "d4b12d6aecfc580acd702c37ac1b182c704b6382c373db1ffd69a1db331feb1d"


def generate(directory: Path) -> Path:
    """Check both snapshots against the DSL before filling and stitching."""
    path = x035_program.placement_board(directory)
    x035_route.route(path)
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(x035_discrete_route.overlay(_CHANGES))
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
