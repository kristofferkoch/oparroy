"""Bind the flattened CI scan plane to the fixed-supply XSPICE models.

The external interface follows the capture's port order after the five
supervisor pins. The spare outputs stay inside the DUT. Only the FET
gate pull-downs live outside ScanPlane on the board, in the tile
instrumentation transforms. Model their load here even with no tile.
"""

import argparse
import sys

from design.bins import R0603
from design.ci_parts import Sn74hc165, Sn74hc595
from design.scan_plane import capture, gate_pulldown_covers
from oparroy.dsl import (
    Circuit,
    DefinitionError,
    KiCadLibraries,
    Net,
    Part,
    SimSymbols,
    SymbolTable,
    emit_spice,
)

_INTERFACE = ("sdo", "srclk", "commit", "oe_n", "sdi")

# Package pins in scan_hc.spi port order, independent of the capture's
# logical pin assignments. The models assume the remaining straps below.
_CONTROL = ("14", "11", "12", "13", "15", "1", "2", "3", "4", "5", "6", "7", "9")
_OBSERVE = ("10", "2", "1", "11", "12", "13", "14", "3", "4", "5", "6", "9")


def _wire(part: Part, number: str) -> str:
    net = part[number].net
    if net is None:
        raise DefinitionError(f"{part.ref}.{number} is unconnected")
    return net.name


def _check_straps(part: Part, *, control: bool) -> None:
    straps = {"16": "3V3", "8": "GND"}
    if control:
        straps["10"] = "3V3"  # /SRCLR
    else:
        straps["15"] = "GND"  # CLK_INH
        if part["7"].net is not None:
            raise DefinitionError(f"{part.ref} model omits the inverted output")
    for pin, rail in straps.items():
        if _wire(part, pin) != rail:
            raise DefinitionError(f"{part.ref}.{pin} model requires {rail}")


def scan_dut(symbols: SymbolTable) -> Circuit:
    """Project the board capture onto simulation parts by physical pin."""
    flat = capture(symbols).flatten()
    sim = SimSymbols(symbols)
    dut = Circuit("scan_plane", sim)
    supply = sim.subckt("scan_supply", ("vdd",))
    models = {
        Sn74hc595.symbol: sim.subckt("hc595", _CONTROL),
        Sn74hc165.symbol: sim.subckt("hc165", _OBSERVE),
    }
    nets: dict[str, Net] = {"GND": dut.net("0"), "3V3": dut.net("3V3")}
    dut.part("Xrail", supply(vdd=nets["3V3"]))
    for name in (*_INTERFACE, *flat.ports):
        if name not in nets:
            nets[name] = dut.port(name)
            if gate_pulldown_covers(name):
                dut.part(f"Rgate_{name}", R0603("47k", a=nets[name], b=nets["GND"]))
    for name in flat.nets:
        if name not in nets:
            nets[name] = dut.net(name)
    for part in flat.parts.values():
        ref = part.ref.replace("/", "_")
        symbol = part.symbol.ref
        if symbol in models:
            control = symbol == Sn74hc595.symbol
            _check_straps(part, control=control)
            pins = _CONTROL if control else _OBSERVE
            wiring = {pin: nets[_wire(part, pin)] for pin in pins}
            dut.part(ref, models[symbol](**wiring))
        else:
            copy = dut.part(ref, symbol=symbol, value=part.value)
            for pin in part.pins:
                dut.connect(nets[_wire(part, pin.number)], copy[pin.number])
    return dut


def main() -> None:
    """Emit the simulation DUT for scripts/spice-emit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spice", action="store_true", required=True)
    parser.parse_args()
    dut = scan_dut(KiCadLibraries.from_env())
    sys.stdout.write(emit_spice(dut, includes=("../lib/scan_hc.spi",)))


if __name__ == "__main__":
    main()
