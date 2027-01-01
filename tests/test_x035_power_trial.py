"""Check loss of discharge, voltage ramp and staged restart independently."""

import math
from dataclasses import replace

import pytest

pytest.importorskip("pcbnew")
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_inrush import Rails
from design.x035_power_trial import FIXED, PULL_UP, Trial, simulate, trials
from design.x035_restart import Branch

pytestmark = pytest.mark.heavy

BANKS = Rails(
    10e-6,
    31.3e-6,
    tuple(Branch(10.3e-6, 0.082 if i == MEASUREMENT_TILE else 0) for i in range(8)),
    0.011,
    0.7,
    1,
    3.2,
)


def test_cut_and_recharge() -> None:
    trial = Trial(FIXED, spacing_ms=None)
    result = simulate(BANKS, trial)
    assert result["residual_max_v"] == pytest.approx((24 + 0.082) * 321e-6, abs=1e-5)
    assert result["branch_peak_a"] == pytest.approx(12.36e-6 * 2700 + 0.01, rel=0.01)
    assert result["final_min_v"] > BANKS.floor_v
    no_path = simulate(BANKS, replace(trial, switch=PULL_UP, injection_a=0))
    assert no_path["residual_max_v"] == pytest.approx(
        no_path["precut_min_v"], abs=0.001
    )
    assert no_path["start_floor_v"] < BANKS.floor_v


def test_staging() -> None:
    cases = trials()
    staged = simulate(BANKS, cases["fixed_heavy"])
    simultaneous = simulate(BANKS, cases["fixed_heavy_all"])
    assert staged["restart_floor_v"] > BANKS.floor_v > simultaneous["restart_floor_v"]
    assert simultaneous["final_min_v"] > BANKS.floor_v
    assert staged["discharge_peak_a"] == pytest.approx(8 * 3.26 / 24, rel=0.01)


def test_timing() -> None:
    trial = trials()["timed_short"]
    row = simulate(BANKS, trial)
    resistance = 150 + 0.082
    base = resistance * trial.injection_a
    predicted = base + (row["precut_min_v"] - base) * math.exp(
        -0.003 / (resistance * 12.36e-6)
    )
    assert row["residual_max_v"] == pytest.approx(predicted, abs=0.002)
