"""Place and route the protected USB-C inlet on the damped X035 CI board."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import x035_copper, x035_route
from boards.ci import x035_integrated_route as integrated
from design import x035_efuse, x035_local, x035_program
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries

SITES: dict[str, Pose] = {
    "Uin": (14, 96.5, 0),
    "Cfront": (10.85, 99.7, 180),
    "Cslew": (17.4, 97.5, 0),
    "Rlimit": (17.4, 95, 0),
    "Ren": (12, 93.45, 0),
    "RenLo": (15.8, 93.45, 0),
    "Rov": (11, 91.1, 0),
    "RovLo": (15, 91.1, 0),
    "Rflt": (15.7, 88.95, 180),
    "RfltLo": (19.4, 92.4, 0),
    "Rdrive": (7.25, 86.8, 180),
    "Qflag": (11.6, 88.15, 180),
    "Qred": (6.2, 96.9, 180),
    "Dpower": (2.45, 89.2, 0),
    "Dfault": (2.45, 93.1, 0),
    "Rgreen": (2.45, 86.4, 0),
    "Rred": (2.45, 96.9, 180),
}


def placement(libs: KiCadLibraries) -> tuple[Circuit, dict[str, Pose]]:
    """Leave the cable, CC resistors, regulator, and all scan sites fixed."""
    _, sites = integrated.placement(libs)
    return x035_efuse.capture(libs), sites | SITES


def placed(directory: Path) -> Path:
    """Emit the protected placement with its verified pad map and headers."""
    board, sites = placement(KiCadLibraries.from_env())
    path = x035_program.emit(directory, board, sites, "boards.ci.x035_efuse_route")
    refs = {v: k for k, v in json.loads(path.with_suffix(".json").read_text()).items()}
    return x035_local.clear_label(path, refs["XidleSink7"])


CHANGES = Path(__file__).with_name("candidates") / "x035-efuse.txt"
_FIXED = "ea75385d5ab2e5374257af792c2b1de6ed6d1c832af98a0831d6e5415666c679"
_SIGNALS = "e7a7a81604244467200b311b9d30b23b682b103757faa7181a78f32a445dd3bc"


def legend(path: Path) -> None:
    """Align the legends with the LED centres and clear the packed references."""
    board = pcbnew.LoadBoard(str(path))
    refs = {v: k for k, v in json.loads(path.with_suffix(".json").read_text()).items()}
    mm = pcbnew.VECTOR2I_MM
    for key, x, y in (
        ("Dpower", 2.45, 91.1),
        ("Dfault", 2.45, 94.95),
        ("Rred", 2.45, 98.9),
        ("PWR/Rcc1", 9.35, 94.52),
    ):
        board.FindFootprintByReference(refs[key]).Reference().SetPosition(mm(x, y))
    for key, name in (("Dpower", "POWER"), ("Dfault", "FAULT")):
        label = pcbnew.PCB_TEXT(board)
        label.SetLayer(pcbnew.F_SilkS)
        label.SetText(name)
        label.SetTextSize(mm(0.95, 0.95))
        label.SetTextThickness(pcbnew.FromMM(0.16))
        label.SetPosition(mm(6.95, SITES[key][1]))
        board.Add(label)
    if not pcbnew.SaveBoard(str(path), board):
        raise OSError(path)
    integrated.legend(path)


def generate(directory: Path) -> Path:
    """Replay the retained signals and new inlet against the protected pad map."""
    path = placed(directory)
    x035_route.route(path, extra_returns=integrated.return_offsets())
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(integrated.signals() + CHANGES.read_text())
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    integrated.identify(path)
    legend(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
