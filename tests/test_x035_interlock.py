"""Drive the captured X035 debug selector from the candidate probe interlock."""

import shutil
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

pytest.importorskip("pcbnew")
from design import x035_full
from design.x035_debug import Phase, check_trace
from oparroy.dsl import Circuit, KiCadLibraries

_HIGH = 3.3
_NS = 1e-9
_STEP_NS = 50
_TILES = range(8)
_LOCK = Path("circuits/lib/x035_interlock.spi").resolve()


@pytest.fixture(scope="module")
def board(kicad_libs: KiCadLibraries) -> Circuit:
    return x035_full.capture(kicad_libs)


def _net(board: Circuit, part: str, pad: int) -> str:
    device = board.parts[part]
    assert not device.dnp
    net = device.pin(pad).net
    assert net
    return net.name


def _selector(board: Circuit) -> list[str]:
    # Exercise the complete switched network rather than computing paths
    # from the address. Weak diagnostic loads make open leaves observable.
    lines = [
        ".model path sw(ron=50 roff=1e9 vt=1.65 vh=0.1)",
        "Vcc vcc 0 3.3",
        "Rclk vcc sdi_clock 50",
        "Rdata swio 0 50",
    ]
    for tile in _TILES:
        core = f"T{tile}/CORE/U1"
        clock, data = _net(board, core, 1), _net(board, core, 28)
        rail = _net(board, core, 6)
        assert _net(board, f"T{tile}/TP1", 1) == rail == f"T{tile}/3V3N"
        assert _net(board, f"T{tile}/TP3", 1) == clock
        assert _net(board, f"T{tile}/TP4", 1) == data
        ref = f"SWIO/RU{tile}"
        assert _net(board, ref, 1) == data
        assert _net(board, ref, 2) == rail
        lines.extend(
            [
                f"Rclock{tile} {clock} 0 100k",
                f"Rleaf{tile} vcc {data} {board.parts[ref].value}",
            ]
        )
    for index, (ref, part) in enumerate(board.parts.items()):
        if not ref.startswith(("CLK/SW", "SWIO/SW", "CLK_GATE/SW")):
            continue
        assert part.value == "74LVC1G3157"
        high, ground, low, common, vcc, select = (
            _net(board, ref, pad) for pad in range(1, 7)
        )
        assert ground == "GND"
        assert vcc == "3V3"
        lines.extend(
            [
                f"S{index}hi {common} {high} {select} 0 path",
                f"S{index}lo {common} {low} vcc {select} path",
            ]
        )
    return lines


@dataclass(frozen=True)
class _Inputs:
    address: int
    request: bool = False
    run: bool = True
    pg: bool = True
    oe_n: bool = False


def _sequence(target: int) -> list[_Inputs]:
    idle = _Inputs(target)
    on = replace(idle, request=True)
    phases = [idle]
    for fault in [
        replace(on, pg=False),
        replace(on, run=False),
        replace(on, oe_n=True),
    ]:
        # Restore healthy inputs with stale request high before rearming.
        phases.extend((on, fault, on, idle))
    for address in _TILES:
        if address != target:
            wrong = replace(idle, address=address)
            phases.extend((wrong, replace(wrong, request=True), on, idle))
    phases.extend((on, on, idle))
    return phases


def _drive(key: str, levels: list[bool]) -> str:
    points = [f"0 {_HIGH * levels[0]}"]
    for i, value in enumerate(levels[1:], start=1):
        if value != levels[i - 1]:
            t = i * _STEP_NS
            points.extend((f"{t}n {_HIGH * (not value)}", f"{t + 1}n {_HIGH * value}"))
    return f"V{key} {key} 0 PWL({' '.join(points)})"


def _bench(board: Circuit, target: int, sequence: list[_Inputs]) -> str:
    assert _net(board, "CLK_GATE/TPenable", 1) == "sdi_enable"
    assert _net(board, "CLK_GATE/TPclk", 1) == "sdi_clock"
    pull = "CLK_GATE/Rdisable"
    assert _net(board, pull, 1) == "sdi_enable"
    assert _net(board, pull, 2) == "GND"
    lines = [
        "* X035 root interlock",
        f'.include "{_LOCK}"',
        (
            "Xguard request run pg oe_n key0 key1 key2 swio_a0 swio_a1 swio_a2 "
            "sdi_enable x035_interlock"
        ),
        f"Roff sdi_enable 0 {board.parts[pull].value}",
        *_selector(board),
        _drive("request", [p.request for p in sequence]),
        _drive("run", [p.run for p in sequence]),
        _drive("pg", [p.pg for p in sequence]),
        _drive("oe_n", [p.oe_n for p in sequence]),
    ]
    for bit in range(3):
        lines.append(f"Vkey{bit} key{bit} 0 {_HIGH * ((target >> bit) & 1)}")
        lines.append(
            _drive(f"swio_a{bit}", [bool(p.address & (1 << bit)) for p in sequence])
        )
    nodes = [_net(board, f"T{i}/CORE/U1", pad) for pad in (1, 28) for i in _TILES]
    lines.extend(
        [
            f".tran 1n {len(sequence) * _STEP_NS}n",
            ".control",
            "run",
            "set wr_singlescale",
            "wrdata paths.dat v(sdi_enable) " + " ".join(f"v({n})" for n in nodes),
            "quit",
            ".endc",
            ".end",
        ]
    )
    return "\n".join(lines) + "\n"


def _logic(voltage: float) -> bool:
    assert voltage < _HIGH / 4 or voltage > 3 * _HIGH / 4
    return voltage > _HIGH / 2


@pytest.mark.parametrize("target", _TILES)
def test_power_interlock(board: Circuit, target: int, tmp_path: Path) -> None:
    exe = shutil.which("ngspice")
    assert exe
    sequence = _sequence(target)
    proc = subprocess.run(  # noqa: S603 - pinned simulator, repository capture
        [exe, "-n", "-b"],
        input=_bench(board, target, sequence),
        text=True,
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )
    output = tmp_path / "paths.dat"
    assert output.exists(), proc.stderr
    samples = [
        list(map(float, line.split())) for line in output.read_text().splitlines()
    ]
    observed = []
    expected = False
    for index, stimulus in enumerate(sequence):
        when = (index + 0.75) * _STEP_NS * _NS
        time, enable, *pins = min(samples, key=lambda row: abs(row[0] - when))
        assert abs(time - when) < _NS
        assert len(pins) == 2 * len(_TILES)
        clock = sum(1 << i for i in _TILES if _logic(pins[i]))
        data = sum(1 << i for i in _TILES if not _logic(pins[i + len(_TILES)]))
        fresh = stimulus.request and not sequence[index - 1].request
        ready = stimulus.pg and stimulus.run and not stimulus.oe_n
        expected = (
            (fresh or expected)
            and stimulus.request
            and ready
            and stimulus.address == target
        )
        assert _logic(enable) == expected, (index, stimulus)
        observed.append(
            Phase(
                stimulus.address,
                enable=_logic(enable),
                reset=not stimulus.run or stimulus.oe_n,
                power_good=1 << target if stimulus.pg else 0,
                clock_paths=clock,
                data_paths=data,
            )
        )
    check_trace(observed)
