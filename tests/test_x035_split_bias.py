"""Two-ended cable bias candidate. DC and 3 m pulse screens at 3 V."""

import re
import shutil
import subprocess
from dataclasses import astuple, dataclass, replace
from itertools import product
from math import exp, log

import pytest

from design.segment import SegmentConnector
from design.x035_cable import capture
from oparroy.dsl import KiCadLibraries, check, parse_value, raise_on_errors, solve

_OUTPUT_PULL = 10_000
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
        assert resistor(f"Rout{side}", rx, "GND") == _OUTPUT_PULL
        assert _OUTPUT_PULL * max(_TOL) * _LEAK < _PAD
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


@pytest.mark.heavy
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


def _pair(r: _Bias) -> str:
    """One neighbour, opposite data directions. Local TX floats, remote TX drives."""
    return f"""
.subckt pair v g src drive params: send=0.642 recv=0.642
Rsh local g {r.shunt}
Rt local near {r.launch}
Rfeed v near {r.feed}
Rc1 near far {{send}}
Rr far gate {r.receive}
Rup src gate {r.top}
Rdn gate 0 {r.bottom}
Rdriver drive remote {_DRIVER}
Rsh2 remote 0 {r.shunt}
Rt2 remote tx {r.launch}
Rfeed2 src tx {r.feed}
Rc2 tx rx {{recv}}
Rr2 rx sense {r.receive}
Rup2 v sense {r.top}
Rdn2 sense g {r.bottom}
.ends
"""


def _run_spice(deck: str) -> str:
    exe = shutil.which("ngspice")
    if not exe:
        pytest.skip("ngspice not provisioned")
    result = subprocess.run(  # noqa: S603 - fixed local model
        [exe, "-n", "-b"], input=deck, capture_output=True, text=True, check=True
    )
    assert "Error" not in result.stderr, result.stderr
    return result.stdout


def _contacts(r: _Bias) -> dict[tuple[int, ...], tuple[float, float, float]]:
    """Group equal parallel conductors. Idle second connector and UNREG open."""
    deck = ["* Partial connector faults", _pair(r), "Vs src 0 3.3"]
    reads = []
    cases = list(product(range(6), range(3), range(2), range(2), range(2)))
    for k, (grounds, power, send, receive, high) in enumerate(cases):
        g, v = f"g{k}", f"v{k}"
        drive = "src" if high else "0"
        wires = f"send={_wire(send)} recv={_wire(receive)}"
        deck.extend(
            (
                f"X{k} {v} {g} src {drive} pair {wires}",
                f"Rpower{k} src {v} {_wire(power)}",
                f"Rreturn{k} {g} 0 {_wire(grounds)}",
                f"Rload{k} {v} {g} 3300",
            )
        )
        reads.extend(
            (
                f"let rail = v({v})-v({g})",
                f"let pad = v(x{k}.local)-v({g})",
                f"let gate = v(x{k}.sense)-v({g})",
                f"echo case {k} $&rail $&pad $&gate",
            )
        )
    deck.extend((".control", "op", *reads, "quit", ".endc", ".end"))
    rows = _run_spice("\n".join(deck) + "\n")
    results = {}
    for line in rows.splitlines():
        if line.startswith("case "):
            _, index, supply, pad, gate = line.split()
            results[cases[int(index)]] = (float(supply), float(pad), float(gate))
    assert results.keys() == set(cases)
    return results


def _wire(count: int) -> float:
    return _CABLE / count if count else 1e12


def _limits(row: tuple[float, float, float]) -> None:
    supply, pad, gate = row
    assert -_PAD <= pad <= supply + _PAD, "TX"
    gate_min, gate_max = -0.5, 6.5
    assert gate_min <= gate <= gate_max, "buffer"


@pytest.mark.heavy
def test_return_faults(bias: _Bias) -> None:
    pins = SegmentConnector.pin_map
    assert pins["gnd"] == ("2", "4", "6", "8", "10")
    assert pins["v3v3"] == ("3", "9")
    assert (pins["a"], pins["b"]) == ("5", "7")
    rows = _contacts(bias)
    for (grounds, power, _, _, _), row in rows.items():
        if grounds and power:
            _limits(row)
    full = rows[5, 2, 1, 1, 0]
    assert full[0] == pytest.approx(3.3, abs=0.001)
    for send in (0, 1):
        fault = rows[0, 2, send, 1, 0]
        with pytest.raises(AssertionError, match="buffer"):
            _limits(fault)
    assert rows[0, 2, 1, 1, 0][2] == pytest.approx(-1.681, abs=0.001)
    assert rows[0, 2, 0, 1, 0][2] == pytest.approx(-1.995, abs=0.001)
    with pytest.raises(AssertionError, match="TX"):
        _limits((0, _PAD + 0.001, 0))
    gate_min = -0.5
    assert {k for k, (_, _, gate) in rows.items() if gate < gate_min} == {
        (0, n, send, 1, 0) for n, send in product((1, 2), (0, 1))
    }


def _bank(libs: KiCadLibraries) -> float:
    trial = capture(libs)
    raise_on_errors(solve(trial).issues)
    caps = [
        parse_value(p.value, family="capacitor")
        for p in trial.flatten().parts.values()
        if not p.dnp
        and p.symbol.ref == "Device:C"
        and isinstance(p.value, str)
        and {pin.net.name for pin in p.pins if pin.net} == {"VDD", "GND"}
    ]
    return sum(caps)


def _charge(r: _Bias, voltage: float) -> float:
    """Both neighbours idle high, local TX pads floating, common ground."""
    _, _, line = _span(r, _State(voltage, 3.3, None, 0, 0))
    _, gate, _ = _span(r, _State(3.3, voltage, 3.3, 0, 0))
    return 2 * ((line - voltage) / r.feed + (gate - voltage) / r.top)


@pytest.mark.heavy
def test_floating_cut(bias: _Bias, kicad_libs: KiCadLibraries) -> None:
    bank = _bank(kicad_libs)
    assert bank == pytest.approx(10.2e-6)
    deck = f"""* Release a discharged rail, cut a charged rail and repeat with a shunt
{_pair(bias)}
Vsrc src 0 3.3
X1 up 0 src src pair
X2 up 0 src src pair
X3 down 0 src src pair
X4 down 0 src src pair
X5 shunted 0 src src pair
X6 shunted 0 src src pair
Cup up 0 {bank} ic=0
Cdown down 0 {bank} ic=3.3
Cshunted shunted 0 {bank} ic=3.3
Rdischarge shunted 0 250
.tran 20u 400m uic
.meas tran upend find v(up) at=400m
.meas tran downend find v(down) at=400m
.meas tran shuntend find v(shunted) at=400m
.meas tran released when v(up)=0.1 rise=1
.meas tran discharged when v(shunted)=0.1 fall=1
.end
"""
    result = {
        k: float(v)
        for k, v in re.findall(
            r"^(\w+)\s+=\s+([0-9.e+-]+)", _run_spice(deck), re.MULTILINE
        )
    }
    current = _charge(bias, 0)
    conductance = current - _charge(bias, 1)
    final = current / conductance
    assert final == pytest.approx(0.84671, abs=1e-5)
    for name, initial in (("upend", 0), ("downend", 3.3)):
        expected = final + (initial - final) * exp(-0.4 * conductance / bank)
        assert result[name] == pytest.approx(expected, abs=1e-5)
    assert result["shuntend"] == pytest.approx(
        current / (conductance + 1 / 250), abs=1e-5
    )
    assert result["released"] == pytest.approx(
        -bank / conductance * log(1 - 0.1 / final), abs=1e-6
    )
    assert result["discharged"] == pytest.approx(10.205e-3, abs=1e-6)


def _feed_bounds(bias: _Bias) -> tuple[float, float]:
    """Maximize each feed separately at VDD=0, including unplugged contacts."""
    tx = rx = 0.0
    for corners in product(_TOL, repeat=6):
        r = _Bias(*(a * b for a, b in zip(astuple(bias), corners, strict=True)))
        tx = max(tx, (2 * r.shunt + r.launch) * _LEAK / (r.shunt + r.launch + r.feed))
        rx = max(rx, 2 * r.bottom * _LEAK / (r.bottom + r.top))
        for rail, delta in product((0.0, 3.201, 3.399), (-_OFFSET, _OFFSET)):
            _, _, line = _span(r, _State(0, rail, None, delta, _LEAK))
            tx = max(tx, line / r.feed)
            for drive in (None, 0.0, rail) if rail else (None,):
                _, gate, _ = _span(r, _State(rail, 0, drive, delta, _LEAK))
                rx = max(rx, gate / r.top)
    return tx, rx


def _discharge(bank: float, current: float, ohms: float) -> float:
    """Upper bound on seconds to the off-state screen with a switched shunt."""
    floor = current * ohms
    target = 0.1
    assert floor < target, "backfeed"
    return ohms * bank * log((3.399 - floor) / (target - floor))


def test_discharge_target(bias: _Bias, kicad_libs: KiCadLibraries) -> None:
    tx, rx = _feed_bounds(bias)
    assert tx == pytest.approx(26.494e-6, abs=1e-9)
    assert rx == pytest.approx(108.899e-6, abs=1e-9)
    bank = _bank(kicad_libs) * 1.2
    current = 2 * (tx + rx) + 50e-6
    assert _discharge(bank, current, 250) == pytest.approx(15.672e-3, abs=1e-6)
    with pytest.raises(AssertionError, match="backfeed"):
        _discharge(bank, current, 330)


def _check_output_fall(seconds: float, load: float) -> None:
    """Assume Y releases at 1.65 V and stays high impedance during a linear fall."""
    pull = _OUTPUT_PULL * max(_TOL)
    off = _LEAK * pull
    # The exponential minus the linear rail is convex. Its maximum
    # occurs at release (zero) or when VDD reaches zero.
    final = off + (1.65 - off) * exp(-seconds / (pull * load))
    assert final <= _PAD, "stored charge"


def test_output_ramp() -> None:
    for load in (10e-12, 50e-12, 100e-12):
        _check_output_fall(2.1e-6, load)
        with pytest.raises(AssertionError, match="stored charge"):
            _check_output_fall(0.2e-6, load)
    # A monotone rise from discharged Y with both signs of leakage stays
    # between these DC limits until active drive, under the same hypothesis.
    assert max(_TOL) * _OUTPUT_PULL * _LEAK < _PAD
    # No fixed shunt meets both our disabled-leakage budget and the
    # light-load VOH test current across the trial live range.
    light_load = 100e-6
    high_min = 3.399 - 0.1
    assert high_min / (light_load * min(_TOL)) > _PAD / (_LEAK * max(_TOL))
