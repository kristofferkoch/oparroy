"""Programmable successor to the frozen all-0603 route. See docs/ci-program.md."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import pcbnew

from boards.ci import scan_order, x035_ac_search
from design import x035_band, x035_discrete, x035_full
from design.bins import C0603, R0603
from design.ci_parts import Ts1187a
from design.parts_db import R27
from design.phy_frontend import Sn74lvc1g3157
from design.x035_core import X035Symbols
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries, raise_on_errors, solve

# GPIO number, package pad, net. The V003 tap assignments do not apply.
PINS = {
    "request": (10, "13", "prog_request"),
    "clock": (11, "14", "prog_clock"),
    "data": (12, "15", "prog_data"),
}


def capture(libs: KiCadLibraries) -> Circuit:
    """Reuse both gated 8:1 selectors and the resistor-protected ROM strap."""
    base = x035_discrete.selected(libs)
    board = Circuit("ac-program", X035Symbols(libs))
    for ref, part in base.parts.items():
        wiring = {p.number: p.net.name for p in part.pins if p.net}
        if ref == "SUP/U1":
            for _, pin, net in PINS.values():
                if pin in wiring:
                    raise ValueError(f"programmer conflicts with {ref}.{pin}")
                wiring[pin] = net
        board.layout_part(part, wiring)

    n = board.nets
    gnd = n["GND"]
    board.part("Xboot", Ts1187a(a=n["usb_boot"], b=gnd), note="BOOTSEL")
    board.part("Xclock", R27("27", a=n["prog_clock"], b=n["sdi_clock"]))
    board.part("Xdata", R27("27", a=n["prog_data"], b=n["swio"]))
    # High OE disconnects the request and selects ground. This inhibits
    # attach during scan reset but does not detect target brownout.
    grant = board.net("prog_grant")
    board.part(
        "Xinhibit",
        Sn74lvc1g3157(
            a=grant, b1=n["prog_request"], b2=gnd, s=n["oe_n"], vcc=n["3V3"], gnd=gnd
        ),
    )
    board.part("Xbypass", C0603("100n", a=n["3V3"], b=gnd))
    board.part("Xidle", R0603("10k", a=n["prog_request"], b=gnd))
    board.part("Xenable", R0603("1k", a=grant, b=n["sdi_enable"]))
    for tile in range(8):
        board.part(f"Xbleed{tile}", R0603("10k", a=n[f"T{tile}_sdi_clock"], b=gnd))
    return board


def placement(board: Circuit) -> dict[str, Pose]:
    """Keep the local recovery rows accessible on both banks."""
    sites = x035_discrete.placement(board)
    sites.update(
        {
            "Xboot": (83, 76, 180),
            "Xclock": (56.5, 82.5, 90),
            "Xdata": (56.5, 86, 90),
            "Xinhibit": (82, 92, 0),
            "Xbypass": (85, 92, 90),
            "Xidle": (79, 92, 90),
            "Xenable": (83, 98, 0),
        }
    )
    for tile in range(8):
        x, y, rot = sites[f"T{tile}/TP3"]
        sites[f"Xbleed{tile}"] = (
            x + (1.5 if rot else -1.5),
            y + (2.2 if not rot else -2.2),
            (rot + 180) % 360,
        )
    return sites


def placement_board(directory: Path) -> Path:
    """Export placement, point-to-point netlist and firmware wiring together."""
    board = capture(KiCadLibraries.from_env())
    return emit(directory, board, placement(board), "design.x035_program")


def emit(directory: Path, board: Circuit, sites: dict[str, Pose], module: str) -> Path:
    """Read the frame back from the placed scan chain for either population."""
    from boards.ci.x035_discrete_route import markings  # noqa: PLC0415

    raise_on_errors(solve(board).issues)
    path = x035_full.emit(directory, board, sites)
    pcb = pcbnew.LoadBoard(str(path))
    mapping = json.loads(path.with_suffix(".json").read_text())
    x035_ac_search.verify_pads(pcb, mapping, board)
    data = scan_order.layout(pcb, mapping)
    choice = scan_order.estimate(data, data.order)
    tx, rx = x035_ac_search.frame(choice)
    path.with_suffix(".scan.json").write_text(
        json.dumps({**asdict(choice), "tx": tx, "rx": rx}, indent=2) + "\n"
    )
    (directory / "x035_scan.hpp").write_text(x035_band.frame_header(tx, rx, module))
    header = ["#pragma once", "namespace x035_program {"]
    for name, (gpio, _, _) in PINS.items():
        header.append(f"inline constexpr unsigned {name} = {gpio}U;")
    header.append("}  // namespace x035_program")
    (directory / "x035_program.hpp").write_text("\n".join(header) + "\n")
    markings(pcb)
    label = pcbnew.PCB_TEXT(pcb)
    label.SetLayer(pcbnew.F_SilkS)
    label.SetText("BOOTSEL")
    label.SetTextSize(pcbnew.VECTOR2I_MM(1, 1))
    label.SetTextThickness(pcbnew.FromMM(0.16))
    label.SetPosition(pcbnew.VECTOR2I_MM(83, 80.3))
    pcb.Add(label)
    if not pcbnew.SaveBoard(str(path), pcb):
        raise OSError(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    placement_board(parser.parse_args().directory)
