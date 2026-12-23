"""Capture the local G8R6 node. UART pads stop before the cable interface."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from design.bins import C0603, R0603
from design.node import TestPoint
from design.status_leds import NODE_STATUS_LEDS, StatusLeds, StatusLedSet
from design.x035_core import X035Core, X035Symbols
from design.x035_pins import capture as allocate
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    PowerDomainKind,
    Subcircuit,
    ValueRange,
    annotate,
    apply_annotation,
    check,
    emit_netlist,
    emit_pin_header,
    raise_on_errors,
    solve,
)

if TYPE_CHECKING:
    from oparroy.dsl import SymbolTable

# Stable probe identities. These are exposed contacts, never an isolation stage.
_PROBES = ("VDD", "GND", "sdi_clock", "sdi_data", "reset", "boot", "debug_tx")
_PORTS = (
    *_PROBES,
    "tx_b",
    "rx_a",
    "tx_a",
    "rx_b",
    "pot",
    "button_a",
    "button_b",
    "buzzer",
)


class X035Node(Subcircuit):
    """Local power, indicators and test access for a two-port node."""

    def __init__(self, *, status_leds: StatusLedSet = NODE_STATUS_LEDS) -> None:
        self._status_leds = status_leds

    def capture(self, circuit: Circuit) -> None:
        """Keep external driver and payload connections on explicit ports."""
        ports = {name: circuit.port(name) for name in _PORTS}
        vdd, gnd = ports["VDD"], ports["GND"]
        # Trial supply for LED sizing, not a measured regulation envelope.
        circuit.power_domain(
            vdd, kind=PowerDomainKind.ALWAYS, voltage=ValueRange.around(3.3, 0.03)
        )
        circuit.power_domain(gnd, kind=PowerDomainKind.GROUND)
        working = circuit.net("led_working")
        segments = circuit.net("led_segments")
        circuit.instance(
            "CORE", X035Core(), led_working=working, led_segments=segments, **ports
        )
        circuit.part("C1", C0603("100n", a=vdd, b=gnd), note="MCU supply bypass")
        circuit.part(
            "C2",
            C0603("10u", a=vdd, b=gnd),
            note="local bulk, verify effective capacitance",
        )
        # PC17 shares its lead with PC10. An external boot probe must
        # overcome this bias, and neither GPIO may contend with the probe.
        circuit.part(
            "Rboot", R0603("1k", a=ports["boot"], b=gnd), note="trial BOOT bias"
        )
        circuit.instance(
            "SL1",
            StatusLeds(leds=self._status_leds),
            v3v3=vdd,
            gnd=gnd,
            led_work=working,
            led_seg=segments,
        )
        for number, name in enumerate(_PROBES, start=1):
            circuit.part(f"TP{number}", TestPoint(name, p=ports[name]))


def capture(
    symbols: SymbolTable, *, status_leds: StatusLedSet = NODE_STATUS_LEDS
) -> Circuit:
    """Build the local node, leaving all external ports available to a parent."""
    circuit = Circuit("x035-node", X035Symbols(symbols))
    X035Node(status_leds=status_leds).capture(circuit)
    return circuit


def header() -> str:
    """Emit MCU assignments from the same pin table as the CORE instance."""
    return emit_pin_header(
        allocate(),
        source="design/x035_pins.py",
        regenerate="python -m design.x035_node --header",
        title="CH32X035G8R6 dual USART node, QSOP28",
    )


def main() -> None:
    """Write a firmware pin header or the annotated local netlist."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--header", action="store_true", help="emit C++ pin constants")
    if parser.parse_args().header:
        sys.stdout.write(header())
        return
    libs = KiCadLibraries.from_env()
    node = capture(libs)
    raise_on_errors(solve(node).issues)
    issues = check(node, footprints=libs)
    for issue in issues:
        sys.stderr.write(f"{issue}\n")
    raise_on_errors(issues)
    sys.stdout.write(emit_netlist(apply_annotation(node, annotate(node))))


if __name__ == "__main__":
    main()
