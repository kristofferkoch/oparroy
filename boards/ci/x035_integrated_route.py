"""Front-side TPS22919 and damped scan candidate."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from boards.ci import (
    x035_copper,
    x035_damp_route,
    x035_discrete_route,
    x035_local_route,
    x035_program_route,
    x035_route,
)
from design import x035_damp, x035_local, x035_program, x035_tps
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries


def placement(libs: KiCadLibraries) -> tuple[Circuit, dict[str, Pose]]:
    """Retain the approved damping sites and the physical scan order."""
    base = x035_damp.capture(libs)
    sites = x035_damp.placement(base, x035_damp_route.SITES)
    board = x035_tps.switched(libs, base, "ac-integrated", sites=sites)
    return board, sites


def placed(directory: Path) -> Path:
    """Emit the paired layout, netlist and scan headers before routing."""
    board, sites = placement(KiCadLibraries.from_env())
    path = x035_program.emit(directory, board, sites, "boards.ci.x035_integrated_route")
    return x035_local.clear_label(path, "R334")


CHANGES = Path(__file__).with_name("candidates") / "x035-integrated.txt"
_FIXED = "2c90b4ddb3a19ff885352b8d2f37dbddb61ddf0349e5b16d8cc8a74babc253bf"
_SIGNALS = "32c177ac768f8d3f34553459ee9badfb8ad4579cfde748aed1d2fe442bfd390a"


def signals() -> str:
    """Replace each active-low gate route in place to preserve copper UUID order."""
    base = x035_discrete_route.overlay(
        x035_program_route.CHANGES, x035_local_route.CHANGES, x035_damp_route.CHANGES
    )
    routes = {
        block.splitlines()[0].replace("/PWR", "/POWER_ON"): block
        for block in base.split("@ ")[1:]
    }
    for block in CHANGES.read_text().split("@ ")[1:]:
        routes[block.splitlines()[0]] = block
    return "".join("@ " + block for block in routes.values())


def generate(directory: Path) -> Path:
    """Route the default-off board with the front-side damping network."""
    path = placed(directory)
    x035_route.route(path)
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(signals())
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
