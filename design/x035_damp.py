"""Source and four-way branch damping on the local reset layout."""

from pathlib import Path

from design import x035_local, x035_program
from design.bins import R0603
from design.parts_db import R68
from design.x035_core import X035Symbols
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries

# Physical forks in docs/scan-dvi.md#branch-damping-on-the-local-reset-board.
_ARMS = (
    ("AUX0", "AUX2", "T0", "T7"),
    ("T1",),
    ("AUX1", "OBS0", "T2", "T3"),
    ("OBS1", "T4", "T5", "T6"),
)
_TREES = ("srclk", "commit")


def capture(libs: KiCadLibraries) -> Circuit:
    """Keep all thirteen stages on the same arms for both scan trees."""
    base = x035_local.capture(libs)
    board = Circuit("ac-damp", X035Symbols(libs))
    ends = {
        f"PLANE/{stage}/U1": str(i) for i, arm in enumerate(_ARMS, 1) for stage in arm
    }
    ends["SUP/U1"] = "src"
    for ref, part in base.parts.items():
        wiring = {p.number: p.net.name for p in part.pins if p.net}
        for pin, net in wiring.items():
            if net in _TREES:
                wiring[pin] = f"{net}_{ends[ref]}"
        board.layout_part(part, wiring)

    for index, net in enumerate(_TREES):
        offset = index * (1 + len(_ARMS))
        trunk = board.net(net)
        board.part(f"Y{offset}", R0603("33", a=board.nets[f"{net}_src"], b=trunk))
        for i in range(1, 1 + len(_ARMS)):
            arm = board.nets[f"{net}_{i}"]
            board.part(f"Y{offset + i}", R68("68", a=trunk, b=arm))
    return board


def placement(board: Circuit, sites: dict[str, Pose]) -> dict[str, Pose]:
    """Add Y0-Y4 (clock) and Y5-Y9 (commit) to the local placement."""
    return {**x035_local.placement(board), **sites}


def placement_board(directory: Path, sites: dict[str, Pose]) -> Path:
    """Emit the placement, netlist and scan map for the damping trial."""
    board = capture(KiCadLibraries.from_env())
    path = x035_program.emit(
        directory, board, placement(board, sites), "boards.ci.x035_damp_route"
    )
    return x035_local.clear_label(path)
