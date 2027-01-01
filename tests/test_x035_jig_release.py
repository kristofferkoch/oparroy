"""Probe hold-up after losing the selected supply or sense contact."""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

pytest.importorskip("pcbnew")
from design import x035_full
from oparroy.dsl import Circuit, KiCadLibraries

_LIB = Path("circuits/lib").resolve()
_PAD = 0.3
_FAULT = 40e-6
_MIN_HIGH = 3.0
# 0.1 V of margin at the 0.1 V/µs target fall rate.
_OPEN_LIMIT = 1e-6


@pytest.fixture(scope="module")
def board(kicad_libs: KiCadLibraries) -> Circuit:
    return x035_full.capture(kicad_libs)


def _pin(board: Circuit, key: str, pin: int = 1) -> str:
    net = board.parts[key].pin(str(pin)).net
    assert net
    return net.name


def test_jig_access(board: Circuit) -> None:
    # Physical key is the selected tile-sense pogo, never the requested ID.
    for key, net in (
        ("TPwatch0", "swio_a0"),
        ("TPwatch1", "swio_a1"),
        ("TPwatch2", "swio_a2"),
        ("TPwatchOE", "oe_n"),
        ("TPrun", "sup_run"),
        ("TPground", "GND"),
        ("TPvref", "3V3"),
        ("CLK_GATE/TPclk", "sdi_clock"),
        ("CLK_GATE/TPdata", "swio"),
        ("CLK_GATE/TPenable", "sdi_enable"),
    ):
        assert _pin(board, key) == net
    for i in range(8):
        chip = f"T{i}/CORE/U1"
        rail = _pin(board, f"T{i}/TP1")
        assert rail == _pin(board, chip, 6) == f"T{i}/3V3N"
        assert _pin(board, f"T{i}/TP2") == "GND"
        assert _pin(board, f"T{i}/TP3") == _pin(board, chip, 1)
        data = _pin(board, f"T{i}/TP4")
        assert data == _pin(board, chip, 28) == _pin(board, f"SWIO/RU{i}")
        assert _pin(board, f"SWIO/RU{i}", 2) == rail
        assert board.parts[f"SWIO/RU{i}"].value == "10k"
    assert "SWIO/RUR" not in board.parts


@dataclass(frozen=True)
class _Trial:
    switch_ohm: float = 50
    bleed: str = "10100"
    fall_us: float = 33.0
    cap_pf: int = 120
    leak_ua: int = 5
    detector_ns: int = 55
    release_ns: int = 200
    contact_loss: bool = False


def _deck(t: _Trial) -> str:
    end = 40 + t.fall_us
    low = 3.3 if t.contact_loss else 0
    closed = 0 if t.contact_loss else 3.3
    return f"""* High probe outputs on both wires. Ramp to zero or lift sense.
.include "{_LIB / "x035_interlock.spi"}"
.include "{_LIB / "x035_jig.spi"}"
Vtile rail 0 PWL(0 3.3 40u 3.3 {end}u {low})
Verror pickup rail 0.020
Vcontact ok 0 PWL(0 3.3 40u 3.3 40.001u {closed})
.model pogo sw(ron=0.1 roff=1e12 vt=1.65 vh=0.1)
Scontact pickup sense ok 0 pogo
Vrequest request 0 PWL(0 0 1u 0 1.001u 3.3)
Xjig sense request root probe pg jig_guard slew={t.detector_ns}n release={t.release_ns}n
Vhigh driver 0 3.35
.model tmux sw(ron=4.5 roff=1e12 vt=1.65 vh=0.1)
.model gate sw(ron={t.switch_ohm} roff=1e12 vt=1.65 vh=0.1)
* TMUX1574 and four UMW switches per wire. Lump C and leakage at pad.
Smux1 driver croot probe 0 tmux
Smux2 driver droot probe 0 tmux
Sclk croot cpath root 0 gate
Sdat droot dpath root 0 gate
Rclk cpath clk {3 * t.switch_ohm}
Rdat dpath dat {3 * t.switch_ohm}
Rbleed clk 0 {t.bleed}
Rpull dat rail 10100
Cclock clk 0 {t.cap_pf}p
Cdata dat 0 {t.cap_pf}p
Iclock 0 clk {t.leak_ua}u
Idata 0 dat {t.leak_ua}u
.tran 5n {end + 4}u
.control
run
set wr_singlescale
wrdata fault.dat v(rail) v(clk) v(dat) v(root) v(probe) v(pg)
quit
.endc
.end
"""


@dataclass(frozen=True)
class _Observed:
    root_s: float
    probe_s: float
    clock_v: float
    data_v: float


def _run(tmp_path: Path, trial: _Trial) -> _Observed:
    exe = shutil.which("ngspice")
    assert exe
    deck = tmp_path / "jig.cir"
    deck.write_text(_deck(trial))
    output = tmp_path / "fault.dat"
    output.unlink(missing_ok=True)
    subprocess.run(  # noqa: S603 - pinned simulator, generated bench
        [exe, "-b", deck.name],
        cwd=tmp_path,
        check=True,
        timeout=20,
    )
    rows = [tuple(map(float, line.split())) for line in output.read_text().splitlines()]
    assert rows[-1][0] >= (trial.fall_us + 43) * 1e-6
    # Verify the probe actually drives both outputs immediately before the cut.
    before = next(row for row in reversed(rows) if row[0] < _FAULT)
    assert min(before[2:]) > _MIN_HIGH
    after = [row for row in rows if row[0] >= _FAULT]
    assert max(after[-1][4:]) < _PAD
    return _Observed(
        next(row[0] for row in after if row[4] < _PAD) - _FAULT,
        next(row[0] for row in after if row[5] < _PAD) - _FAULT,
        max(row[2] - row[1] for row in after),
        max(row[3] - row[1] for row in after),
    )


def _check_envelope(result: _Observed) -> None:
    if max(result.clock_v, result.data_v) >= _PAD:
        raise ValueError("pad exceeds rail allowance")
    # Both elements must open before 3.35 V reaches the moving pad ceiling.
    if max(result.root_s, result.probe_s) >= (3.3 - (3.35 - _PAD)) * 10e-6:
        raise ValueError("late isolation")


@pytest.mark.heavy
@pytest.mark.parametrize("resistance", [0.1, 50.0])
def test_release(tmp_path: Path, resistance: float) -> None:
    _check_envelope(_run(tmp_path, _Trial(switch_ohm=resistance)))


def test_lift_sense(tmp_path: Path) -> None:
    lifted = _run(tmp_path, _Trial(contact_loss=True))
    assert max(lifted.root_s, lifted.probe_s) < _OPEN_LIMIT


@pytest.mark.heavy
def test_faults(tmp_path: Path) -> None:
    for trial in (
        _Trial(bleed="1e12", leak_ua=0),
        _Trial(cap_pf=300),
        _Trial(detector_ns=20000),
        _Trial(fall_us=1),
        _Trial(leak_ua=30),
    ):
        result = _run(tmp_path, trial)
        with pytest.raises(ValueError, match="pad exceeds"):
            _check_envelope(result)
    # The root hides a stuck probe path from a pad-only test.
    late = _run(tmp_path, _Trial(release_ns=2000))
    with pytest.raises(ValueError, match="late isolation"):
        _check_envelope(late)
