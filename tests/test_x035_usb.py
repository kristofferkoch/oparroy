"""Check active-high candidate wiring, current accounting and inrush controls."""

from __future__ import annotations

from itertools import permutations
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("pcbnew")
from boards.ci.x035_integrated_route import placement
from design.ci_restart import capacitance
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_tps import capture, check_override_step
from design.x035_usb import budget, inventory, plug
from oparroy.dsl import KiCadLibraries, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@pytest.fixture(scope="module")
def tps(kicad_libs: KiCadLibraries) -> Circuit:
    board = capture(kicad_libs)
    raise_on_errors(solve(board).issues)
    return board


def test_switches(tps: Circuit, kicad_libs: KiCadLibraries) -> None:
    for i in range(8):
        control = f"T{i}/POWER_ON"
        out = f"T{i}/F8_sns" if i == MEASUREMENT_TILE else f"T{i}/3V3N"
        assert f"T{i}/PWR" not in tps.nets
        part = tps.parts[f"Xswitch{i}"]
        assert part.value == "TPS22919DCKR"
        assert part.footprint
        assert kicad_libs.exists(part.footprint)
        assert [part.pin(k).net for k in range(1, 7)] == [
            tps.nets["3V3"],
            tps.nets["GND"],
            tps.nets[control],
            None,
            tps.nets[out],
            tps.nets[out],
        ]
        assert sorted(str(p.part.value) for p in tps.nets[control].pins) == [
            "10k",
            "74HC595",
            "TPS22919DCKR",
        ]
        assert tps.parts[f"XidlePower{i}"].pin(2).net is tps.nets["GND"]
    assert capacitance(tps, "3V3") == pytest.approx(39.3e-6)
    assert capacitance(tps, "5V") == pytest.approx(10e-6)
    assert [tps.parts["T6/FI1/RSH"].pin(i).net for i in (1, 2)] == [
        tps.nets["T6/F8_sns"],
        tps.nets["T6/3V3N"],
    ]


def test_sinks(tps: Circuit) -> None:
    gates = set()
    for i in range(16):
        part = tps.parts[f"Xsink{i}"]
        assert part.value == "2SK3018"
        gate = part.pin(1).net
        assert gate
        assert part.pin(2).net is tps.nets["GND"]
        gates.add(gate.name)
        assert sorted(str(p.part.value) for p in gate.pins) == [
            "10k",
            "2SK3018",
            "74HC595",
        ]
        assert tps.parts[f"XidleSink{i}"].pin(2).net is tps.nets["GND"]
        if gate.name.endswith("/RESET_ASSERT"):
            assert part.pin(3).net is tps.nets[gate.name.split("/")[0] + "_reset"]
    assert gates == {f"T{i}/RESET_ASSERT" for i in range(8)} | {
        f"T{i}/BTN_{j}" for i in (1, 3, 5, 7) for j in "AB"
    }


def test_budget(tps: Circuit, monkeypatch: pytest.MonkeyPatch) -> None:
    counts = inventory(tps)
    assert sum(budget(counts, "write").values()) == pytest.approx(76.677, abs=0.001)
    monkeypatch.setattr(tps.parts["Xswitch0"], "dnp", True)
    with pytest.raises(ValueError, match="inventory"):
        inventory(tps)


def test_attach() -> None:
    hard, soft = [
        plug(10e-6, 39.3e-6, 76.677, ramp_ms=1, ceiling_ma=500, soft_ms=ms)
        for ms in (0, 10)
    ]
    assert hard["peak_a"] > 0.25 > soft["peak_a"]  # noqa: PLR2004
    assert hard["steady_a"] == pytest.approx(soft["steady_a"])
    assert soft["rail_14ms_v"] > 3.2  # noqa: PLR2004


def _power_masks(board: Circuit, indices: tuple[int, ...]) -> None:
    """Shift a power-only frame through the captured 595s with ideal logic levels."""
    oe = board.nets["oe_n"]
    pull = board.parts["PLANE/R_OE"]
    assert not pull.dnp
    assert pull.value == "1k"
    assert pull.pin(1).net is oe
    assert pull.pin(2).net is board.nets["3V3"]
    assert board.parts["SUP/U1"].pin(34).net is oe
    serial = board.nets["sdo"]
    outputs = []
    for _ in range(11):
        (stage,) = [
            pin.part
            for pin in serial.pins
            if pin.number == "14" and pin.part.value == "74HC595"
        ]
        assert not stage.dnp
        assert stage.pin(13).net is oe
        assert stage.pin(10).net is board.nets["3V3"]
        outputs.extend(stage.pin(n).net for n in (15, 1, 2, 3, 4, 5, 6, 7))
        serial = stage.pin(9).net
        assert serial is not None
    assert len(set(outputs)) == len(outputs)
    switches = []
    for i in range(8):
        switch = board.parts[f"Xswitch{i}"]
        bias = board.parts[f"XidlePower{i}"]
        assert not switch.dnp
        assert not bias.dnp
        assert bias.value == "10k"
        assert bias.pin(1).net is switch.pin(3).net
        idle = bias.pin(2).net
        assert idle in (board.nets["GND"], board.nets["3V3"])
        switches.append((outputs.index(switch.pin(3).net), idle))
    for mask in range(256):
        frame = [False] * 104
        for i, bit in enumerate(indices):
            frame[bit] = bool(mask & (1 << i))
        latched = frame[::-1][: len(outputs)]
        for disabled in (False, True):
            enabled = [
                idle is board.nets["3V3"] if disabled else latched[pos]
                for pos, idle in switches
            ]
            expected = [not disabled and bool(mask & (1 << i)) for i in range(8)]
            assert enabled == expected, (mask, disabled)


def test_power_masks(tps: Circuit, monkeypatch: pytest.MonkeyPatch) -> None:
    # Zero-based TX clocks in tile order for this capture, before rerouting.
    indices = (79, 71, 61, 43, 39, 31, 23, 95)
    _power_masks(tps, indices)
    with pytest.raises(AssertionError):
        _power_masks(tps, indices[::-1])
    monkeypatch.setattr(tps.parts["XidlePower0"], "dnp", True)
    with pytest.raises(AssertionError):
        _power_masks(tps, indices)


@pytest.mark.parametrize("tile", [0, 1, 3, 5, 7])
def test_override_steps(tile: int) -> None:
    override = "T0/WD_DEFEAT" if tile == 0 else f"T{tile}/POT_SEL"
    power = {f"T{tile}/POWER_ON"}
    active = power | {override}
    off: set[str] = set()
    good = {tile}
    off_tiles: set[int] = set()
    check_override_step(None, off, power_good=off_tiles)
    check_override_step(off, power, power_good=off_tiles)
    check_override_step(power, active, power_good=good)
    check_override_step(active, power, power_good=good)
    if tile == 0:
        with pytest.raises(ValueError, match="isolate"):
            check_override_step(power, off, power_good=good)
    else:
        for quiet in (0, 5.99, float("inf"), float("nan")):
            with pytest.raises(ValueError, match="PWM"):
                check_override_step(power, off, power_good=good, pwm_quiet_ms=quiet)
        check_override_step(power, off, power_good=good, pwm_quiet_ms=6)
    for stale in (power, active, {override}):
        with pytest.raises(ValueError, match="all-zero"):
            check_override_step(None, stale, power_good=good)
    with pytest.raises(ValueError, match="disconnect"):
        check_override_step(active, off, power_good=good)
    for before, after, rails in (
        (off, active, good),
        (power, {override}, good),
        (power, active, set(range(8)) - good),
    ):
        with pytest.raises(ValueError, match="qualified"):
            check_override_step(before, after, power_good=rails)


def _uart_target(board: Circuit, address: int) -> int:
    """Follow three selected 3157 throws independently of programmer inhibit."""
    signal = board.parts["SUP/U1"].pin(16).net
    selects = {board.nets[f"swio_a{i}"]: 1 << i for i in range(3)}
    for _ in range(3):
        assert signal is not None
        assert len(signal.pins) == 2  # noqa: PLR2004 — no other pull or driver
        (switch,) = (
            pin.part
            for pin in signal.pins
            if pin.number == "4" and pin.part.value == "74LVC1G3157"
        )
        assert not switch.dnp
        assert switch.pin(5).net is board.nets["3V3"]
        assert switch.pin(2).net is board.nets["GND"]
        select = switch.pin(6).net
        assert select is not None
        signal = switch.pin(1 if address & selects[select] else 3).net
    assert signal is not None
    assert len(signal.pins) == 3  # noqa: PLR2004 — selected throw, PB10 and probe
    (tile,) = (
        i for i in range(8) if board.parts[f"T{i}/CORE/U1"].pin(25).net is signal
    )
    assert board.parts[f"T{tile}/TP7"].pin(1).net is signal
    return tile


def test_uart_handoffs(kicad_libs: KiCadLibraries) -> None:
    board, _ = placement(kicad_libs)
    targets = [_uart_target(board, i) for i in range(8)]
    assert targets == list(range(8))
    # Power only the two endpoints. Each changing address bit settles once.
    unsafe = 0
    for old, new in permutations(range(8), 2):
        bits = [bit for bit in (1, 2, 4) if bit & (old ^ new)]
        for order in permutations(bits):
            address = old
            touched = set()
            for bit in order:
                address ^= bit
                touched.add(targets[address])
            unsafe += bool(touched - {old, new})
    assert unsafe == 96  # noqa: PLR2004 — 24 two-bit x 2 and 8 three-bit x 6
