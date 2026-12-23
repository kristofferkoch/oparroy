"""Emit the T0 jumper and probe schedule from the physical CI board.

Run python -m design.ci_jumpers inside the project environment.
See docs/t0-layout.md#jumper-fixture for assembly and reset behavior.
"""

import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from design.scan_plane import TILE_BITS
from oparroy.dsl import Board, Point, parse_board

_BOARD = Path(__file__).parents[1] / "boards/ci/oparroy-ci.kicad_pcb"


@dataclass(frozen=True)
class Contact:
    """One front-side attachment in board coordinates, millimetres."""

    role: str
    pin: str
    net: str | None
    at: Point


# Both cable ends land on this board. The returns flank each data wire.
# PC1 deliberately has a bare MCU lead with no routed net.
_CONTACTS = (
    ("T0 A out", "FI1/SWAB", "4", "T0/TX_A#a"),
    ("T1 A in", "FI1/SWAB", "3", "SEG1_A"),
    ("A return", "FI1/SWAB", "2", "GND"),
    ("T0 B in", "FI1/SWBB", "4", "T0/RX_B#a"),
    ("T1 B out", "FI1/SWBB", "3", "SEG1_B"),
    ("B return", "FI1/SWBB", "2", "GND"),
    ("RX_A", "PHY1/Rar", "2", "T0/opa_p"),
    ("RX_B", "PHY1/Rbr", "2", "T0/opa_p_b"),
    ("TX_A driver", "PHY1/SW1", "1", "T0/txa_drv"),
    ("TX_B driver", "PHY1/Rbt", "1", "T0/txb_drv"),
    ("PC1", "U1", "11", None),
    ("PC7", "TP4", "1", "T0/pc7"),
    ("watchdog", "PHY1/Rsel", "1", "T0/sel"),
    ("switched supply", "TP2", "1", "T0/3V3N"),
    ("ground", "TP3", "1", "GND"),
)


def contacts(board: Board, mapping: dict[str, str]) -> list[Contact]:
    """Resolve capture paths and require each intended net and mask opening."""
    parts = {mapping[fp.ref]: fp for fp in board.footprints}
    result: list[Contact] = []
    for role, path, number, expected in _CONTACTS:
        fp = parts[f"T0/{path}"]
        (pad,) = (pad for pad in fp.pads if pad.number == number)
        pin = f"{fp.ref}.{number}"
        if pad.net != expected or not {"F.Cu", "F.Mask"}.issubset(pad.layers):
            raise ValueError(f"{role} at {pin} requires an exposed pad on {expected}")
        result.append(Contact(role, pin, pad.net, fp.board_position(pad.at)))
    return result


def cable_byte() -> int:
    """Open both onboard paths, leaving shunts off and the tile powered."""
    return sum(1 << TILE_BITS.index(bit) for bit in ("brk_a", "brk_b"))


def main() -> None:
    """Write the verified attachment CSV and print the control byte separately."""
    mapping = json.loads(_BOARD.with_name("placement-map.json").read_text())
    rows = contacts(parse_board(_BOARD.read_text()), mapping)
    out = csv.writer(sys.stdout)
    out.writerow(("role", "pin", "net", "x_mm", "y_mm"))
    for row in rows:
        out.writerow((row.role, row.pin, row.net, row.at.x, row.at.y))
    sys.stderr.write(f"T0 cable insertion byte = {cable_byte():#04x}\n")


if __name__ == "__main__":
    main()
