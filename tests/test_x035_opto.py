"""Screen the two stocked SO6 optical receivers for direct UART drive."""

import re
import shutil
import subprocess
from itertools import product
from math import exp

import pytest

# docs/x035-optical-parts.md
_MIN = 3.201
_MAX = 3.399
_LOW = 0.4
_PAIR = 2 * 0.642


def _screen(feed: float) -> None:
    """TLP2361 DC at 25 °C assuming monotone VF and the trial GPIO bounds."""
    assert 1.65 + 0.002 * (1.01 * feed + _PAIR) <= _MIN - _LOW, "weak low"
    assert 1.35 + 0.006 * (0.99 * feed + _PAIR) >= _MAX, "strong low"


def test_direct_drive() -> None:
    _screen(470)
    for feed in (240, 330, 580):
        with pytest.raises(AssertionError, match="low"):
            _screen(feed)
    # A monotone TLP2362 curve through 1.4 V at 7.5 mA and 1.55 V at
    # 10 mA fits the 25 °C row yet defeats the feed at the weak end.
    allowed_vf = _MIN - _LOW - 0.0075 * (240 * 1.01 + _PAIR)
    example_vf = 1.4
    assert allowed_vf < example_vf
    assert _MAX / (240 * 0.99) < 0.040  # noqa: PLR2004 - absolute sink limit


def _pulse(
    exe: str,
    feed: float,
    vf: float,
    swing: float,
    rc: tuple[float, float] | None = None,
) -> dict[str, float]:
    """TLP2361 input model with a 25 °C DC anchor and hypothetical slope."""
    rs = 15
    # Fit one point. This does not determine capacitance vs voltage, N or RS.
    saturation = 0.002 / (exp((vf - 0.002 * rs) / 0.025693) - 1)
    damper = f"Rt far damp {rc[0]}\nCt damp 0 {rc[1]}p" if rc else ""
    deck = f"""* Differential VDD minus TX at 25 C
.temp 25
.options tnom=25
Vdiff drive 0 pulse(0 {swing} 1u 6n 18n 994n 2u)
Rlaunch drive near {feed}
Cnear near 0 30p
R1 near wire 0.642
Tpair wire 0 endwire 0 Z0=172 TD=13.77n
R2 endwire far 0.642
Cload far 0 50p
{damper}
D1 far sense led
Vsense sense 0 0
.model led D(is={saturation} n=1 rs={rs})
.tran 0.25n 2.95u
.meas tran first when i(Vsense)=1.6m rise=1
.meas tran last when i(Vsense)=1.6m rise=last
.meas tran start when i(Vsense)=0.2m rise=1
.meas tran finish when i(Vsense)=1.8m rise=1
.meas tran peak max i(Vsense)
.meas tran settled find i(Vsense) at=1.95u
.meas tran early when i(Vsense)=1.3m rise=1
.meas tran final when i(Vsense)=1.3m rise=last
.end
"""
    result = subprocess.run(  # noqa: S603 - fixed ngspice deck
        [exe, "-n", "-b"], input=deck, text=True, capture_output=True, check=True
    )
    return {
        key: float(v)
        for key, v in re.findall(
            r"^(\w+)\s+=\s+([0-9.e+-]+)", result.stdout, re.MULTILINE
        )
    }


@pytest.mark.heavy
def test_direct_light() -> None:
    exe = shutil.which("ngspice")
    if not exe:
        pytest.skip("ngspice not provisioned")
    cases = list(product((0.99, 1.01), (1.35, 1.65), (_MIN - _LOW, _MAX)))
    plain = [_pulse(exe, 470 * k, vf, swing) for k, vf, swing in cases]
    expected_recrossings = 6
    assert sum(x["first"] != x["last"] for x in plain) == expected_recrossings
    with pytest.raises(AssertionError, match="recross"):
        _single(plain)
    runs = [
        _pulse(exe, 470 * k, vf, swing, rc)
        for (k, vf, swing), rc in product(cases, product((148.5, 151.5), (95.0, 105.0)))
    ]
    _single(runs)
    assert min(x["settled"] for x in runs) == pytest.approx(2.642e-3, abs=1e-6)
    assert max(x["settled"] for x in runs) == pytest.approx(4.276e-3, abs=1e-6)
    assert max(x["peak"] for x in runs) == pytest.approx(4.970e-3, abs=1e-6)
    assert max(x["finish"] - x["start"] for x in runs) == pytest.approx(
        31.98e-9, abs=0.1e-9
    )
    assert min(x["first"] for x in runs) == pytest.approx(1.06967e-6, abs=0.1e-9)
    assert max(x["first"] for x in runs) == pytest.approx(1.10924e-6, abs=0.1e-9)
    assert sum(x["early"] != x["final"] for x in runs) == 1


def _single(runs: list[dict[str, float]]) -> None:
    assert all(x["first"] == x["last"] for x in runs), "recross"
