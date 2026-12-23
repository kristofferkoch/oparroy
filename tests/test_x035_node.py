"""Check the X035 local node against its emitted firmware and board interfaces."""

import re
import sys
from typing import TYPE_CHECKING

from design import x035_node
from oparroy.dsl import KiCadLibraries, check, raise_on_errors, solve

if TYPE_CHECKING:
    import pytest


def test_local_power_and_access(kicad_libs: KiCadLibraries) -> None:
    node = x035_node.capture(kicad_libs)
    raise_on_errors(solve(node).issues)
    raise_on_errors(check(node, footprints=kicad_libs))
    flat = node.flatten()

    def pins(name: str) -> set[str]:
        return {f"{p.part.ref}.{p.number}" for p in flat.nets[name].pins}

    assert {"CORE/U1.6", "C1.1", "C2.1", "TP1.1"} <= pins("VDD")
    assert {"CORE/U1.7", "C1.2", "C2.2", "Rboot.2", "TP2.1"} <= pins("GND")
    assert [flat.parts[p].value for p in ("C1", "C2", "Rboot")] == ["100n", "10u", "1k"]
    assert pins("sdi_clock") == {"CORE/U1.1", "TP3.1"}
    assert pins("sdi_data") == {"CORE/U1.28", "TP4.1"}
    assert pins("reset") == {"CORE/U1.8", "TP5.1"}
    assert pins("boot") == {"CORE/U1.3", "TP6.1", "Rboot.1"}
    assert pins("debug_tx") == {"CORE/U1.25", "TP7.1"}
    assert pins("led_working") == {"CORE/U1.15", "SL1/Rw.1"}
    assert pins("led_segments") == {"CORE/U1.16", "SL1/Rs.1"}
    for port in (
        "rx_a",
        "rx_b",
        "tx_a",
        "tx_b",
        "pot",
        "buzzer",
        "button_a",
        "button_b",
    ):
        (pad,) = flat.ports[port].pins
        assert pad.part.ref == "CORE/U1"


def test_header_matches_annotated_pins(
    kicad_libs: KiCadLibraries,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(KiCadLibraries, "from_env", lambda: kicad_libs)
    monkeypatch.setattr(sys, "argv", ["x035_node", "--header"])
    x035_node.main()
    header = capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["x035_node"])
    x035_node.main()
    netlist = capsys.readouterr().out
    assert '(comp (ref "U1")\n      (value "CH32X035G8R6")' in netlist
    assert "rx_a_tim2_ch = 4;" in header
    assert "rx_a_dma = 6;" in header
    assert "rx_b_dma = 3;" in header
    assigned = dict(re.findall(r"constexpr Pad (\w+)\{.*package_pin = (\d+)", header))
    assert set(assigned) == {
        "rx_a",
        "rx_b",
        "tx_a",
        "tx_b",
        "led_working",
        "led_segments",
        "debug_tx",
        "pot",
        "buzzer",
        "button_a",
        "button_b",
    }
    for name, number in assigned.items():
        net = netlist.split(f'(name "{name}")', 1)[1].split("(net (code", 1)[0]
        assert f'(node (ref "U1") (pin "{number}")' in net
