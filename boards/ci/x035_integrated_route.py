"""Front-side TPS22919 and damped scan candidate."""

from __future__ import annotations

import argparse
import json
import re
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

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


def _identity(board: pcbnew.BOARD) -> None:
    """Use the clear strip between the stitch rows and the T3 scan trace."""
    mm = pcbnew.VECTOR2I_MM
    silk = [item for item in board.GetDrawings() if item.GetLayer() == pcbnew.F_SilkS]
    labels = {
        item.GetText(): item for item in silk if isinstance(item, pcbnew.PCB_TEXT)
    }
    name = labels["oparroy CI board"]
    name.SetLayer(pcbnew.F_Cu)
    name.SetPosition(mm(186.5, 91))
    name.SetTextSize(mm(3.15, 3.15))
    name.SetTextThickness(pcbnew.FromMM(0.48))
    labels["v1"].SetPosition(mm(168.5, 99.5))
    labels["S/N"].SetPosition(mm(174.4, 99.5))
    (serial,) = [
        item
        for item in silk
        if isinstance(item, pcbnew.PCB_SHAPE)
        and item.GetShape() == pcbnew.SHAPE_T_RECT
        and item.IsSolidFill()
    ]
    serial.SetStart(mm(178.5, 96.5))
    serial.SetEnd(mm(206.5, 102.5))

    def add(item: pcbnew.BOARD_ITEM, key: str) -> None:
        item.SetUuid(
            pcbnew.KIID(
                str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL, f"https://oparroy.koch.no/ci/legend/{key}"
                    )
                )
            )
        )
        board.Add(item)

    def rectangle(
        layer: int, key: str, start: tuple[float, float], end: tuple[float, float]
    ) -> None:
        box = pcbnew.PCB_SHAPE(board)
        box.SetLayer(layer)
        box.SetShape(pcbnew.SHAPE_T_RECT)
        box.SetWidth(pcbnew.FromMM(0.15))
        box.SetFilled(True)  # noqa: FBT003
        box.SetStart(mm(*start))
        box.SetEnd(mm(*end))
        add(box, key)

    # Keep the front ground pour outside the shared mask opening, including
    # counters and spaces. Leave the solid inner reference intact.
    keep = pcbnew.ZONE(board)
    keep.SetLayer(pcbnew.F_Cu)
    keep.SetZoneName("Name window")
    keep.SetIsRuleArea(True)  # noqa: FBT003
    keep.SetDoNotAllowZoneFills(True)  # noqa: FBT003
    keep.SetDoNotAllowTracks(False)  # noqa: FBT003
    keep.SetDoNotAllowVias(True)  # noqa: FBT003
    for x, y in ((165, 87.25), (208, 87.25), (208, 94.75), (165, 94.75)):
        keep.AppendCorner(mm(x, y), -1)
    add(keep, "clearance")
    rectangle(pcbnew.F_Mask, "opening", (165.5, 87.8), (207.5, 94.2))
    rectangle(pcbnew.F_SilkS, "patch", (175.5, 105.5), (197.5, 110.5))
    caption = pcbnew.PCB_TEXT(board)
    caption.SetLayer(pcbnew.F_SilkS)
    caption.SetText("scratch and sniff")
    caption.SetTextSize(mm(1.25, 1.25))
    caption.SetTextThickness(pcbnew.FromMM(0.2))
    caption.SetPosition(mm(186.5, 113))
    add(caption, "caption")


def identify(path: Path) -> None:
    """Refill the existing ground around the unmasked copper letters."""
    board = pcbnew.LoadBoard(str(path))
    _identity(board)
    board.BuildConnectivity()
    if not pcbnew.ZONE_FILLER(board).Fill(board.Zones()):
        raise ValueError("name window refill failed")
    if not pcbnew.SaveBoard(str(path), board):
        raise OSError(path)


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


def return_offsets() -> dict[str, tuple[tuple[int, int], tuple[int, int]]]:
    """Share the four moved bypass escapes with the protected inlet."""
    return {ref: (power, gnd) for ref, (_, power, gnd) in _RETURNS.items()}


def generate(directory: Path) -> Path:
    """Route the default-off board with the front-side damping network."""
    path = placed(directory)
    x035_route.route(
        path,
        extra_returns=return_offsets(),
    )
    with TemporaryDirectory() as folder:
        snapshot = Path(folder) / "signals.txt"
        snapshot.write_text(signals())
        x035_copper.replay(path, snapshot, _FIXED, _SIGNALS, outer_ground=True)
    identify(path)
    legend(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    generate(parser.parse_args().directory)
