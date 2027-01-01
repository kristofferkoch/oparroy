"""Compare an isolated LED loop against a path back through the cable ground."""

import re
import shutil
import subprocess
from itertools import product

import pytest

from design.segment import SegmentConnector

pytestmark = pytest.mark.heavy

_WIRE = 0.642  # 3 m, docs/cable-reach.md#1-cable-and-model
_FEED = 240
_SOURCE = 50
# Only the two LED loops cross the connector in addition to bus power.
_CONTACTS = tuple(product(range(4), range(3), range(2), range(2), range(2), range(2)))


def _wire(count: int) -> float:
    return _WIRE / count if count else 1e12


def _simulate(deck: str) -> str:
    exe = shutil.which("ngspice")
    if not exe:
        pytest.skip("ngspice not provisioned")
    result = subprocess.run(  # noqa: S603 - fixed ngspice deck
        [exe, "-n", "-b"],
        input=deck,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "Error" not in result.stderr, result.stderr
    return result.stdout


def _sweep(bridge: float) -> list[tuple[float, float, float]]:
    """Stress both TX low with the same 3.3 kΩ local load as the return fault."""
    lines = [
        "* Separate LED loops. LED parameters are a trial load only.",
        "Vbus bus 0 3.3",
        ".model led D(is=1e-24 n=1 rs=15)",
        ".subckt ledloop v g params: feed=0.642 sink=0.642",
        f"Rfeed v an {_FEED}",
        "Rw1 an a {feed}",
        "D1 a k led",
        "Rw2 k cath {sink}",
        f"Rdrive cath g {_SOURCE}",
        ".ends",
    ]
    read = []
    for n, (ng, nv, a4, a5, b8, b7) in enumerate(_CONTACTS):
        v, g = f"v{n}", f"g{n}"
        lines.extend(
            (
                f"Rp{n} bus {v} {_wire(nv)}",
                f"Rg{n} {g} 0 {_wire(ng)}",
                f"Rl{n} {v} {g} 3300",
                f"Xa{n} bus 0 ledloop feed={_wire(a4)} sink={_wire(a5)}",
                f"Xb{n} {v} {g} ledloop feed={_wire(b8)} sink={_wire(b7)}",
                f"Rbridge{n} xa{n}.k {g} {bridge}",
            )
        )
        read.extend(
            (
                f"let rail = v({v})-v({g})",
                f"let ia = v(xa{n}.cath)/{_SOURCE}",
                f"let ib = (v(xb{n}.cath)-v({g}))/{_SOURCE}",
                f"echo case {n} $&rail $&ia $&ib",
            )
        )
    lines.extend((".control", "op", *read, "quit", ".endc", ".end"))
    output = _simulate("\n".join(lines) + "\n")
    rows = re.findall(r"^case (\d+) (\S+) (\S+) (\S+)$", output, re.MULTILINE)
    assert [int(k) for k, *_ in rows] == list(range(len(_CONTACTS))), output
    return [(float(v), float(a), float(b)) for _, v, a, b in rows]


def _check_power(rows: list[tuple[float, float, float]]) -> None:
    resolution = 1e-6
    for (ng, nv, *_), (rail, _, _) in zip(_CONTACTS, rows, strict=True):
        if not ng or not nv:
            assert abs(rail) < resolution, "parasitic power path"


def test_isolated_pairs() -> None:
    pins = SegmentConnector.pin_map
    assert pins["gnd"] == ("2", "4", "6", "8", "10")
    assert (pins["a"], pins["b"]) == ("5", "7")
    assert pins["v3v3"] == ("3", "9")
    rows = _sweep(1e12)
    _check_power(rows)
    for (ng, nv, a4, a5, b8, b7), (_, a, b) in zip(_CONTACTS, rows, strict=True):
        threshold = 2e-3
        assert (a > threshold) == bool(a4 and a5)
        assert (b > threshold) == bool(ng and nv and b8 and b7)
    # Accidental connection of the old receiver pull to local ground.
    shared = _sweep(6800)
    assert shared[_CONTACTS.index((0, 2, 1, 1, 1, 1))][0] == pytest.approx(
        0.966, abs=0.001
    )
    with pytest.raises(AssertionError, match="parasitic power path"):
        _check_power(shared)


def _pulse(v: float, r: float, cap: float) -> dict[str, float]:
    deck = f"""* VDD minus TX, 3 m balanced pair, illustrative receiver LED
Vdiff drive 0 pulse(0 {v} 1u 5n 5n 995n 2u)
Rlaunch drive near {r + _SOURCE}
Cnear near 0 30p
R1 near wire {_WIRE}
Tpair wire 0 endwire 0 Z0=172 TD=13.77n
R2 endwire far {_WIRE}
Cload far 0 {30 + cap}p
D1 far sense led
Vsense sense 0 0
.model led D(is=1e-24 n=1 rs=15)
.tran 0.25n 2.95u
.meas tran earlyon when i(Vsense)=1m rise=1
.meas tran lateon when i(Vsense)=2m rise=last
.meas tran earlyoff when i(Vsense)=2m td=2u fall=1
.meas tran lateoff when i(Vsense)=1m fall=last
.meas tran firston when i(Vsense)=2m rise=1
.meas tran firstoff when i(Vsense)=1m td=2u fall=1
.meas tran peak max i(Vsense)
.meas tran dvmin min v(far)
.meas tran dvmax max v(far)
.meas tran low find i(Vsense) at=1.95u
.end
"""
    return {
        k: float(x)
        for k, x in re.findall(
            r"^(\w+)\s+=\s+([0-9.e+-]+)", _simulate(deck), re.MULTILINE
        )
    }


def _one_crossing(run: dict[str, float]) -> None:
    assert run["lateon"] == run["firston"], "multiple rises"
    assert run["lateoff"] == run["firstoff"], "multiple falls"


def test_loop_edges() -> None:
    runs = [
        _pulse(v, r, c)
        for v, r, c in product((3.201, 3.399), (_FEED * 0.99, _FEED * 1.01), (5, 30))
    ]
    delays = [
        run[key] * 1e9 - (1000 if key.endswith("on") else 2000)
        for run in runs
        for key in ("earlyon", "lateon", "earlyoff", "lateoff")
    ]
    assert min(delays) == pytest.approx(18.50, abs=0.2)
    assert max(delays) == pytest.approx(28.40, abs=0.2)
    assert min(run["low"] for run in runs) == pytest.approx(6.166e-3, abs=1e-6)
    assert max(run["peak"] for run in runs) == pytest.approx(8.446e-3, abs=1e-6)
    assert min(run["dvmin"] for run in runs) == pytest.approx(-0.17666, abs=0.001)
    for run in runs:
        _one_crossing(run)
    for v, r, c in product((3.201, 3.399), (465.3, 474.7), (5, 30)):
        with pytest.raises(AssertionError, match="multiple rises"):
            _one_crossing(_pulse(v, r, c))
