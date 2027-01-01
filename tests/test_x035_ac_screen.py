"""AC-link startup, cable length, timestep and fault controls."""

from dataclasses import replace

import pytest

from design.x035_ac import capture
from design.x035_ac_screen import (
    Trial,
    calibration_bound,
    inrush_ma,
    run,
    score,
    sensitivity,
    transition,
)
from oparroy.dsl import KiCadLibraries

pytestmark = pytest.mark.heavy

_RISE_MIN = 1.3
_RISE_MAX = 2.2
_FALL_MAX = 1.5
_SPREAD_NS = 120
# This regression bound only tracks the modeled shared bias current.
_BIAS_MA = 10


@pytest.mark.parametrize("length", [0.02, 0.05, 0.1, 0.3, 1.0, 3.0])
def test_loopbacks(kicad_libs: KiCadLibraries, length: float) -> None:
    board = capture(kicad_libs)
    cases = [Trial(length, length)]
    if length in (0.02, 0.1, 3.0):
        cases.extend(sensitivity(length))
    for trial in cases:
        result = score(run(board, trial))
        # Reproduce the startup ambiguity. Compare only recovered timing.
        assert _RISE_MIN < result.first_peak < _RISE_MAX
        # Reproduce the counterexample from the imposed 1 ns source.
        assert result.exceeds_output_rating == (trial.rise_ns == 1)
        assert result.mark_min > _FALL_MAX
        assert result.spread_ns < _SPREAD_NS
        assert result.calibration_ns < 2e3 / 48
        assert 0 < result.peak_ma < _BIAS_MA
        assert (
            result.fixed_threshold_ns <= result.shift_100mv_ns <= result.calibration_ns
        )
        if trial == cases[0] and length in (0.02, 0.05, 0.1, 3):
            # The uncorrelated reference traces exhaust the fast-clock budget.
            assert result.capture_reserve_ns < 0
            assert result.shift_100mv_ns < 1e3 / (48 * 1.022)


def test_mixed_lengths(kicad_libs: KiCadLibraries) -> None:
    result = score(run(capture(kicad_libs), Trial(0.1, 3)))
    assert result.spread_ns < _SPREAD_NS


@pytest.mark.parametrize("length", [0.02, 0.05, 0.1, 0.3])
def test_short_line(kicad_libs: KiCadLibraries, length: float) -> None:
    # Resolve sub-ns flight time on the first two edges, including the
    # first negative swing. Check lumped against distributed directly.
    board = capture(kicad_libs)
    case = Trial(length, length, step_ns=min(0.25, 2 * length), stop_ns=3000)
    lumped = run(board, case)
    line = run(board, replace(case, distributed=True))
    for col, tolerance in ((1, 0.001), (5, 0.0001)):
        for extreme in (min, max):
            assert extreme(x[col] for x in lumped) == pytest.approx(
                extreme(x[col] for x in line), abs=tolerance
            )


def test_open_restore(kicad_libs: KiCadLibraries) -> None:
    rows = run(capture(kicad_libs), Trial(0.1, 0.1, open_restore=True))
    assert min(row[1] for row in rows) < 0
    with pytest.raises(ValueError, match="outside buffer"):
        score(rows)


@pytest.mark.parametrize(
    ("high", "signed"),
    [(True, (0.3, 1.95, 1.45, 2.7)), (False, (-2.7, -1.1, -1.6, -0.3))],
)
def test_interior_retrigger(*, high: bool, signed: tuple[float, ...]) -> None:
    samples = [(float(i), v) for i, v in enumerate(signed)]
    with pytest.raises(ValueError, match="retrigger"):
        transition(samples, high=high)
    early, late = transition([samples[0], samples[-1]], high=high)
    assert 0 < early < late < samples[-1][0]


def test_drive_slew(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    fast, _ = sensitivity(0.1)
    # Resolve a 1 ns ramp explicitly and use the distributed 10 cm line.
    case = replace(fast, step_ns=0.04, stop_ns=3000, distributed=True)
    peak = [
        max(row[8] for row in run(board, replace(case, rise_ns=t)))
        for t in (1, 2, 3, 5)
    ]
    assert peak == pytest.approx([70.95, 41.51, 30.02, 20.27], abs=0.5)


def test_loaded_contacts(kicad_libs: KiCadLibraries) -> None:
    """Exercise a heavy probe at each end of both short spans."""
    board = capture(kicad_libs)
    trial = Trial(0.1, 0.1)
    plain = score(run(board, trial))
    loaded = score(run(board, replace(trial, probe_pf=50)))
    assert loaded.spread_ns > plain.spread_ns + 10
    assert loaded.driver_ma > plain.driver_ma


def test_guard_precharge(kicad_libs: KiCadLibraries) -> None:
    """Track model peaks, including charge sharing via the two TX clamps."""
    board = capture(kicad_libs)
    assert inrush_ma(board, 2.7, tracking=False) == pytest.approx(1.095, rel=0.01)
    assert inrush_ma(board, 300, tracking=False) == pytest.approx(33.82, rel=0.01)
    assert inrush_ma(board, 300, tracking=True) == pytest.approx(18.13, rel=0.01)
    assert inrush_ma(board, 3600, tracking=False) == pytest.approx(285.32, rel=0.01)


def test_training_threshold_correlation() -> None:
    # Identical linear falls take 90 ns through the 0.9 V threshold range.
    # Bound a common threshold to one bin, then allow 100 mV movement.
    ramp = [(0.0, -2.0), (200.0, 0.0)]
    assert calibration_bound(ramp, ramp, shift_mv=0) == pytest.approx(1)
    assert calibration_bound(ramp, ramp, shift_mv=100) == pytest.approx(11)
    assert calibration_bound(ramp, ramp, shift_mv=900) == pytest.approx(90)
    # Keep the signs of both possible changes between the two captures.
    late = [(t + 8, v) for t, v in ramp]
    for first, last in ((ramp, late), (late, ramp)):
        assert calibration_bound(first, last, shift_mv=100) == pytest.approx(19)
    with pytest.raises(ValueError, match="missing falling"):
        calibration_bound(ramp, [(0.0, -2.0), (200.0, -0.7)], shift_mv=0)
    with pytest.raises(ValueError, match="invalid threshold"):
        calibration_bound(ramp, ramp, shift_mv=-1)
    with pytest.raises(ValueError, match="invalid threshold"):
        calibration_bound(ramp, ramp, shift_mv=901)
