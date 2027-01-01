"""Verify the transaction bench rejects faults at the intended measurement."""

import shutil
import subprocess
from pathlib import Path

import pytest

from design.scan_sim import scan_dut
from oparroy.dsl import KiCadLibraries, emit_spice

REPO = Path(__file__).resolve().parents[1]
BENCH = "scan-plane/tb_scan.cir"
MODEL = "lib/scan_hc.spi"
STARTUP = "FAIL startup or atomic control updates"

pytestmark = [
    pytest.mark.heavy,
    pytest.mark.skipif(
        shutil.which("ngspice") is None, reason="ngspice not provisioned"
    ),
]


@pytest.mark.parametrize(
    "case",
    [
        (MODEL, "Sa qa va ref oe_n", "Sa qa va ref 0", STARTUP),
        (MODEL, "astore_a sa latch", "astore_a sa shift", STARTUP),
        (BENCH, "3.3-v(pwr6)", "3.3", "FAIL frame=3 "),
        (BENCH, "3.3-v(ka0)", "3.3", "FAIL frame=4 "),
        (BENCH, "Iback 0 rail6", "Iback 0 vdd", "FAIL frame=5 "),
        (BENCH, "frame * 110u", "frame * 1m", "FAIL invalid SDI"),
    ],
)
def test_transaction_guard(
    kicad_libs: KiCadLibraries,
    tmp_path: Path,
    case: tuple[str, str, str, str],
) -> None:
    """Reject only the expected failure, never a simulator or syntax error."""
    source, original, fault, diagnostic = case
    for name in (BENCH, MODEL):
        target = tmp_path / name
        target.parent.mkdir()
        text = (REPO / "circuits" / name).read_text(encoding="utf-8")
        if name == source:
            assert text.count(original) == 1
            text = text.replace(original, fault)
        target.write_text(text, encoding="utf-8")
    dut = tmp_path / "scan-plane.cir"
    dut.write_text(
        emit_spice(scan_dut(kicad_libs), includes=("../lib/scan_hc.spi",)),
        encoding="utf-8",
    )
    run = subprocess.run(  # noqa: S603 — project simulation runner
        [REPO / "scripts/sim-run", tmp_path / "work", tmp_path / BENCH, dut],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1, run.stdout + run.stderr
    assert diagnostic in run.stdout, run.stdout + run.stderr
