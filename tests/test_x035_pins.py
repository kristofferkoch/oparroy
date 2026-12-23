"""G8R6 physical package and concurrent resource budget."""

import pytest

from design.x035_pins import G8R6, capture
from oparroy.dsl import PinMap, check_pin_map, emit_pin_header


def test_prototype_budget() -> None:
    gpio = capture()
    assert not check_pin_map(gpio)
    assert gpio.reserved_pins == {
        1: "SDI clock",
        28: "SDI data",
        3: "BOOT strap",
        8: "Reset",
    }
    assert {name: pad.pin for name, pad in gpio.assignments.items()} == {
        "rx_a": 12,
        "tx_b": 11,
        "rx_b": 19,
        "tx_a": 18,
        "debug_tx": 25,
        "led_working": 15,
        "led_segments": 16,
        "pot": 10,
        "buzzer": 24,
        "button_a": 13,
        "button_b": 17,
    }
    header = emit_pin_header(gpio, source="test", regenerate="test", title="test")
    assert "15 of 26 GPIO assigned" in header
    for name, channel in {"tx_b": 7, "rx_a": 6, "tx_a": 2, "rx_b": 3}.items():
        assert f"{name}_dma = {channel};" in header
    assert "rx_a_tim2_ch = 4;" in header
    assert "buzzer_tim1_ch = 1;" in header
    assert "pot_adc = 1;" in header


@pytest.mark.parametrize(
    ("pad", "alias"),
    [
        ("PC16", "PC11"),
        ("PC17", "PC10"),
        ("PA12", "PC14"),
        ("PA13", "PC15"),
        ("PB1", "PB5"),
    ],
)
def test_package_alias(pad: str, alias: str) -> None:
    gpio = PinMap(G8R6)
    gpio.reserve(pad, reason="taken")
    gpio.request("out")
    gpio.bind(out=alias)
    (issue,) = check_pin_map(gpio)
    assert "reserved: taken" in str(issue)
