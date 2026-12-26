"""Protected X035 CI capture. Keep the routed direct-inlet board as a control."""

from __future__ import annotations

import sys

from design import x035_ac_parts, x035_clear, x035_damp
from design.parts_db import C0603, R0603
from design.x035_core import X035Symbols
from design.x035_tps import SmallSink, switched
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    Led,
    PinType,
    Resistor,
    Symbol,
    SymbolPin,
    emit_netlist,
    raise_on_errors,
    solve,
)

# TI SLVSFC9C Table 5-1. The power strips are pads 5 and 6.
ORDER = "TPS259470LRPWR"
_PINS = tuple(
    SymbolPin(str(number), name, kind)
    for number, (name, kind) in enumerate(
        (
            ("EN_UVLO", PinType.INPUT),
            ("OVLO", PinType.INPUT),
            ("AUXOFF", PinType.OPEN_COLLECTOR),
            ("FLT_N", PinType.OPEN_COLLECTOR),
            ("IN", PinType.POWER_IN),
            ("OUT", PinType.POWER_OUT),
            ("DVDT", PinType.PASSIVE),
            ("GND", PinType.POWER_IN),
            ("ILM", PinType.PASSIVE),
            ("ITIMER", PinType.PASSIVE),
        ),
        1,
    )
)
PACKAGE = Symbol("Power_Management", ORDER, _PINS, common_pins=_PINS)


class _Libraries:
    def __init__(self, libs: KiCadLibraries) -> None:
        self.libs = libs

    def lookup(self, ref: str) -> Symbol:
        return PACKAGE if ref == PACKAGE.ref else self.libs.lookup(ref)


def _copy_interfaces(board: Circuit, source: Circuit) -> None:
    """Copy the routed control with D5 and D6 behind the launch resistors."""
    launch = x035_ac_parts.PARTS.find("BAS70-04")
    for key, part in source.parts.items():
        wiring = {p.number: p.net.name for p in part.pins if p.net}
        if key == "Xinhibit":
            continue
        if key == "SUP/U1":
            wiring["32"] = "commit_raw"
        if key == "TPwatchOE":
            wiring["1"] = "rclr_n"
        if part.value == "74HC595":
            x035_clear.copy_stage(board, part, wiring)
        elif key.endswith(("/AC/D5", "/AC/D6")):
            # Preserve each break switch. Use the resistor output, not the TVS net.
            resistor = key[:-2] + ("R1" if key.endswith("D5") else "R2")
            contact = source.parts[resistor].pin(2).net
            if contact is None:
                raise ValueError(f"{resistor} has no launch net")
            wiring["3"] = contact.name
            board.layout_part(part, wiring)
            if (part.symbol.ref, part.footprint) != (launch.symbol, launch.footprint):
                raise ValueError(f"{key} launch package mismatch")
            board.parts[key].value = launch.value
            board.parts[key].note = f"{launch.note} {launch.name} ({launch.lcsc})"
        else:
            board.layout_part(part, wiring)


def capture(libs: KiCadLibraries) -> Circuit:
    """Split raw USB from the LDO and its input reservoir."""
    source = switched(libs, x035_damp.capture(libs), "ac-integrated")
    board = Circuit("ac-efuse", X035Symbols(_Libraries(libs)))
    _copy_interfaces(board, source)
    x035_clear.install(board)
    board.parts["Xenable"].value = "100"
    board.parts["TPwatchOE"].value = "rclr_n"
    board.cut_net(
        "5V",
        [board.parts["PWR/Cin"].pin(1), board.parts["PWR/U1"].pin(3)],
        name="FUSED_5V",
    )
    for name in (
        "EN_IN",
        "OV_IN",
        "SLEW",
        "ILIM",
        "FLT_N",
        "RED_ON",
        "RED_A",
        "GREEN_A",
    ):
        board.net(name)
    fuse = board.part(
        "Uin",
        symbol=PACKAGE.ref,
        value=ORDER,
        footprint="Oparroy:TI_RPW0010A",
        note="C3662793 latch-off",
    )
    for pad, name in enumerate(
        (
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
        ),
        1,
    ):
        if name:
            board.connect(name, fuse.pin(pad))
    board.part("Cfront", C0603("1u", a="5V", b="GND"))
    board.part("Cslew", C0603("10n", a="SLEW", b="GND"))
    for ref, value, a, b in (
        ("Ren", "390k", "5V", "EN_IN"),
        ("RenLo", "180k", "EN_IN", "GND"),
        ("Rov", "34k8", "5V", "OV_IN"),
        ("RovLo", "10k", "OV_IN", "GND"),
        ("Rlimit", "6k65", "ILIM", "GND"),
        ("Rflt", "360k", "5V", "FLT_N"),
        ("RfltLo", "1M", "FLT_N", "GND"),
        ("Rdrive", "47k", "5V", "RED_ON"),
        ("Rred", "4k7", "5V", "RED_A"),
        ("Rgreen", "470", "3V3", "GREEN_A"),
    ):
        board.part(
            ref,
            Resistor(value, a=a, b=b, footprint=R0603.default_footprint),
            note="0.1%" if ref in {"Rov", "RovLo", "Rlimit"} else "1%",
        )
    # Two inversions keep the red LED current off the open-drain flag.
    board.net("RED_K")
    for ref, gate, drain in (("Qflag", "FLT_N", "RED_ON"), ("Qred", "RED_ON", "RED_K")):
        board.part(ref, SmallSink(g=gate, s="GND", d=drain))
    for ref, value, a, k, note in (
        ("Dpower", "KT-0603G", "GREEN_A", "GND", "POWER green C12624"),
        ("Dfault", "KT-0603R", "RED_A", "RED_K", "FAULT red C2286"),
    ):
        board.part(
            ref,
            Led(
                value=value, anode=a, cathode=k, footprint="LED_SMD:LED_0603_1608Metric"
            ),
            note=note,
        )
    return board


if __name__ == "__main__":
    candidate = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(candidate).issues)
    sys.stdout.write(emit_netlist(candidate))
