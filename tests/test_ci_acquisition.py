"""Sample the CI measurement ADC through the captured charge bucket."""

import re
import shutil
import subprocess

import pytest

from design.ci_board import capture
from oparroy.dsl import (
    KiCadLibraries,
    annotate,
    apply_annotation,
    parse_value,
    raise_on_errors,
    solve,
)

pytestmark = pytest.mark.heavy


@pytest.fixture
def bucket(kicad_libs: KiCadLibraries) -> tuple[float, float]:
    board = capture(kicad_libs)
    raise_on_errors(solve(board).issues)
    circuit = apply_annotation(board, annotate(board))
    vin = circuit.nets["T6/F8_adc_in"]
    drive = circuit.nets["T6/F8_imeas"]
    assert {p.part.ref for p in vin.pins} == {"R232", "C61", "U101"}
    assert {p.part.ref for p in drive.pins} == {"R232", "U102"}
    assert circuit.parts["U101"].pin("3").net is vin
    assert circuit.parts["U102"].pin("5").net is drive
    cap = circuit.parts["C61"]
    assert {p.net for p in cap.pins} == {vin, circuit.nets["GND"]}
    r, c = circuit.parts["R232"].value, cap.value
    assert isinstance(r, str)
    assert isinstance(c, str)
    return parse_value(r, family="resistor"), parse_value(c, family="capacitor")


def _residual(bucket: tuple[float, float], source: float) -> tuple[float, float]:
    """Measure code error at the sampling capacitor after reconnection."""
    exe = shutil.which("ngspice")
    if not exe:
        pytest.skip("ngspice not provisioned")
    r, c = bucket
    # ADCS7476 input equivalent circuit in datasheets/ADCS7476/notes/facts.md.
    # The 3.3 V step normalizes charge redistribution to a full-scale change.
    deck = f"""CI ADC acquisition
Vdrive drive 0 3.3
Rpath drive vin {r + source}
Cbucket vin 0 {c} ic=3.3
Cpin vin 0 4p ic=3.3
Rswitch vin sample 100
Csample sample 0 26p ic=0
.control
tran 0.1n 450n uic
let residual = (3.3 - v(sample))*4096/3.3
meas tran early find residual at=350n
meas tran late find residual at=400n
quit
.endc
.end
"""
    result = subprocess.run(  # noqa: S603 — resolved ngspice, generated numeric deck
        [exe, "-n", "-b"],
        input=deck,
        text=True,
        capture_output=True,
        check=True,
    )
    samples = dict(re.findall(r"(?m)^(early|late)\s*=\s*([0-9.eE+-]+)", result.stdout))
    return float(samples["early"]), float(samples["late"])


@pytest.mark.parametrize("source", [0, 10])
def test_charge_bucket_settles(bucket: tuple[float, float], source: float) -> None:
    early, late = _residual(bucket, source)
    half_lsb = 0.5
    assert 0 <= late < early < half_lsb


def test_high_source_impedance_misses_budget(bucket: tuple[float, float]) -> None:
    early, late = _residual(bucket, 47)
    half_lsb = 0.5
    assert early > late > half_lsb
