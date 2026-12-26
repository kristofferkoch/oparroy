"""Storage clear, latched-output scan and programming isolation on protected X035."""

from design.parts_db import C0603, R0603
from oparroy.dsl import Circuit, Part, PinType, Symbol, SymbolPin


def _package(name: str, labels: str) -> Symbol:
    kinds = {"VCC": PinType.POWER_IN, "GND": PinType.POWER_IN}
    pins = tuple(
        SymbolPin(
            str(i),
            label,
            kinds.get(
                label, PinType.OUTPUT if label.startswith(("Q", "Y")) else PinType.INPUT
            ),
        )
        for i, label in enumerate(labels.split(), 1)
    )
    return Symbol("74xx", name, pins, common_pins=pins)


STAGE = _package(
    "SN74HC594", "QB QC QD QE QF QG QH GND QHS SRCLR_N SRCLK RCLK RCLR_N SER QA VCC"
)
INV = _package("SN74HCS14", "A1 Y1 A2 Y2 A3 Y3 GND Y4 A4 Y5 A5 Y6 A6 VCC")
AND = _package("SN74HCS08", "A1 B1 Y1 A2 B2 Y2 GND Y3 A3 B3 Y4 A4 B4 VCC")
_SMALL = "Package_SO:TSSOP-14_4.4x5mm_P0.65mm"


def copy_stage(board: Circuit, part: Part, wiring: dict[str, str]) -> None:
    """Preserve the serial path and the pin-10 high strap. Pin 13 now clears Q."""
    if wiring["13"] != "oe_n" or wiring["10"] != "3V3":
        raise ValueError(f"unexpected scan stage {part.ref}")
    stage = Part(part.ref, STAGE, "74HC594", part.footprint)
    board.layout_part(stage, wiring | {"13": "rclr_n"})
    board.parts[part.ref].note = "SN74HC594DR C91727"


def install(board: Circuit) -> None:
    """Disarm immediately. Delay storage clear through a buffered Schmitt RC."""
    # Request transitions only with raw COMMIT high. Hold RCLK high while
    # attached and low while disabled. Its release edge occurs under clear.
    gates = (
        (
            "Xinhibit",
            INV,
            "C2866133",
            (
                "commit_raw",
                "commit_low",
                "prog_request",
                "request_low",
                "both_low",
                "commit_hold",
                "GND",
                "rclr_n",
                "clear_delay",
                "disable_buf",
                "permit",
                "permit",
                "oe_n",
                "3V3",
            ),
        ),
        (
            "Zguard",
            AND,
            "C2868022",
            (
                "commit_low",
                "request_low",
                "both_low",
                "commit_hold",
                "permit",
                "commit_src",
                "GND",
                "prog_grant",
                "prog_request",
                "armed",
                "armed",
                "permit",
                "rclr_n",
                "3V3",
            ),
        ),
    )
    for ref, package, code, nets in gates:
        board.layout_part(
            Part(ref, package, package.name, _SMALL),
            {str(i): n for i, n in enumerate(nets, 1)},
        )
        board.parts[ref].note = f"{package.name}PWR {code}"
    for ref in ("Zref1", "Zref2", "Zref3", "Zref4"):
        board.part(ref, C0603("100n", a="3V3", b="GND"))
    board.part("Zdec", C0603("100n", a="3V3", b="GND"))
    board.part("Zdelay", R0603("1k", a="disable_buf", b="clear_delay"), note="1%")
    board.part("Ztime", C0603("1n", a="clear_delay", b="GND"), note="C0G 10% or better")
