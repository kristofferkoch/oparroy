"""Check the scan-plane model substitutions against the package wiring."""

import pytest

from design.ci_parts import Sn74hc165, Sn74hc595
from design.scan_sim import scan_dut
from oparroy.dsl import DefinitionError, KiCadLibraries, emit_spice


def test_scan_projection(kicad_libs: KiCadLibraries) -> None:
    dut = scan_dut(kicad_libs)
    deck = emit_spice(dut)
    assert (deck.count(" hc595\n"), deck.count(" hc165\n")) == (11, 2)
    assert "XT6_U1 chain_t5 srclk commit oe_n t6_pwr t6_spare1" in deck
    assert "t6_sel t6_3v3n t7_sel t7_3v3n sdi hc165" in deck
    assert "R_OE oe_n 3V3 47k" in deck
    assert "Xrail 3V3 scan_supply" in deck
    pulldowns = [
        line.split()[1]
        for line in deck.splitlines()
        if line.startswith("R") and line.endswith(" 0 47k")
    ]
    assert sorted(pulldowns) == sorted(list(dut.ports)[5:-16])


@pytest.mark.parametrize(
    ("chip", "swap", "error"),
    [
        (Sn74hc595, ("srclr", "oe"), "model requires 3V3"),
        (Sn74hc165, ("clk_inh", "clk"), "model requires GND"),
        (Sn74hc165, ("qh", "qh_n"), "model omits the inverted output"),
    ],
)
def test_model_rejects_changed_straps(
    kicad_libs: KiCadLibraries,
    monkeypatch: pytest.MonkeyPatch,
    chip: type[Sn74hc595 | Sn74hc165],
    swap: tuple[str, str],
    error: str,
) -> None:
    """Swap two physical pins that the fixed-supply model cannot swap."""
    first, second = swap
    pins = chip.pin_map.copy()
    pins[first], pins[second] = pins[second], pins[first]
    monkeypatch.setattr(chip, "pin_map", pins)
    with pytest.raises(DefinitionError, match=error):
        scan_dut(kicad_libs)
