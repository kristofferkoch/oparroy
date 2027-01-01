"""Walk one bit through each physical register and each parallel input."""

import shutil
import subprocess
from pathlib import Path

import pytest

from design.scan_sim import scan_dut
from oparroy.dsl import KiCadLibraries, emit_spice

pytestmark = pytest.mark.heavy

LIB = Path(__file__).resolve().parents[1] / "circuits" / "lib" / "scan_hc.spi"
# Independent wire order from docs/scan-plane.md#3-bit-maps. Keep the spare
# positions so a change in the capture cannot silently move a command.
MEASUREMENT = 6
AUX = [
    "sup_brk_a",
    "sup_shg_a",
    "sup_shv_a",
    "sup_brk_b",
    "sup_shg_b",
    "sup_shv_b",
    "swio_a0",
    "swio_a1",
    "swio_a2",
    "wd_defeat",
    "pot_sel1",
    "btn_a1",
    "btn_b1",
    "pot_sel3",
    "btn_a3",
    "btn_b3",
    "pot_sel5",
    "btn_a5",
    "btn_b5",
    "pot_sel7",
    "btn_a7",
    "btn_b7",
    "-",
    "-",
]
TILE = ["brk_a", "shg_a", "shv_a", "brk_b", "shg_b", "shv_b", "ka_cut", "pwr"]
CONTROL = AUX + [
    f"t{tile}_{bit}" if bit != "-" else "-"
    for tile in range(8)
    for bit in (TILE if tile != MEASUREMENT else ["pwr"] + ["-"] * 7)
]
OUTPUTS = [pin for pin in CONTROL if pin != "-"]
INPUTS = [f"t{i}_{pin}" for i in range(8) for pin in ("sel", "3v3n")]


LAST_CONTROL = len(CONTROL)
LAST_SHIFT = LAST_CONTROL + len(INPUTS)
STOP = LAST_SHIFT + 1 + len(INPUTS) ** 2


def _deck(libs: KiCadLibraries, period: int, release: int) -> str:
    dut = scan_dut(libs)
    assert list(dut.ports) == [
        "sdo",
        "srclk",
        "commit",
        "oe_n",
        "sdi",
        *OUTPUTS,
        *INPUTS,
    ]
    # Latch after each shift through the 595s, then let the bit cross
    # both 165s before loading a new one-hot observe word every 16 clocks.
    observe = range(LAST_SHIFT + 1, STOP, len(INPUTS))
    captures = [*range(1, LAST_CONTROL + 1), *observe]
    pulses = "\n".join(
        f"+ {t - 50}n 3.3 {t - 40}n 0 {t}n 0 {t + 10}n 3.3"
        for t in (i * period + release for i in captures)
    )
    # Change the input inside the load window to exercise transparent load.
    sense = "\n".join(
        f"V{pin} {pin} 0 pulse(0 3.3 {start * period + release - 30}n "
        f"10n 10n {period}n 1m)"
        for pin, start in zip(INPUTS, observe, strict=True)
    )
    return f"""Walking scan bit
{emit_spice(dut, includes=("scan_hc.spi",))}
Xscan sdo clk commit 0 sdi {" ".join(OUTPUTS + INPUTS)} scan_plane
Vsdo sdo 0 pwl(0 3.3 {period + 50}n 3.3 {period + 60}n 0)
Vclk clk 0 pulse(0 3.3 {period}n 10n 10n 40n {period}n)
Vcommit commit 0 pwl(0 3.3
{pulses})
{sense}
.control
save sdi {" ".join(OUTPUTS)}
tran {period // 10}n {STOP * period}n
linearize
set wr_singlescale
wrdata walk.dat sdi {" ".join(OUTPUTS)}
quit
.endc
.end
"""


def _check_walk(deck: str, tmp_path: Path, period: int) -> None:
    spice = shutil.which("ngspice")
    if not spice:
        pytest.skip("ngspice not provisioned")
    shutil.copy(LIB, tmp_path)
    (tmp_path / "walk.cir").write_text(deck, encoding="utf-8")
    subprocess.run([spice, "-b", "walk.cir"], cwd=tmp_path, check=True)  # noqa: S603
    # Sample at 80% of each period before the next shift. Check both logic levels so
    # floating or mid-band outputs cannot masquerade as zeros.
    rows = (tmp_path / "walk.dat").read_text(encoding="ascii").splitlines()
    for tick in range(1, STOP):
        time, sdi, *pins = map(float, rows[10 * tick + 8].split())
        assert time == pytest.approx((tick + 0.8) * period * 1e-9)
        if tick <= LAST_CONTROL:
            for pin, value in zip(OUTPUTS, pins, strict=True):
                expected = 3.3 if pin == CONTROL[tick - 1] else 0
                assert value == pytest.approx(expected, abs=0.3), (
                    f"control {pin} at {tick}"
                )
        elif tick <= LAST_SHIFT:
            assert sdi == pytest.approx(3.3 if tick == LAST_SHIFT else 0, abs=0.3), (
                f"serial link at {tick}"
            )
        else:
            bit, shift = divmod(tick - LAST_SHIFT - 1, 16)
            expected = 3.3 if shift == 15 - bit else 0
            assert sdi == pytest.approx(expected, abs=0.3), f"observe {bit} at {shift}"


# Clock period and delay from shift to COMMIT release, both in ns.
@pytest.mark.parametrize(("period", "release"), [(1000, 600), (250, 100)])
def test_walk(
    kicad_libs: KiCadLibraries, tmp_path: Path, period: int, release: int
) -> None:
    _check_walk(_deck(kicad_libs, period, release), tmp_path, period)


@pytest.mark.parametrize(
    ("original", "fault", "diagnostic"),
    [
        ("oe_n sup_brk_a sup_shg_a", "oe_n sup_shg_a sup_brk_a", "control sup_brk_a"),
        ("XOBS0_U1 chain_t7", "XOBS0_U1 0", "serial link at 104"),
        ("commit t0_sel t0_3v3n", "commit t0_3v3n t0_sel", "observe 0"),
    ],
)
def test_walk_rejects_miswiring(
    kicad_libs: KiCadLibraries,
    tmp_path: Path,
    original: str,
    fault: str,
    diagnostic: str,
) -> None:
    """Swap package pins or break the serial link inside the emitted DUT."""
    deck = _deck(kicad_libs, 250, 100)
    assert deck.count(original) == 1
    with pytest.raises(AssertionError, match=diagnostic):
        _check_walk(deck.replace(original, fault), tmp_path, 250)
