"""Exercise the fitted inlet with a behavioural ngspice protection model."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from design.ci_restart import capacitance, measure
from design.x035_efuse import ORDER, capture
from design.x035_usb import budget, inventory
from oparroy.dsl import KiCadLibraries, parse_value, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

TEMPLATES = Path(__file__).resolve().parents[1] / "circuits/x035-efuse"

# From 50 to 120 ms. The stronger source lets the eFuse reach its limit.
_ILM_OHM = 6650
_LOAD = {
    "fast_attach": 1e9,
    "ov_release": 1e9,
    "reverse_feed": 1e9,
    "plug": 1e9,
    "overload": 7,
    "short": 0.05,
    "weak_short": 0.05,
    "overvoltage": 1e9,
    "brownout": 1e9,
    "hot": 1e9,
}


def deck(  # noqa: PLR0913 - independent supply and load assumptions
    board: Circuit,
    case: str,
    *,
    limit: float = 0.5,
    configured_ma: float | None = None,
    scale: float = 1.2,
    slew_scale: float = 1,
    plug_v: float = 4.5,
) -> str:
    """Read passive values and connections from the flat X035 netlist."""
    fuse = board.parts["Uin"]
    pads = tuple(
        p.net.name if p.net else None
        for p in sorted(fuse.pins, key=lambda p: int(p.number))
    )
    if (
        fuse.dnp
        or fuse.value != ORDER
        or pads
        != (
            "EN_IN",
            "OV_IN",
            None,
            "FLT_N",
            "5V",
            "FUSED_5V",
            "SLEW",
            "GND",
            "ILIM",
            None,
        )
    ):
        raise ValueError("review eFuse package and wiring")
    if {p.part.ref for p in board.nets["FUSED_5V"].pins} != {
        "Uin",
        "PWR/Cin",
        "PWR/U1",
    }:
        raise ValueError("review protected reservoir and LDO")
    loads = inventory(board)
    loads["470"] -= 1  # explicit green LED branch below
    existing = sum(budget(loads, "write").values()) - 11
    names = {"GND": "0", "5V": "bus", "FUSED_5V": "vin", "3V3": "rail"}
    lines = []
    for ref in (
        "Ren",
        "RenLo",
        "Rov",
        "RovLo",
        "Rlimit",
        "Rflt",
        "RfltLo",
        "Rdrive",
        "Rred",
        "Rgreen",
        "Qflag",
        "Qred",
        "Dpower",
        "Dfault",
    ):
        part = board.parts[ref]
        if part.dnp or not isinstance(part.value, str):
            raise ValueError(f"missing {ref}")
        nodes = [
            names.get(p.net.name, p.net.name)
            for p in sorted(part.pins, key=lambda p: p.number)
            if p.net
        ]
        if ref.startswith("R"):
            ohm = parse_value(part.value, family="resistor")
            if ref == "Rlimit" and ohm != _ILM_OHM:
                raise ValueError("recharacterize ILM threshold")
            lines.append(f"{ref} {nodes[0]} {nodes[1]} {ohm}")
        elif ref.startswith("Q"):
            gate, source, drain = nodes
            lines.append(f"S{ref} {drain} {source} {gate} {source} fet")
        else:
            cathode, anode = nodes
            drop = 2.95 if ref == "Dpower" else 1.9
            lines.append(
                f"B{ref} {anode} {cathode} i=max(0,v({anode},{cathode})-{drop})/10"
            )
    front = capacitance(board, "5V") * scale
    bulk = capacitance(board, "FUSED_5V") * scale
    rail = capacitance(board, "3V3") * scale
    rate = 2e-6 / capacitance(board, "SLEW") * slew_scale
    start = plug_v if case in {"plug", "fast_attach", "ov_release"} else 5
    attach = "1u" if case == "fast_attach" else "100u"
    event = {"overvoltage": 5.65, "ov_release": 5.65, "brownout": 3.3}.get(case, start)
    ceiling = 0.5 if case in {"plug", "fast_attach"} else 1.5
    if case == "weak_short":
        ceiling = 0.1
    shared = f"Rexisting rail 0 {3300 / existing}"
    if configured_ma is not None:
        shared = (
            (TEMPLATES / "configured.spi")
            .read_text()
            .strip()
            .format(existing=existing / 3300, configured=configured_ma / 3300)
        )
    # Switch hysteresis approximates the two input comparators. A thermal
    # RC drives a sticky trip node. USB removal lets the EN divider discharge.
    return (
        (TEMPLATES / "inlet.cir")
        .read_text()
        .rstrip()
        .format(
            parts="\n".join(lines),
            attach=attach,
            start=start,
            event=event,
            ceiling=ceiling,
            front=front,
            current=rate * 1e-6,
            limit=limit,
            stress=140 if case == "hot" else 0,
            flag_limit=limit * 0.999,
            bulk=bulk,
            rail=rail,
            shared=shared,
            aux=5.2 if case == "reverse_feed" else 0,
            load=_LOAD[case],
        )
    )


_METRICS = {
    "peak_a": "max i(Vusb) from=0 to=45m",
    "first_ms_c": "integ i(Vusb) from=0 to=1m",
    "ready_s": "when v(rail)=3.2 rise=1",
    "green_a": "find par('v(rail,green_a)/470') at=45m",
    "min_path_a": "min i(Vout) from=51m to=110m",
    "min_bus_v": "min v(bus) from=51m to=110m",
    "event_a": "max i(Vout) from=50m to=110m",
    "event_rail_v": "find v(rail) at=110m",
    "red_a": "find par('v(bus,red_a)/4700') at=110m",
    "after_fault_red_a": "find par('v(bus,red_a)/4700') at=150m",
    "latched_v": "find v(latch) at=150m",
    "before_unplug_v": "find v(rail) at=150m",
    "unplugged_v": "find v(bus) at=254m",
    "recovered_v": "find v(rail) at=295m",
}


def simulate(netlist: str) -> dict[str, float]:
    """Measure only complete transients."""
    commands = "".join(f".meas tran {name} {expr}\n" for name, expr in _METRICS.items())
    return measure(netlist + "\n" + commands + ".end\n", tuple(_METRICS))


if __name__ == "__main__":
    candidate = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(candidate).issues)
    if len(sys.argv) > 1:
        sys.stdout.write(deck(candidate, sys.argv[1]) + "\n.end\n")
    else:
        sys.stdout.write(
            json.dumps({k: simulate(deck(candidate, k)) for k in _LOAD}, indent=2)
            + "\n"
        )
