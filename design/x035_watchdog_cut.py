"""Screen T0 PB7 against its falling supply after the last watchdog pulse."""

from __future__ import annotations

import json
import math
import sys
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from design.ci_restart import capacitance, measure
from design.x035_tps import WATCHDOG_QUIET_MS, capture
from oparroy.dsl import KiCadLibraries, parse_value

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@dataclass(frozen=True)
class Network:
    """Fitted values, before DC bias and tolerance."""

    rail_f: float
    sel_f: float
    bleed_ohm: float
    defeat_ohm: float


def network(board: Circuit) -> Network:
    """Read the passive network and check the switched feed and QOD path."""

    def fitted(ref: str, *nets: str) -> str:
        part = board.parts[ref]
        if (
            part.dnp
            or not isinstance(part.value, str)
            or any(
                part.pin(i).net is not board.nets[net] for i, net in enumerate(nets, 1)
            )
        ):
            raise ValueError(f"recheck {ref} before screening watchdog decay")
        return part.value

    rail, sel = "T0/3V3N", "T0/sel"
    switch = board.parts["Xswitch0"]
    if (
        switch.dnp
        or switch.value != "TPS22919DCKR"
        or any(switch.pin(i).net is not board.nets[rail] for i in (5, 6))
    ):
        raise ValueError("recheck T0 discharge switch")
    bleed = fitted("T0/WD1/Rb", sel, "GND")
    defeat = fitted("T0/FI1/RWD", "T0/B5_leg", rail)
    return Network(
        capacitance(board, rail),
        capacitance(board, sel),
        parse_value(bleed, family="resistor"),
        parse_value(defeat, family="resistor"),
    )


@dataclass(frozen=True)
class Cut:
    """Sensitivity inputs. Delay starts after both override and pumping stop."""

    wait_ms: float = 0
    held: bool = False
    start_v: float = 3.3
    rail_scale: float = 1
    sel_scale: float = 1
    bleed_scale: float = 1
    leak_ua: float = 0
    qod_ohm: float = 24
    load_ohm: float = math.inf


def simulate(net: Network, case: Cut) -> dict[str, float]:
    """Measure unclamped excess voltage. No pad injection model is assumed."""
    rb = net.bleed_ohm * case.bleed_scale
    cs = net.sel_f * case.sel_scale
    floor = case.leak_ua * 1e-6 * rb
    initial = floor + (case.start_v - floor) * math.exp(
        -case.wait_ms * 1e-3 / (rb * cs)
    )
    if case.held:
        # Ideal closed mux. The divider settles before the rail starts to fall.
        initial = (case.start_v * rb + floor * net.defeat_ohm) / (rb + net.defeat_ohm)
    feed = f"Rwd rail sel {net.defeat_ohm}" if case.held else ""
    # Fixed VIN. Use the typical QOD and a parallel resistive load.
    drain = 1 / (1 / case.qod_ohm + 1 / case.load_ohm)
    deck = f"""* T0 after isolation, no further pump edges
Crail rail 0 {net.rail_f * case.rail_scale} ic={case.start_v}
Rdis rail 0 {drain}
Cs sel 0 {cs} ic={initial}
Rb sel 0 {rb}
Ileak 0 sel {case.leak_ua}u
{feed}
Ediff excess 0 sel rail 1
.tran 100n 5m uic
.meas tran peak_v max v(excess)
.meas tran rail_1ms_v find v(rail) at=1m
.meas tran sel_1ms_v find v(sel) at=1m
.meas tran sel_5ms_v find v(sel) at=5m
.end
"""
    return {
        "initial_sel_v": initial,
        **measure(deck, ("peak_v", "rail_1ms_v", "sel_1ms_v", "sel_5ms_v")),
    }


def clamp(
    net: Network, knee_v: float, *, tau_us: float, linear: bool = False
) -> dict[str, float]:
    """Prescribe the local rail and assign all modeled injection to PB7."""
    rail = (
        f"Vrail rail 0 PWL(0 3.3 {tau_us}u 0)"
        if linear
        else f"Brail rail 0 V=3.3*exp(-time/{tau_us}u)"
    )
    deck = f"""* PB7 after the last pump edge, defeat open
{rail}
Cs sel 0 {net.sel_f} ic=3.3
Rb sel 0 {net.bleed_ohm}
Bpad sel sense I=max(0,V(sel,rail)-{knee_v})/20
Vsense sense rail 0
Bamps amps 0 V=I(Vsense)
Bon active 0 V=(V(amps)>1u)
.tran 50n 2m uic
.meas tran peak_a max v(amps)
.meas tran charge_c integ v(amps)
.meas tran above_1ua_s integ v(active)
.end
"""
    return measure(deck, ("peak_a", "charge_c", "above_1ua_s"))


def main() -> None:
    """Compare simultaneous removal, retained defeat and staged cuts."""
    net = network(capture(KiCadLibraries.from_env()))
    cases = {
        "immediate": Cut(),
        "held": Cut(held=True),
        "staged": Cut(wait_ms=WATCHDOG_QUIET_MS),
    }
    for delay in (0, 1, 2, WATCHDOG_QUIET_MS):
        cases[f"stress_{delay}ms"] = Cut(
            wait_ms=delay,
            start_v=3.4,
            rail_scale=0.5,
            sel_scale=1.2,
            bleed_scale=1.05,
            leak_ua=5,
            load_ohm=330,
        )
    results = {name: simulate(net, case) for name, case in cases.items()}
    pulses = {
        name: {str(v): clamp(net, v, tau_us=t, linear=linear) for v in (0.3, 0.5, 0.6)}
        for name, t, linear in (
            ("qod", 24 * net.rail_f * 1e6, False),
            ("fast_qod", 0.5 * net.rail_f * 1e6 / (1 / 24 + 1 / 330), False),
            ("slow", 500, False),
            ("linear_100us", 100, True),
            ("linear_33us", 33, True),
        )
    }
    json.dump(
        {"network": asdict(net), "cases": results, "clamp": pulses},
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
