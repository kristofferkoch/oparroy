"""Verify the T0 watchdog feed and the planned power-down sequence."""

from dataclasses import replace

import pytest

from design.x035_tps import WATCHDOG_QUIET_MS, capture, check_override_step
from design.x035_watchdog_cut import Cut, clamp, network, simulate
from oparroy.dsl import KiCadLibraries

_HEADROOM = 0.3


@pytest.mark.heavy
def test_decay(kicad_libs: KiCadLibraries, monkeypatch: pytest.MonkeyPatch) -> None:
    board = capture(kicad_libs)
    net = network(board)
    assert net.rail_f == pytest.approx(10.3e-6)
    assert net.sel_f * net.bleed_ohm == pytest.approx(470e-6)
    assert net.defeat_ohm == pytest.approx(470)
    assert simulate(net, Cut())["peak_v"] == pytest.approx(0.767, abs=0.002)
    assert simulate(net, Cut(held=True))["peak_v"] < _HEADROOM
    stress = Cut(
        wait_ms=WATCHDOG_QUIET_MS,
        start_v=3.4,
        rail_scale=0.5,
        sel_scale=1.2,
        bleed_scale=1.05,
        leak_ua=5,
        load_ohm=330,
    )
    assert simulate(net, stress)["initial_sel_v"] < _HEADROOM
    assert simulate(net, stress)["peak_v"] < _HEADROOM
    assert simulate(net, replace(stress, wait_ms=1))["peak_v"] > _HEADROOM
    assert simulate(net, replace(stress, leak_ua=10))["peak_v"] > _HEADROOM
    monkeypatch.setattr(board.parts["T0/FI1/RWD"], "dnp", True)
    with pytest.raises(ValueError, match="RWD"):
        network(board)


def test_cut_sequence() -> None:
    power = {"T0/POWER_ON"}
    isolate = {"T0/KA_CUT"}
    quiet = power | isolate
    check_override_step(power, quiet, power_good={0})
    check_override_step(quiet, isolate, power_good={0}, watchdog_quiet_ms=3)
    for before, after in ((power, isolate), (quiet, set())):
        with pytest.raises(ValueError, match="isolate"):
            check_override_step(before, after, power_good={0}, watchdog_quiet_ms=3)
    for duration in (0, 2.99, float("nan")):
        with pytest.raises(ValueError, match="discharge"):
            check_override_step(
                quiet, isolate, power_good={0}, watchdog_quiet_ms=duration
            )


@pytest.mark.heavy
def test_abrupt_cut(kicad_libs: KiCadLibraries) -> None:
    net = network(capture(kicad_libs))
    pulse = clamp(net, 0.5, tau_us=24 * net.rail_f * 1e6)
    assert pulse["peak_a"] == pytest.approx(30e-6, abs=1e-6)
    assert pulse["charge_c"] == pytest.approx(3.84e-9, abs=0.05e-9)
    assert pulse["above_1ua_s"] == pytest.approx(308e-6, abs=2e-6)
    assert clamp(net, 0.3, tau_us=500)["peak_a"] == pytest.approx(0, abs=1e-9)
    fast = clamp(net, 0.3, tau_us=33, linear=True)
    assert fast["peak_a"] == pytest.approx(0.99e-3, abs=1e-5)
    assert fast["charge_c"] == pytest.approx(28.6e-9, abs=0.2e-9)
