"""Two-ended cable bias candidate. DC and 3 m pulse screens at 3 V."""

import re
import shutil
import subprocess
from dataclasses import astuple, dataclass, replace
from itertools import product

import pytest

from design.x035_cable import capture
from oparroy.dsl import KiCadLibraries, check, parse_value, raise_on_errors, solve

_RAIL = 3.0
_OFFSET = 0.1
_LEAK = 10e-6
_PAD = 0.3
_FALL = 0.8
_RISE = 2.0
_TOL = (0.99, 1.01)
_DRIVER = 50.0
_CABLE = 0.642


@dataclass(frozen=True)
class _Bias:
    shunt: float
    feed: float
    launch: float
    receive: float
    top: float
    bottom: float


@pytest.fixture
def bias(kicad_libs: KiCadLibraries) -> _Bias:
    """Read the solved parts and check the complete path through each UART."""
    candidate = capture(kicad_libs)
    raise_on_errors(solve(candidate).issues)
    raise_on_errors(check(candidate, footprints=kicad_libs))
    flat = candidate.flatten()

    def pad(ref: str, pin: str) -> str:
        part = flat.parts[ref]
        assert not part.dnp
        net = part.pin(pin).net
        assert net is not None
        return net.name

    def resistor(ref: str, start: str, end: str) -> float:
        assert (pad(ref, "1"), pad(ref, "2")) == (start, end)
        value = flat.parts[ref].value
        assert isinstance(value, str)
        return parse_value(value, family="resistor")

    assert (pad("U1", "5"), pad("U1", "2")) == ("VDD", "GND")
    assert (pad("C1", "1"), pad("C1", "2")) == ("VDD", "GND")
    assert flat.parts["C1"].value == "100n"
    channels = []
    for side, drive, sense, a, y in (
        ("a", "18", "12", "1", "6"),
        ("b", "11", "19", "3", "4"),
    ):
        tx, rx = pad("MCU/CORE/U1", drive), pad("MCU/CORE/U1", sense)
        launch, receive = f"send_{side}", f"receive_{side}"
        gate = pad("U1", a)
        assert (tx, rx, gate) == (f"tx_{side}", f"rx_{side}", f"gate_{side}")
        assert pad("U1", y) == rx
        for name, line in (("Dt", launch), ("Dr", receive)):
            assert (pad(name + side, "1"), pad(name + side, "2")) == (line, "GND")
        assert resistor(f"Rout{side}", rx, "GND") * max(_TOL) * _LEAK < _PAD
        channels.append(
            _Bias(
                resistor(f"Rsh{side}", tx, "GND"),
                resistor(f"Rfeed{side}", "VDD", launch),
                resistor(f"Rt{side}", tx, launch),
                resistor(f"Rr{side}", receive, gate),
                resistor(f"Rup{side}", "VDD", gate),
                resistor(f"Rdn{side}", gate, "GND"),
            )
        )
    assert channels[0] == channels[1]
    return channels[0]


@dataclass(frozen=True)
class _State:
    tx_supply: float
    rx_supply: float
    drive: float | None
    offset: float
    leak: float


def _span(r: _Bias, s: _State) -> tuple[float, float, float]:
    """Return TX and A relative to their own grounds, then the launch potential.

    Use the full leakage bound at TX, both TVSs and A. Equal signs
    bound either voltage because the passive transfer resistances are positive.
    """
    tx_g = 1 / r.shunt
    tx_i = s.leak
    if s.drive is not None:
        tx_g += 1 / _DRIVER
        tx_i += s.drive / _DRIVER
    # Collapse TX at the first TVS, and the gate divider at the receiver.
    rt = 1 / tx_g
    vt = s.offset + tx_i * rt
    rl = 1 / (1 / (rt + r.launch) + 1 / r.feed)
    vl = rl * (vt / (rt + r.launch) + (s.tx_supply + s.offset) / r.feed)
    rg = 1 / (1 / r.top + 1 / r.bottom)
    vg = rg * (s.rx_supply / r.top + s.leak)
    # With current through Rr positive toward the gate, the cable carries
    # one leakage less and the launch Thevenin source two less.
    current = (vl - vg + s.leak * (2 * rl + _CABLE)) / (rl + _CABLE + r.receive + rg)
    line = vl - (current - 2 * s.leak) * rl
    pad = tx_i * rt + (line - vt) * rt / (rt + r.launch)
    return pad, vg + current * rg, line - s.offset


def _screen(bias: _Bias, offset: float) -> dict[str, float]:
    """Minimum margins over independent 1% endpoints, both offset and leakage signs."""
    margins: dict[str, float] = {}

    def keep(name: str, margin: float) -> None:
        margins[name] = min(margins.get(name, float("inf")), margin)

    for corners in product(_TOL, repeat=6):
        r = _Bias(*(a * b for a, b in zip(astuple(bias), corners, strict=True)))
        for d, i in product((-offset, offset), (-_LEAK, _LEAK)):
            disconnected = (_RAIL / r.top + 2 * i) / (1 / r.top + 1 / r.bottom)
            keep("open", min(disconnected, _FALL - disconnected))
            for tx, rx in ((_RAIL, _RAIL), (0.0, _RAIL), (_RAIL, 0.0)):
                for drive in (None, 0.0, tx) if tx else (None,):
                    pad, gate, line = _span(r, _State(tx, rx, drive, d, i))
                    keep("TX", min(_PAD + pad, tx + _PAD - pad))
                    keep("gate", min(gate, 5.5 - gate))
                    if rx:
                        keep(
                            "high" if drive else "low",
                            gate - _RISE if drive else _FALL - gate,
                        )
                    if not tx:
                        keep("TX feed", -line / r.feed)
                    if not rx:
                        keep("RX feed", -gate / r.top)
    return margins


def _require_margins(m: dict[str, float]) -> None:
    for key in ("TX", "gate", "high", "low", "open"):
        assert m[key] > 0, key


def test_split_bias(bias: _Bias) -> None:
    m = _screen(bias, _OFFSET)
    _require_margins(m)
    # A finite reverse current can charge either supply if left floating.
    assert -m["TX feed"] == pytest.approx(24.36e-6, abs=0.01e-6)
    assert -m["RX feed"] == pytest.approx(96.56e-6, abs=0.01e-6)
    with pytest.raises(AssertionError, match="gate"):
        _require_margins(_screen(replace(bias, feed=float("inf")), _OFFSET))
    with pytest.raises(AssertionError, match="TX"):
        _require_margins(_screen(replace(bias, shunt=1e9), _OFFSET))
    with pytest.raises(AssertionError, match="TX"):
        _require_margins(_screen(bias, 2.0))


def _wave(ngspice: str, r: _Bias, d: float, i: float) -> dict[str, float]:
    """Cross-check the DC endpoints and measure the last crossing of each edge."""
    deck = f"""* docs/x035-bias.md#split-bias-trial
Vdrive drive g pulse(3 0 1u 5n 5n 995n 2u)
Voffset g 0 {d}
Vnear near g 3
Vfar far 0 3
Rdriver drive tx {_DRIVER}
Itx g tx {i}
Rsh tx g {r.shunt}
Rt tx launch {r.launch}
Rfeed near launch {r.feed}
Inear g launch {i}
Cnear launch g 30p
R1 launch a {_CABLE / 2}
T1 a 0 b 0 Z0=102 TD=14.58n
R2 b receive {_CABLE / 2}
Ifar 0 receive {i}
Cfar receive 0 30p
Rr receive gate {r.receive}
Rup far gate {r.top}
Rdn gate 0 {r.bottom}
Igate 0 gate {i}
Cin gate 0 4p
.tran 0.5n 2.95u
.meas tran hi find v(gate) at=0.95u
.meas tran lo find v(gate) at=1.95u
.meas tran floor min v(gate)
.meas tran txmin min v(tx)
.meas tran txmax max v(tx)
.meas tran fearly when v(gate)=1.3 fall=1
.meas tran flate when v(gate)={_FALL} fall=last
.meas tran rearly when v(gate)=1.3 td=2u rise=1
.meas tran rlate when v(gate)={_RISE} rise=last
.end
"""
    result = subprocess.run(  # noqa: S603 - fixed ngspice deck
        [ngspice, "-n", "-b"], input=deck, capture_output=True, text=True, check=True
    )
    values = {
        k: float(v)
        for k, v in re.findall(
            r"^(\w+)\s+=\s+([0-9.e+-]+)", result.stdout, re.MULTILINE
        )
    }
    for name, drive in (("hi", _RAIL), ("lo", 0.0)):
        _, gate, _ = _span(r, _State(_RAIL, _RAIL, drive, d, i))
        assert values[name] == pytest.approx(gate, abs=0.001)
    assert values["floor"] > 0
    assert values["txmin"] - d > -_PAD
    assert values["txmax"] - d < _RAIL + _PAD
    return values


def test_split_bias_eye(bias: _Bias) -> None:
    ngspice = shutil.which("ngspice")
    if not ngspice:
        pytest.skip("ngspice not provisioned")
    # Track the earliest crossing, latest crossing and lowest gate
    # from the full 256-case sweep alongside correlated endpoints.
    lo, hi = _TOL
    corners = [
        (lo,) * 6,
        (hi,) * 6,
        (hi, lo, lo, lo, lo, hi),
        (hi, lo, hi, lo, lo, hi),
        (lo, hi, lo, lo, hi, lo),
    ]
    delays = []
    for d, i, factors in product((-_OFFSET, _OFFSET), (-_LEAK, _LEAK), corners):
        r = _Bias(*(v * f for v, f in zip(astuple(bias), factors, strict=True)))
        result = _wave(ngspice, r, d, i)
        delays.extend(result[k] * 1e9 - 1000 for k in ("fearly", "flate"))
        delays.extend(result[k] * 1e9 - 2000 for k in ("rearly", "rlate"))
    allowance_ns = 120
    assert min(delays) == pytest.approx(61.09, abs=0.2)
    assert max(delays) == pytest.approx(153.27, abs=0.2)
    assert max(delays) - min(delays) + 5.4 - 2.2 < allowance_ns
