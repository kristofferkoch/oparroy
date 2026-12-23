"""Supervisor pin-map capture tests — the RP2040 pin table end to end.

The golden headers at tests/golden/supervisor-pins.hpp and
tests/golden/supervisor-pins.py are the proof artifacts, byte-identical
to the firmware-consumed copies at firmware/supervisor/pins.hpp and
firmware/supervisor/pins.py; regenerate all four from the dev shell
with:

    python -m design.supervisor_pins > tests/golden/supervisor-pins.hpp
    python -m design.supervisor_pins > firmware/supervisor/pins.hpp
    python -m design.supervisor_pins --py > tests/golden/supervisor-pins.py
    python -m design.supervisor_pins --py > firmware/supervisor/pins.py
"""

from pathlib import Path

from design.supervisor_pins import (
    REGENERATE,
    REGENERATE_PY,
    SOURCE,
    TITLE,
    capture,
)
from oparroy.dsl import Severity, check_pin_map, emit_pin_header, emit_pin_module

GOLDEN_HPP = Path(__file__).parent / "golden" / "supervisor-pins.hpp"
GOLDEN_PY = Path(__file__).parent / "golden" / "supervisor-pins.py"
FIRMWARE_HPP = Path(__file__).parent.parent / "firmware" / "supervisor" / "pins.hpp"
FIRMWARE_PY = Path(__file__).parent.parent / "firmware" / "supervisor" / "pins.py"

# 22 function requests, no reservations = 22 of 30 GPIO spent;
# GPIO3 and GPIO23..29 (8 of 30) are the spares — the tail of the
# reclaimed debug-transport reservation (settled, DESIGN.md §6: one
# tree-root GPIO instead of eight dedicated RX) and the top block.
# GPIO0..2 left the spare set for the measurement chain's SPI
# (instrumented-ci.md §12).
REQUEST_COUNT = 22
USED_COUNT = 22
GPIO_COUNT = 30


def emit_hpp() -> str:
    return emit_pin_header(capture(), source=SOURCE, regenerate=REGENERATE, title=TITLE)


def emit_py() -> str:
    return emit_pin_module(
        capture(), source=SOURCE, regenerate=REGENERATE_PY, title=TITLE
    )


def test_capture_checks_clean() -> None:
    assert check_pin_map(capture()) == []


def test_budget_lands_at_22_of_30() -> None:
    pin_map = capture()
    assert len(pin_map.requests) == REQUEST_COUNT
    used = len(pin_map.requests) + len(pin_map.reservations)
    assert used == USED_COUNT
    assert pin_map.chip.gpio_count == GPIO_COUNT
    bound = {pad.name for pad in pin_map.assignments.values()}
    spare = {
        pad.name
        for pad in pin_map.chip.gpio_pads
        if pad.name not in bound and pad.name not in pin_map.reservations
    }
    assert spare == {
        "GPIO3",
        "GPIO23",
        "GPIO24",
        "GPIO25",
        "GPIO26",
        "GPIO27",
        "GPIO28",
        "GPIO29",
    }


def test_peripheral_forced_bindings() -> None:
    pads = {name: pad.name for name, pad in capture().assignments.items()}
    # The scan chain rides the SPI0-capable pads so the hardware-SPI
    # option stays open; the rest of the binding follows the pin map's
    # one-PIO-region layout — GPIO4..7 the ring ports (originator pair,
    # then drain pair), GPIO8..13 the taps + SWIO + debug return.
    assert pads["ring_txa"] == "GPIO4"
    assert pads["ring_rxb"] == "GPIO5"
    assert pads["ring_rxa"] == "GPIO6"
    assert pads["ring_txb"] == "GPIO7"
    assert pads["srclk"] == "GPIO18"  # SPI0 SCK
    assert pads["sdo"] == "GPIO19"  # SPI0 TX
    assert pads["sdi"] == "GPIO20"  # SPI0 RX
    assert pads["tap_rx"] == "GPIO8"
    assert pads["tap_tx"] == "GPIO9"
    assert pads["tap_comp"] == "GPIO10"
    assert pads["tap_rx_b"] == "GPIO11"
    assert pads["swio"] == "GPIO12"
    assert pads["dbg_rx"] == "GPIO13"
    assert pads["commit"] == "GPIO21"
    assert pads["oe_n"] == "GPIO22"
    # The pot-override PWM channels extend the PIO region to GPIO14-17
    # (docs/instrumented-ci.md §6: one filtered-PWM channel per input
    # tile, substituted for the pot wiper by the tile's POT_SEL mux).
    assert pads["pot_pwm1"] == "GPIO14"
    assert pads["pot_pwm3"] == "GPIO15"
    assert pads["pot_pwm5"] == "GPIO16"
    assert pads["pot_pwm7"] == "GPIO17"
    # The measurement chain's SPI (instrumented-ci.md §12) takes the
    # other SPI0-capable pads, keeping the hardware-SPI option open.
    assert pads["adc_sdata"] == "GPIO0"  # SPI0 RX
    assert pads["adc_cs"] == "GPIO1"  # SPI0 CSn
    assert pads["adc_sclk"] == "GPIO2"  # SPI0 SCK


def test_hpp_matches_golden() -> None:
    assert emit_hpp() == GOLDEN_HPP.read_text(encoding="utf-8")


def test_py_matches_golden() -> None:
    assert emit_py() == GOLDEN_PY.read_text(encoding="utf-8")


def test_hpp_matches_firmware_copy() -> None:
    assert emit_hpp() == FIRMWARE_HPP.read_text(encoding="utf-8")


def test_py_matches_firmware_copy() -> None:
    assert emit_py() == FIRMWARE_PY.read_text(encoding="utf-8")


def test_hpp_byte_identical_across_runs() -> None:
    assert emit_hpp() == emit_hpp()


def test_py_byte_identical_across_runs() -> None:
    assert emit_py() == emit_py()


def test_hpp_lines_fit_clang_format_columns() -> None:
    # .clang-format's ColumnLimit — LLVM reflows comments, so an
    # over-long line would make the golden clang-format-unstable.
    column_limit = 100
    assert all(len(line) <= column_limit for line in emit_hpp().splitlines())


def test_py_lines_fit_ruff_columns() -> None:
    column_limit = 100
    assert all(len(line) <= column_limit for line in emit_py().splitlines())


def test_no_warnings_means_no_unbound_requests() -> None:
    warnings = [i for i in check_pin_map(capture()) if i.severity is Severity.WARNING]
    assert warnings == []
