"""Check both TPS22917 branches against the pin table and stress envelope."""

import pytest

from design.x035_switch import capture, screen
from oparroy.dsl import KiCadLibraries, check, raise_on_errors, solve


@pytest.mark.parametrize("measurement", [False, True])
def test_pinout(kicad_libs: KiCadLibraries, *, measurement: bool) -> None:
    board = capture(kicad_libs, measurement=measurement)
    raise_on_errors(solve(board).issues)
    raise_on_errors(check(board, footprints=kicad_libs))
    out = "F8_sns" if measurement else "3V3N"
    # SLVSDW8B Table 6-1, including the shorted QOD pin.
    switch = board.parts["U1"]
    assert switch.footprint == "Package_TO_SOT_SMD:SOT-23-6"
    assert {p.number: (p.name, p.net.name if p.net else None) for p in switch.pins} == {
        "1": ("VIN", "3V3"),
        "2": ("GND", "GND"),
        "3": ("ON", "POWER_ON"),
        "4": ("CT", "ct"),
        "5": ("QOD", out),
        "6": ("VOUT", out),
    }
    trial = screen(board, qod_ohm=250, injected_a=321e-6)
    assert trial["nominal_on_s"] == pytest.approx(0.0038)
    assert trial["nominal_rise_s"] == pytest.approx(0.0016)
    assert trial["trial_peak_a"] == pytest.approx(0.04097333)
    assert trial["discharge_margin_v"] > 0
    assert screen(board, qod_ohm=300, injected_a=321e-6)["discharge_margin_v"] < 0
    board.parts["CT"].value = "470p"
    assert screen(board, qod_ohm=250, injected_a=321e-6)["branch_margin_a"] < 0


@pytest.mark.parametrize("ref", ["RPW", "U1", "RSH", "CT", "Cin"])
def test_missing_part(kicad_libs: KiCadLibraries, ref: str) -> None:
    board = capture(kicad_libs, measurement=True)
    board.parts[ref].dnp = True
    with pytest.raises(ValueError, match=ref):
        screen(board, qod_ohm=250, injected_a=321e-6)


def test_timing_table(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    with pytest.raises(ValueError, match="discharge"):
        screen(board, qod_ohm=0, injected_a=0)
    board.parts["CT"].value = "100p"
    with pytest.raises(ValueError, match="timing"):
        screen(board, qod_ohm=250, injected_a=0)
