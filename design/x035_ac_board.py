"""Unrouted nine-interface AC fixture, derived from the X035 centre-band control."""

from functools import partial

from design import x035_ac, x035_band, x035_full, x035_input, x035_input_layout
from design.ci_tiles import MEASUREMENT_TILE
from design.node import TestPoint
from design.x035_core import X035Symbols
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries

INPUTS = ("T1", "T3", "T5", "T7")
UNITS = (*(f"T{i}" for i in range(8)), "SUP")
_CONTACTS = ("receive_a", "send_b", "send_a", "receive_b")
_FILTER = ("H1_filt", "POT_PWM", "btn_a", "btn_b")
_SUP_OLD = {"SUP/" + k for k in ("Rat", "Rbt", "Rar", "Rbr", "Dat", "Dbr")}
_TAPS = {"T0/opa_p", "T0/opa_p_b", "SEG1_A"}


def _ports(unit: str) -> dict[str, str]:
    if unit == "SUP":
        return {
            "VDD": "3V3",
            "GND": "GND",
            "rx_a": "SUP/ring_rxa",
            "rx_b": "SUP/ring_rxb",
            "tx_a": "SUP/ring_txa",
            "tx_b": "SUP/ring_txb",
            "receive_a": "SEG8_A",
            "send_b": "SEG8_B",
            "send_a": "SUP/TX_A#a",
            "receive_b": "SUP/RX_B#a",
        }
    i = int(unit[1:])
    left = f"SEG{i}" if i else "CABLE"
    direct = i == MEASUREMENT_TILE
    return {
        "VDD": f"{unit}/3V3N",
        "GND": "GND",
        "rx_a": f"{unit}/opa_p",
        "rx_b": f"{unit}/opa_p_b",
        "tx_a": f"{unit}/txa_drv",
        "tx_b": f"{unit}/txb_drv",
        "receive_a": f"{left}_A",
        "send_b": f"{left}_B",
        "send_a": f"SEG{i + 1}_A" if direct else f"{unit}/TX_A#a",
        "receive_b": f"SEG{i + 1}_B" if direct else f"{unit}/RX_B#a",
    }


def _cell(board: Circuit, *, packed: bool) -> None:
    ports = {key: board.port(key) for key in _ports("SUP")}
    board.instance("AC", x035_ac.populate, **ports)
    for i, key in enumerate(_CONTACTS, 1):
        board.part(f"TPA{i}", TestPoint(key, p=ports[key]))
    if packed:
        for name in _FILTER:
            board.port(name)
        board.port("3V3N")
        x035_input.add_pack(board)


def capture(source: Circuit, libs: KiCadLibraries, *, packed: bool) -> Circuit:
    """Preserve the measurement shunt, external cable gap and all break switches."""
    result = Circuit("ac-filter" if packed else "ac-singles", X035Symbols(libs))
    for path, part in source.parts.items():
        unit, _, local = path.partition("/")
        if local.startswith("PHY1/") or path in _SUP_OLD:
            continue
        if packed and unit in INPUTS and local in ("RPA", "RPB", "FI1/RPF"):
            continue
        result.layout_part(
            part,
            {
                p.number: p.net.name
                for p in part.pins
                if p.net and not (path == "SUP/U1" and p.net.name in _TAPS)
            },
        )
    additions = Circuit("interfaces", X035Symbols(libs))
    bindings = {}
    for unit in UNITS:
        use = packed and unit in INPUTS
        ports = _ports(unit)
        if use:
            ports.update({key: f"{unit}/{key}" for key in (*_FILTER, "3V3N")})
        nets = {}
        for key, name in ports.items():
            local = f"{unit}_{key}"
            bindings[local] = name
            nets[key] = additions.port(local)
        additions.instance(unit, partial(_cell, packed=use), **nets)
    for part in additions.flatten().parts.values():
        wiring = {
            p.number: bindings.get(p.net.name, p.net.name) for p in part.pins if p.net
        }
        # Keep the external TVSs on J0 even with the segment breaks open.
        if part.ref in ("SUP/AC/D2", "SUP/AC/D4"):
            wiring = {
                pin: {"SUP/TX_A#a": "SEG0_A", "SUP/RX_B#a": "SEG0_B"}.get(net, net)
                for pin, net in wiring.items()
            }
        result.layout_part(part, wiring)
    return result


def placement(board: Circuit) -> dict[str, Pose]:
    """Rotate the lower row around each MCU, keeping controls and debug access fixed."""
    sites = {k: v for k, v in x035_full.placement().items() if k in board.parts}
    for unit in UNITS:
        payload = "filter" if f"{unit}/RN2" in board.parts else "singles"
        cx, cy, rot = sites[f"{unit}/CORE/U1"] if unit != "SUP" else (76, 71, 0)
        sign = -1 if rot else 1
        for key, (x, y, a) in x035_input_layout.interface(
            "west", "west", payload
        ).items():
            sites[f"{unit}/{key}"] = (
                cx + sign * (x - 27.5),
                cy + sign * (y - 27.5),
                a + rot,
            )
    sites.update(
        {
            "SUP/TPA3": (40, 82, 0),
            "SUP/AC/D2": (12, 84, 0),
            "SUP/TPA4": (40, 90, 0),
            "SUP/AC/D4": (16, 84, 0),
            "T0/TPA1": (9, 32, 0),
            "T0/AC/D3": (11.5, 32, 0),
            "T6/TPA3": (69, 146, 0),
            "T6/AC/D2": (71.5, 146, 0),
            "T6/TPA4": (69, 134, 0),
            "T6/AC/D4": (71.5, 134, 0),
            "ViaC23": (52, 80, 0),
            "ViaC34": (182, 28, 0),
            "ViaC35": (191, 29, 90),
            "ViaC38": (49, 151, 270),
        }
    )
    return sites


TRIALS = {
    "band": x035_band.GROUPS["band"],
    "wide": ((45, 104, 1), (171, 70, 1), (71, 108, -1), (175, 91, -1), (126, 116, 1)),
    "inset": ((47, 104, 1), (163, 80, 1), (71, 106, -1), (132, 76, -1), (132, 108, 1)),
    "offset": ((43, 106, 1), (171, 70, 1), (69, 106, -1), (146, 70, -1), (126, 116, 1)),
}
