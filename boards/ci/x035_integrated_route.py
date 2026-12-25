"""Front-side TPS22919 and damped scan candidate."""

from __future__ import annotations

import argparse
import json
import re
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
_FIXED = "acec7831cbe1b04cf23c3799d42a1c6800e3b623ff4b50a9abd7d38f13b2461b"
_SIGNALS = "5947ce311acf28522e9bf41758f4b97d193c8663533ab81f5fb24db0f6a1df5f"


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


def _graphic(match: re.Match[str]) -> str:
    """Edit only front graphic primitives in KiCad's local footprint coordinates."""
    shape = match[0]
    if '(layer "F.SilkS")' not in shape:
        return shape
    shape = shape.replace("(width 0.12)", "(width 0.15)")
    # Keep the SOT-363 pin-one tip fixed. Pull its base away from the bypass.
    if "(xy -1.18 -1.09)" in shape:
        return shape.replace(" -1.28)", " -1.2)")
    # Widen the square test-point frame without moving its 1.5 mm pad.
    if re.search(r"\(start -?0\.95 -?0\.95\)", shape):
        return shape.replace("0.95", "0.99")
    # Stop the RK09K body outline short of its two mounting slots.
    return shape.replace("(end 4.817 ", "(end 4.75 ").replace(
        "(start 9.184 ", "(start 9.25 "
    )


def legend(path: Path) -> None:
    """Keep the plotted board and its private library copies in sync."""
    drawing = re.compile(r"(?ms)^(\t+)\(fp_(?:line|poly)\n.*?^\1\)")
    for file in (path, *(path.parent / "footprints").glob("*/*.kicad_mod")):
        text = drawing.sub(_graphic, file.read_text())
        if file == path:
            text = text.replace(
                '(gr_text "BOOTSEL"\n\t\t(at 83 80.3 0)',
                '(gr_text "BOOTSEL"\n\t\t(at 83 80.15 0)',
            )
        file.write_text(text)
    project = path.with_suffix(".kicad_pro")
    settings = json.loads(project.read_text())
    rules = settings["board"]["design_settings"]["rules"]
    rules["min_silk_clearance"] = max(rules.get("min_silk_clearance", 0), 0.15)
    project.write_text(json.dumps(settings, indent=2) + "\n")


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
    legend(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
