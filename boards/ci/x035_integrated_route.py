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

# Reuse stitching capacitors without changing the load at USB attach.
# Each entry specifies a front pose and the two plane escapes, in mm.
_RETURNS: dict[str, tuple[Pose, tuple[int, int], tuple[int, int]]] = {
    "ViaC29": ((85, 26.6, 0), (0, 1), (1, 0)),
    "ViaC33": ((138.7, 25.8, 0), (-1, 0), (1, 0)),
    "ViaC34": ((224.4, 128.2, 0), (0, 1), (0, 1)),
    "ViaC37": ((98.2, 153.3, 0), (0, 1), (0, 1)),
}


def placement(libs: KiCadLibraries) -> tuple[Circuit, dict[str, Pose]]:
    """Retain the approved damping sites and the physical scan order."""
    base = x035_damp.capture(libs)
    sites = x035_damp.placement(base, x035_damp_route.SITES)
    board = x035_tps.switched(libs, base, "ac-integrated", sites=sites)
    sites.update({ref: pose for ref, (pose, _, _) in _RETURNS.items()})
    return board, sites


def placed(directory: Path) -> Path:
    """Emit the paired layout, netlist and scan headers before routing."""
    board, sites = placement(KiCadLibraries.from_env())
    path = x035_program.emit(directory, board, sites, "boards.ci.x035_integrated_route")
    return x035_local.clear_label(path, "R334")


CHANGES = Path(__file__).with_name("candidates") / "x035-integrated.txt"
_FIXED = "ef126d3cd9c8dc703f6083fee217567b972ce78796dedf8ea0f433797f903258"
_SIGNALS = "99ed8c2c9e99c0bc53661b4d4dc8d6758e7f431d626ae264a50102a66e65705d"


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
    x035_route.route(
        path,
        extra_returns={ref: (power, gnd) for ref, (_, power, gnd) in _RETURNS.items()},
    )
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(signals())
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
