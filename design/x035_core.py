"""CH32X035G8R6 MCU boundary. No cable, power or reset circuitry is implied."""

from __future__ import annotations

import sys
from collections import defaultdict
from typing import TYPE_CHECKING, ClassVar

from design.parts_db import PARTS
from design.x035_pins import G8R6, RESERVED
from design.x035_pins import capture as allocate
from oparroy.dsl import (
    Circuit,
    DefinitionError,
    KiCadLibraries,
    PinType,
    Subcircuit,
    Symbol,
    SymbolPin,
    TypedPart,
    check,
    check_pin_map,
    emit_netlist,
    raise_on_errors,
)

if TYPE_CHECKING:
    from oparroy.dsl import Net, SymbolTable


def _package() -> Symbol:
    # datasheets/CH32X035/notes/ports.md#g8r6-package-and-payload
    aliases = defaultdict(list)
    for pad in G8R6.gpio_pads:
        aliases[pad.pin].append(pad.name)
    pins = [
        SymbolPin(str(pin), "/".join(names), PinType.BIDIRECTIONAL)
        for pin, names in aliases.items()
    ]
    pins.extend(
        SymbolPin(str(G8R6.pad(name).pin), name, PinType.POWER_IN)
        for name in ("VDD", "GND")
    )
    ordered = tuple(sorted(pins, key=lambda p: int(p.number)))
    return Symbol("MCU_Oparroy", G8R6.part, ordered, common_pins=ordered)


PACKAGE = _package()


class X035Symbols:
    """Supply the QSOP28 pin contract locally and delegate ordinary symbols."""

    def __init__(self, libraries: SymbolTable) -> None:
        self.libraries = libraries

    def lookup(self, ref: str) -> Symbol:
        """Resolve the G8R6 without borrowing the G8U6 symbol."""
        return PACKAGE if ref == PACKAGE.ref else self.libraries.lookup(ref)


class _Ch32x035g8r6(TypedPart):
    """One connection per physical lead, including internally joined GPIO."""

    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        p.name.lower().replace("/", "_"): p.number for p in PACKAGE.pins
    }
    required_pins: ClassVar[frozenset[str] | None] = frozenset({"vdd", "gnd"})

    def __init__(self, *, vdd: Net, gnd: Net, gpio: dict[str, Net]) -> None:
        names = {number: name for name, number in self.pin_map.items()}
        wiring: dict[str, Net | str] = {"vdd": vdd, "gnd": gnd}
        for pad, net in gpio.items():
            number = str(G8R6.pad(pad).pin)
            key = names[number]
            if key in wiring:
                raise DefinitionError(f"{pad} reuses package pin {number}")
            wiring[key] = net
        super().__init__(None, None, wiring)


Ch32x035g8r6 = PARTS.bind("ch32x035g8r6", _Ch32x035g8r6, class_name="Ch32x035g8r6")


class X035Core(Subcircuit):
    """Expose all assigned GPIO, debug, boot, reset and both power leads."""

    def capture(self, circuit: Circuit) -> None:
        """Use the firmware allocator for both USARTs and the payload."""
        allocation = allocate()
        if issues := check_pin_map(allocation):
            raise DefinitionError(str(issues[0]))
        gpio = {
            pad.name: circuit.port(function)
            for function, pad in allocation.assignments.items()
        }
        gpio.update({pad: circuit.port(port) for port, pad, _ in RESERVED})
        circuit.part(
            "U1",
            Ch32x035g8r6(vdd=circuit.port("VDD"), gnd=circuit.port("GND"), gpio=gpio),
        )


def capture(symbols: SymbolTable) -> Circuit:
    """Build the MCU-only block for inspection or netlist emission."""
    circuit = Circuit("x035-core", X035Symbols(symbols))
    X035Core().capture(circuit)
    return circuit


if __name__ == "__main__":
    libs = KiCadLibraries.from_env()
    core = capture(libs)
    issues = check(core, footprints=libs)
    for issue in issues:
        sys.stderr.write(f"{issue}\n")
    raise_on_errors(issues)
    sys.stdout.write(emit_netlist(core))
