"""Generate the all-0603 AC routing candidate and its matching supervisor frame."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import scan_order, x035_ac_search, x035_copper, x035_route
from design import x035_band, x035_full
from design import x035_discrete as design
from oparroy.dsl import KiCadLibraries

ROUTES = Path(__file__).with_name("candidates") / "x035-discrete.txt"
_FIXED = "f89434d020eb1119fd6aa7b0ac9fd3e625c772eba9a072b22eec9da475b24bbb"
_SIGNALS = "e390e98acb111ca39f2983bb6ce305d6b30cf60f67526aff712f863d23167a12"


def markings(board: pcbnew.BOARD) -> None:
    """Reserve the upper front strip between the stitch row and components."""
    mm = pcbnew.VECTOR2I_MM
    for text, x, height in (
        ("oparroy CI board", 163, 2.4),
        ("v1", 183, 2),
        ("S/N", 190, 1.5),
    ):
        label = pcbnew.PCB_TEXT(board)
        label.SetLayer(pcbnew.F_SilkS)
        label.SetText(text)
        label.SetTextSize(mm(height, height))
        label.SetTextThickness(pcbnew.FromMM(0.28))
        label.SetPosition(mm(x, 6.25))
        board.Add(label)
    panel = pcbnew.PCB_SHAPE(board)
    panel.SetLayer(pcbnew.F_SilkS)
    panel.SetShape(pcbnew.SHAPE_T_RECT)
    panel.SetWidth(pcbnew.FromMM(0.15))
    panel.SetFilled(True)  # noqa: FBT003
    panel.SetStart(mm(194, 3.25))
    panel.SetEnd(mm(222, 9.25))
    board.Add(panel)


def fixed(directory: Path) -> Path:
    """Read the actual pad map before writing firmware indices and power copper."""
    board = design.selected(KiCadLibraries.from_env())
    path = x035_full.emit(directory, board, design.placement(board))
    pcb = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    x035_ac_search.verify_pads(pcb, mapping, board)
    data = scan_order.layout(pcb, mapping)
    choice = scan_order.estimate(data, data.order)
    tx, rx = x035_ac_search.frame(choice)
    path.with_suffix(".scan.json").write_text(
        json.dumps({**asdict(choice), "tx": tx, "rx": rx}, indent=2) + "\n"
    )
    (directory / "x035_scan.hpp").write_text(
        x035_band.frame_header(tx, rx, "boards.ci.x035_discrete_route")
    )
    markings(pcb)
    if not pcbnew.SaveBoard(str(path), pcb):
        raise OSError(path)
    x035_route.route(path)
    return path


_REVERSE = ROUTES.with_name("x035-reverse.txt")
_REVERSE_SIGNALS = "b856d92ecd79bc58682b417c2cd2dd5447b942bfb6fd2a4b836e241657b4b98b"


def overlay(changes: Path, *revisions: Path) -> str:
    """Overlay whole nets on the control so unchanged tracks have one source."""

    def blocks(path: Path) -> dict[str, str]:
        return {
            block.splitlines()[0]: block for block in path.read_text().split("@ ")[1:]
        }

    signals = blocks(ROUTES)
    for path in (changes, *revisions):
        signals.update(blocks(path))
    return "".join("@ " + block for block in signals.values())


def reverse_signals() -> str:
    """Keep the reverse-clock comparison separate from the control."""
    return overlay(_REVERSE)


def complete(
    path: Path, *, outer_ground: bool = True, reverse_clock: bool = False
) -> None:
    """Apply only the signal routes for this assembly and scan assignment."""
    if reverse_clock:
        with TemporaryDirectory() as folder:
            snapshot = Path(folder) / "signals.txt"
            snapshot.write_text(reverse_signals())
            x035_copper.replay(
                path, snapshot, _FIXED, _REVERSE_SIGNALS, outer_ground=outer_ground
            )
    else:
        x035_copper.replay(path, ROUTES, _FIXED, _SIGNALS, outer_ground=outer_ground)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--stage", choices=("fixed", "signals", "stitched"), default="stitched"
    )
    parser.add_argument(
        "--reverse-clock",
        action="store_true",
        help="trial SRCLK from the SDI end back to SDO",
    )
    args = parser.parse_args()
    path = fixed(args.directory)
    if args.stage != "fixed":
        complete(
            path,
            outer_ground=args.stage == "stitched",
            reverse_clock=args.reverse_clock,
        )
