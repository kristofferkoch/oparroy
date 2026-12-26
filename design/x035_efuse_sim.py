"""Exercise the fitted inlet with a behavioural ngspice protection model."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

from design.ci_restart import capacitance, measure
from design.x035_efuse import ORDER, capture
from design.x035_usb import budget, inventory
from oparroy.dsl import KiCadLibraries, parse_value, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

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
    lines = ["* X035 inlet", " .options method=gear reltol=0.0002"]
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
        shared = f"""Vconfigured config 0 pwl(0 0 34m 0 35m 1)
Bexisting rail 0 i=v(rail)*((1-v(config))*{existing / 3300}
+ +v(config)*{configured_ma / 3300})"""
    # Switch hysteresis approximates the two input comparators. A thermal
    # RC drives a sticky trip node. USB removal lets the EN divider discharge.
    lines.extend(
        f"""
.model fet sw(ron=13 roff=1e10 vt=1.2 vh=.05)
.model cmp sw(ron=1 roff=1e10 vt=1.145 vh=.055)
Vone one 0 1
Suv one uv EN_IN 0 cmp
Ruv uv 0 10k
Sov one ov OV_IN 0 cmp
Rovpull ov 0 10k
Vsrc src 0 pwl(0 0 {attach} {start}
+ 50m {start} 50.1m {event} 120m {event} 120.1m {start}
+ 155m {start} 155.001m 0 255m 0 255.1m {start})
Bhost src meter i=max(0,min({ceiling},v(src,bus)/.4))
Vusb meter bus 0
Cfront bus 0 {front}
Biq bus 0 i=.00061*max(0,min(1,(v(bus)-2.7)/.1))
Ballow allow 0 v=(v(uv)>.5 && v(ov)<.5 && v(latch)<.5) ? 1 : 0
Cramp ramp 0 1u
Bramp 0 ramp i=v(allow)>.5 ? min({rate * 1e-6},max(0,6-v(ramp))/.1) : -v(ramp)/10
Bpath bus sense i=v(allow)>.5 ?
+ max(0,min({limit},(min(v(bus),v(ramp))-v(vin))/.045)) : 0
Vout sense vin 0
Bheat 0 rise i=max(0,v(bus,vin)*i(Vout))
Rth rise 0 100
Cth rise 0 200u
Vheat stress 0 pulse(0 {140 if case == "hot" else 0} 50m 10u 10u 70m 300m)
Clatch latch 0 1n
Blatch 0 latch i=v(en_in)<.45 && v(rise)+v(stress)<119 ? -v(latch)/1k :
+ (v(rise)+v(stress)>129 || v(latch)>.5 ? (1-v(latch))/1k : 0)
Rmemory latch 0 1G
Bflag flag_raw 0 v=(v(latch)>.5 || v(vin,bus)>.05 || i(Vout)>{limit * 0.999}) ? 5 : 0
Rflag flag_raw flag 1k
Cflag flag 0 1n
Bsink FLT_N 0 i=v(FLT_N)*max(0,min(1,v(flag)-1))/12.3
Cin vin 0 {bulk}
Bground vin 0 i=.011*min(1,v(vin)/2)
Bpass vin rail i=max(0,min(1,min(3.3-v(rail),v(vin,rail)-.7)/.1))
Cbulk rail 0 {rail}
{shared}
Vaux aux 0 {5.2 if case == "reverse_feed" else 0}
Baux aux vin i=v(fault)>2 ? max(0,v(aux,vin)/.5) : 0
Vfault fault 0 pulse(0 5 50m 1u 1u 70m 300m)
.model inject sw(ron={_LOAD[case]} roff=1e10 vt=2)
Sload vin 0 fault 0 inject
.tran 5u 300m
""".splitlines()
    )
    return "\n".join(lines)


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
