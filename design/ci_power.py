"""CI board power tree: USB-C inlet, CC sink pull-downs, 3.3 V rail.

``CiPower`` is the DSL capture of the CI board's power entry
(DESIGN.md §6 "Board power and host link"; §2.1 ring rail): one USB-C
receptacle is both the power inlet and the supervisor's host link. No
PD negotiation — two 5.1 kΩ Rd pull-downs on CC1/CC2 mark a sink, 5 V
only. The X035 fixture uses TLV1117LV33DCYR with the same ports.
See docs/ci-supply.md#x035-dc-budget for its separate limits.
The V003 figures below apply to the AMS1117-3.3 that feeds the board's
always-on ``3V3`` rail. The §2.1 UNREG payload rail is omitted on this
board: no 5 V net exists past the regulator input. D+/D- pass straight
through as ports for the supervisor capture to pick up. The per-tile
3V3/3V3N split is the board capture's transform, not this module's.

Ports (the subcircuit interface):

- ``5V`` — sink, 4.5..5.5 V. This input window alone cannot guarantee
  regulation. At 0.8 A the 1.3 V maximum dropout plus 3.4 V high-side
  output calls for 4.7 V at VIN. Check the actual load, cable drop and
  board losses against the AMS1117 operating conditions.
- ``3V3`` — source, 3.2..3.4 V: the AMS1117-3.3's full-range output
  band (3.201..3.399 V, ±3 %). Static band only — the DSL models no
  transients, so load-step undershoot on top of this band is the
  decoupling's and the bench-verify list's concern, not this
  interval's.
- ``GND``.
- ``USB_DP``/``USB_DM`` — pass-through (both faces declared), 0..3.6 V:
  full-speed USB data levels toward the supervisor's USB pins.

Power estimate pending a rail-current check. Count eight tiles (MCU,
LEDs and PHY bias), the RP2040, eleven 74HC595s, two 74HC165s, the
measurement chain and the fault switches. A 500 mA load on 3V3 plus
5 mA typical or 11 mA maximum LDO quiescent current draws 505 or
511 mA at VIN. Both exceed a 500 mA source budget. The fixed CC
pull-downs provide no measurement of available source current.

At 5.25 V in, 3.3 V out and 0.5 A, the LDO dissipates
(5.25 - 3.3) * 0.5 = 0.975 W plus 5.25 * 0.011 = 0.05775 W at
maximum quiescent current. At the port limits of 5.5 V in and 3.2 V
out the same calculation gives 1.2105 W, above the 1.2 W guaranteed
specification limit. Check the populated board's thermal path against
the 125 °C junction ceiling (datasheets/AMS1117/notes/facts.md).
Validate the ceramic output capacitor with load steps on a fully
populated board (datasheets/AMS1117/notes/quirks.md).

No ``--spice`` view: the spice emitter binds only Device:R/C/LED plus
BAT54S, and this module's behavior is DC bookkeeping, not dynamics —
``design/phy_frontend.py`` is the precedent for shipping without one.

Usage (in the nix dev shell):

    python -m design.ci_power            # check + netlist
    python -m design.ci_power --tlv1117lv  # X035 inlet
    python -m design.ci_power --dot      # Graphviz view
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING, ClassVar

from design.parts_db import C0603, PARTS, R0603
from oparroy.dsl import (
    Circuit,
    Interval,
    KiCadLibraries,
    Limits,
    PowerDomainKind,
    Subcircuit,
    SymbolTable,
    TypedPart,
    ValueRange,
    check,
    emit_netlist,
    raise_on_errors,
    solve,
    to_dot,
)

if TYPE_CHECKING:
    from oparroy.dsl import Net


class _UsbCReceptacle16p(TypedPart):
    """USB 2.0-only 16P Type-C receptacle (``Connector:USB_C_Receptacle_USB2.0_16P``).

    Pin groups follow the standard receptacle assignment: ``gnd`` owns
    A1/A12/B1/B12, ``vbus`` A4/A9/B4/B9, ``dp``/``dm`` the doubled D+/D-
    pairs, ``cc1``/``cc2`` the configuration channels, ``shield`` the
    shell anchors. SBU1/SBU2 (A8/B8) stay out of the pin map — unused
    on a USB 2.0 sink — and report as unconnected-pin warnings.

    The project footprint derives from KiCad's Connector_USB
    USB_C_Receptacle_HCTL_HC-TYPE-C-16P-01A. Each 0.65 mm locating
    hole clears the stock GND land by 0.1847 mm and VBUS by 0.2497 mm,
    below the board's 0.25 mm floor. Trim the hole-facing end of those
    lands by 0.08 mm, keeping the outer toe fixed. Nominal clearances
    become 0.2626 mm and 0.3212 mm. Confirm the shorter solder lands
    with the assembler before release.
    """

    symbol = "Connector:USB_C_Receptacle_USB2.0_16P"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "gnd": ("A1", "A12", "B1", "B12"),
        "vbus": ("A4", "A9", "B4", "B9"),
        "cc1": "A5",
        "cc2": "B5",
        "dp": ("A6", "B6"),
        "dm": ("A7", "B7"),
        "shield": "SH",
    }

    def __init__(  # noqa: PLR0913 — one keyword per pin group
        self,
        *,
        gnd: Net | str,
        vbus: Net | str,
        cc1: Net | str,
        cc2: Net | str,
        dp: Net | str,
        dm: Net | str,
        shield: Net | str,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(
            value,
            footprint,
            {
                "gnd": gnd,
                "vbus": vbus,
                "cc1": cc1,
                "cc2": cc2,
                "dp": dp,
                "dm": dm,
                "shield": shield,
            },
        )


class _Sot223Fixed(TypedPart):
    """GND on 1, VOUT on 2 and tab, VIN on 3. DB supplies the symbol."""

    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "gnd": "1",
        "vout": "2",
        "vin": "3",
    }

    def __init__(
        self,
        *,
        gnd: Net | str,
        vout: Net | str,
        vin: Net | str,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"gnd": gnd, "vout": vout, "vin": vin})


#: The picked parts, bound from the DB records (§6 inventory-driven).
UsbCReceptacle = PARTS.bind(
    "usb-c-receptacle-16p", _UsbCReceptacle16p, class_name="UsbCReceptacle"
)
Ams1117v33 = PARTS.bind("ldo-ams1117-3v3", _Sot223Fixed, class_name="Ams1117v33")
Tlv1117lv33 = PARTS.bind("ldo-tlv1117lv-3v3", _Sot223Fixed, class_name="Tlv1117lv33")


class CiPower(Subcircuit):
    """The CI board's USB-C inlet and 3.3 V rail, as a reusable subcircuit."""

    regulator: ClassVar[type[_Sot223Fixed]] = Ams1117v33

    def capture(self, circuit: Circuit) -> None:
        """Build the power tree; the port list is the module docstring's."""
        v5 = circuit.port("5V", sink=Limits(voltage=Interval(4.5, 5.5)))
        v3v3 = circuit.port("3V3", source=Limits(voltage=Interval(3.2, 3.4)))
        gnd = circuit.port("GND")
        circuit.power_domain(v5, kind=PowerDomainKind.ALWAYS)
        circuit.power_domain(
            v3v3,
            kind=PowerDomainKind.ALWAYS,
            voltage=ValueRange.around(3.3, 0.03),
        )
        circuit.power_domain(gnd, kind=PowerDomainKind.GROUND)
        usb_dp = circuit.port(
            "USB_DP",
            source=Limits(voltage=Interval(0, 3.6)),
            sink=Limits(voltage=Interval(0, 3.6)),
        )
        usb_dm = circuit.port(
            "USB_DM",
            source=Limits(voltage=Interval(0, 3.6)),
            sink=Limits(voltage=Interval(0, 3.6)),
        )
        cc1 = circuit.net("cc1")
        cc2 = circuit.net("cc2")

        circuit.part(
            "J1",
            UsbCReceptacle(
                gnd=gnd,
                vbus=v5,
                cc1=cc1,
                cc2=cc2,
                dp=usb_dp,
                dm=usb_dm,
                shield=gnd,
            ),
        )
        # CC sink pull-downs (Rd, USB-C §4.5.1 sink termination): 5.1 kΩ
        # each, no PD negotiation — 5 V only.
        circuit.part("Rcc1", R0603("5k1", a=cc1, b=gnd))
        circuit.part("Rcc2", R0603("5k1", a=cc2, b=gnd))
        circuit.part("U1", self.regulator(gnd=gnd, vout=v3v3, vin=v5))
        # Both options fit the same X5R parts. See TLV1117LV/notes/facts.md
        # for the effective capacitance floor and AMS1117/notes/quirks.md
        # for the baseline tantalum requirement.
        circuit.part("Cin", C0603("10u", a=v5, b=gnd), note="input cap for {U1}")
        circuit.part("Cout", C0603("22u", a=v3v3, b=gnd), note="output cap for {U1}")


class X035Power(CiPower):
    """Keep the same port requirements for the X035 fixture."""

    regulator = Tlv1117lv33


def capture(symbols: SymbolTable, *, tlv1117lv: bool = False) -> Circuit:
    """Build the standalone CI power-tree IR."""
    circuit = Circuit("ci-power-tlv1117lv" if tlv1117lv else "ci-power", symbols)
    power = X035Power() if tlv1117lv else CiPower()
    power.capture(circuit)
    return circuit


def main() -> None:
    """Check the capture and emit the KiCad netlist (--dot: the other view)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dot",
        action="store_true",
        help="emit the Graphviz dot view instead of the KiCad netlist",
    )
    parser.add_argument(
        "--tlv1117lv",
        action="store_true",
        help="emit the X035 TLV1117LV33DCYR power tree for evaluation",
    )
    args = parser.parse_args()
    libs = KiCadLibraries.from_env()
    circuit = capture(libs, tlv1117lv=args.tlv1117lv)
    report = solve(circuit)
    if resolutions := str(report):
        sys.stderr.write(f"{resolutions}\n")
    raise_on_errors(report.issues)
    issues = check(circuit, footprints=libs)
    for issue in issues:
        sys.stderr.write(f"{issue}\n")
    raise_on_errors(issues)
    if args.dot:
        sys.stdout.write(to_dot(circuit))
    else:
        sys.stdout.write(emit_netlist(circuit))


if __name__ == "__main__":
    main()
