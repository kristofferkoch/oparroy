"""Local open-drain CI resets using the existing button switch parts."""

from pathlib import Path

import pcbnew

from design import x035_program, x035_reset
from design.bins import C0603, R0603
from design.ci_instrumentation import ButtonFet
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries

CHANNELS = (
    ("T0", 5, 0),
    ("AUX2", 4, 1),
    ("AUX2", 3, 2),
    ("T4", 3, 3),
    ("T4", 2, 4),
    ("T6", 7, 5),
    ("T6", 5, 6),
    ("AUX2", 6, 7),
)
_SITES: tuple[tuple[Pose, Pose], ...] = (
    ((28.5, 25.5, 270), (28.5, 22.75, 180)),
    ((84, 14, 270), (84, 11.25, 180)),
    ((138.5, 23, 270), (138.5, 20.25, 180)),
    ((195.5, 14, 270), (195.5, 11.25, 180)),
    ((211.5, 154.5, 90), (211.5, 157.25, 0)),
    ((165.5, 151.5, 180), (168.25, 151.5, 90)),
    ((101.5, 154.5, 90), (101.5, 157.25, 0)),
    ((55.5, 151.5, 180), (58.25, 151.5, 90)),
)


# Front-side centre and orientation, then 3V3 and GND escapes in mm.
RETURNS: dict[str, tuple[Pose, tuple[int, int], tuple[int, int]]] = {
    "Zreturn00": ((104.0, 152.5, 90), (1, 0), (1, 0)),
    "Zreturn01": ((138.7, 25.8, 0), (-1, 0), (1, 0)),
    "Zreturn02": ((214.0, 152.1, 90), (1, 0), (1, 0)),
    "Zreturn03": ((26.3, 29.0, 90), (0, 1), (0, -1)),
    "Zreturn04": ((224.4, 128.2, 0), (0, 1), (0, 1)),
    "Zreturn05": ((120.5, 37.4, 90), (-1, 0), (-1, 0)),
    "Zreturn06": ((107.6, 55.5, 0), (-1, 0), (1, 0)),
    "Zreturn07": ((86.5, 13.1, 90), (1, 0), (1, 0)),
    "Zreturn08": ((120.1, 139.4, 90), (-1, 0), (0, -1)),
    "Zreturn09": ((122.1, 32.7, 90), (0, 1), (0, -1)),
    "Zreturn10": ((199.8, 14.3, 0), (0, -1), (0, -1)),
    "Zreturn11": ((136.4, 29.8, 90), (-1, 0), (-1, 0)),
    "Zreturn12": ((111.3, 54.3, 90), (-1, 0), (-1, 0)),
    "Zreturn13": ((36.0, 31.5, 0), (0, -1), (0, -1)),
    "Zreturn14": ((124.8, 125.4, 0), (0, -1), (0, -1)),
    "Zreturn15": ((228.6, 133.0, 90), (0, 1), (0, -1)),
    "Zreturn16": ((108.3, 121.1, 90), (-1, 0), (-1, 0)),
    "Zreturn17": ((80.0, 27.5, 0), (-1, 0), (1, 0)),
}


def capture(libs: KiCadLibraries, *, returns: bool = False) -> Circuit:
    """Release PC3 when OE floats the gate or the scan output goes low."""
    board = x035_reset.controls(libs, "ac-returns" if returns else "ac-local", CHANNELS)
    gnd = board.nets["GND"]
    for i in range(8):
        gate = board.nets[f"T{i}/RESET_ASSERT"]
        board.part(f"Xreset{i}", ButtonFet(g=gate, s=gnd, d=board.nets[f"T{i}_reset"]))
        board.part(f"Xpull{i}", R0603("47k", a=gate, b=gnd))
    if returns:
        for key in RETURNS:
            board.part(key, C0603("100n", a=board.nets["3V3"], b=gnd))
    return board


def placement(board: Circuit) -> dict[str, Pose]:
    """Keep the PC3 stubs near the existing recovery contacts."""
    sites = x035_program.placement(board)
    for i, (fet, pull) in enumerate(_SITES):
        sites[f"Xreset{i}"] = fet
        sites[f"Xpull{i}"] = pull
    sites.update(
        {key: pose for key, (pose, _, _) in RETURNS.items() if key in board.parts}
    )
    return sites


def placement_board(directory: Path, *, returns: bool = False) -> Path:
    """Emit the local variant with its own scan indices."""
    board = capture(KiCadLibraries.from_env(), returns=returns)
    return emit(directory, board, placement(board), "boards.ci.x035_local_route")


def emit(directory: Path, board: Circuit, sites: dict[str, Pose], module: str) -> Path:
    """Keep the local reset pull-down label clear on each scan variant."""
    path = x035_program.emit(directory, board, sites, module)
    # Clear the serial-number field above the top-right gate pull-down.
    pcb = pcbnew.LoadBoard(str(path))
    pcb.FindFootprintByReference("R338").Reference().SetPosition(
        pcbnew.VECTOR2I_MM(191.5, 9.2)
    )
    if not pcbnew.SaveBoard(str(path), pcb):
        raise OSError(path)
    return path
