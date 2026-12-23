"""Experimental G8R6 cable interface. See docs/x035-bias.md#split-bias-trial."""

from typing import ClassVar

from design import x035_node
from design.bins import C0603, R0603, TvsSod323
from design.x035_core import X035Symbols
from oparroy.dsl import Circuit, MultiUnitPart, SymbolTable


class _Receiver(MultiUnitPart):
    """DBV pin assignments from datasheets/SN74LVC2G17/notes/facts.md."""

    symbol = "74xGxx:74LVC2G17"
    unit_pins: ClassVar[dict[int, dict[str, str]]] = {
        1: {"gate": "1", "out": "6"},
        2: {"gate": "3", "out": "4"},
        3: {"gnd": "2", "vcc": "5"},
    }
    default_value = "SN74LVC2G17DBV"
    default_footprint = "Package_TO_SOT_SMD:SOT-23-6"


def capture(libs: SymbolTable) -> Circuit:
    """Connect both UARTs to protected cable terminals for offline review."""
    trial = Circuit("x035-split-bias", X035Symbols(libs))
    node = x035_node.X035Node()
    local = x035_node.capture(libs)
    pins = {
        key: trial.net(key)
        if key in {"tx_a", "rx_a", "tx_b", "rx_b"}
        else trial.port(key)
        for key in local.ports
    }
    trial.instance("MCU", node, **pins)
    vdd, gnd = pins["VDD"], pins["GND"]
    receiver = trial.part("U1", _Receiver())
    trial.connect(vdd, receiver.unit(3).vcc)
    trial.connect(gnd, receiver.unit(3).gnd)
    trial.part("C1", C0603("100n", a=vdd, b=gnd))
    for channel, suffix in enumerate(("a", "b"), start=1):
        tx, rx = pins[f"tx_{suffix}"], pins[f"rx_{suffix}"]
        launch = trial.port(f"send_{suffix}")
        far = trial.port(f"receive_{suffix}")
        gate = trial.net(f"gate_{suffix}")
        trial.part(f"Dt{suffix}", TvsSod323(a=launch, b=gnd))
        trial.part(f"Dr{suffix}", TvsSod323(a=far, b=gnd))
        trial.part(f"Rt{suffix}", R0603("470", a=tx, b=launch))
        trial.part(f"Rr{suffix}", R0603("470", a=far, b=gate))
        # Bias the line on both ends. Shunt the TX pad on the MCU side
        # of the series resistor so a dead driver need not sink the bias.
        trial.part(f"Rsh{suffix}", R0603("1k5", a=tx, b=gnd))
        trial.part(f"Rfeed{suffix}", R0603("8k2", a=vdd, b=launch))
        trial.part(f"Rup{suffix}", R0603("27k", a=vdd, b=gate))
        trial.part(f"Rdn{suffix}", R0603("6k8", a=gate, b=gnd))
        trial.part(f"Rout{suffix}", R0603("10k", a=rx, b=gnd))
        trial.connect(gate, receiver.unit(channel).gate)
        trial.connect(rx, receiver.unit(channel).out)
    return trial
