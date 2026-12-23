"""Single-span feasibility screen. See docs/two-ports.md#receiver-screen."""

import re
import shutil
import subprocess
from itertools import product

import pytest

# Hypotheses, not guaranteed X035, TVS or buffer limits.
_OFFSET = 0.1  # V between cable grounds
_LEAK = 10e-6  # A total at the pull
_PULL = 10_000
_TOL = 0.01
_SERIES = 2 * 470 + 0.642 + 50
_PAD = 0.3  # X035 with VDD held at zero
_FALL = 0.8  # minimum VT- at 3 V
_RISE = 2.0  # maximum VT+ at 3 V


def _pull_window(offset: float, leak: float) -> tuple[float, float]:
    """Nominal ohms for driven high, disconnected low and dead floating TX."""
    available = (3 - offset - _RISE) / _SERIES - leak
    lower = _RISE / (available * (1 - _TOL)) if available > 0 else float("inf")
    upper = min(_PAD - offset, _FALL) / (leak * (1 + _TOL))
    return lower, upper


def test_static_bias() -> None:
    low, high = _pull_window(_OFFSET, _LEAK)
    assert low < _PULL < high
    # Solve the loaded divider independently at each endpoint.
    for sign, current, factor in product((-1, 1), (-_LEAK, _LEAK), (0.99, 1.01)):
        pull = _PULL * factor
        delta = sign * _OFFSET
        assert abs(current * pull - delta) < _PAD
        assert current * pull < _FALL
        for drive in (0, 3):
            rx = (drive + delta + current * _SERIES) * pull / (pull + _SERIES)
            if drive:
                assert rx > _RISE
                # Same bias cannot protect a directly connected dead MCU RX.
                assert rx > _PAD
            else:
                assert rx < _FALL


def test_bias_limits() -> None:
    # The nominal pull fails before every possible pull fails.
    low, high = _pull_window(_OFFSET, 25e-6)
    assert low < high < _PULL
    for offset, leak in ((_PAD, _LEAK), (_OFFSET, 100e-6), (1.0, _LEAK)):
        low, high = _pull_window(offset, leak)
        assert high < low


def _span_ns(ngspice: str, offset: float, leak: float, pull: float) -> dict[str, float]:
    """Measure crossings relative to launch on the loaded 3 m line."""
    deck = f"""* One direction of one cable, referenced to receiver ground
Vin tx 0 pulse({3 + offset} {offset} 1u 5n 5n 995n 2u)
Rout tx launch 520
Cnear launch 0 30p
R1 launch a 0.321
T1 a 0 b 0 Z0=102 TD=14.58n
R2 b far 0.321
Cfar far 0 30p
Rin far rx 470
Cin rx 0 4p
Rpull rx 0 {pull}
Ileak 0 rx {leak}
.tran 0.25n 3u
.meas tran fearly when v(rx)=1.3 fall=1
.meas tran flate when v(rx)={_FALL} fall=1
.meas tran rearly when v(rx)=1.3 td=2u rise=1
.meas tran rlate when v(rx)={_RISE} td=2u rise=1
.print tran v(rx)
.end
"""
    result = subprocess.run(  # noqa: S603 - fixed ngspice deck
        [ngspice, "-n", "-b"], input=deck, capture_output=True, text=True, check=True
    )
    edges = re.findall(
        r"^(fearly|flate|rearly|rlate)\s+=\s+(\S+)", result.stdout, re.MULTILINE
    )
    assert {name for name, _ in edges} == {"fearly", "flate", "rearly", "rlate"}, (
        result.stdout + result.stderr
    )
    samples = re.findall(r"^\d+\s+(\S+)\s+(\S+)", result.stdout, re.MULTILINE)
    fall_start, rise_start = 1e-6, 2e-6
    falling = [float(v) for t, v in samples if fall_start <= float(t) < rise_start]
    rising = [float(v) for t, v in samples if float(t) >= rise_start]
    # A threshold can recross. Check the rebound against minimum hysteresis.
    hysteresis = 0.4
    reversal = max(_reversal(falling), _reversal([-v for v in rising]))
    assert reversal < hysteresis
    assert reversal == pytest.approx(0.122, abs=0.002)
    return {
        name: float(t) * 1e9 - (1000 if name.startswith("f") else 2000)
        for name, t in edges
    }


def _reversal(samples: list[float]) -> float:
    """Maximum rebound from any preceding minimum on a falling edge."""
    minimum = samples[0]
    rebound = 0.0
    for value in samples:
        minimum = min(value, minimum)
        rebound = max(rebound, value - minimum)
    return rebound


def test_loaded_span() -> None:
    ngspice = shutil.which("ngspice")
    if not ngspice:
        pytest.skip("ngspice not provisioned")
    runs = [
        _span_ns(ngspice, offset, leak, _PULL * factor)
        for offset, leak, factor in product(
            (-_OFFSET, _OFFSET), (-_LEAK, _LEAK), (1 - _TOL, 1 + _TOL)
        )
    ]
    early = min(min(run["fearly"], run["rearly"]) for run in runs)
    late = max(max(run["flate"], run["rlate"]) for run in runs)
    assert early == pytest.approx(64.42, abs=0.5)
    assert late == pytest.approx(149.42, abs=0.5)
    allowance_ns = 120
    assert late - early + (5.4 - 2.2) < allowance_ns
