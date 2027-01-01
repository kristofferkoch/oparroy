"""Follow physical scan links independently of the X035 supervisor map."""

import json
from dataclasses import replace
from itertools import zip_longest
from pathlib import Path

import pytest

from design.ci_parts import Sn74hc165, Sn74hc595
from oparroy.dsl import Circuit, KiCadLibraries, Part

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import scan_order  # noqa: E402
from boards.ci import x035_ac_search as search  # noqa: E402
from design import x035_ac_board, x035_band, x035_discrete, x035_full  # noqa: E402

pytestmark = pytest.mark.heavy

# Package pin order A..H from circuits/lib/scan_hc.spi.
_Q = (15, 1, 2, 3, 4, 5, 6, 7)
_D = (11, 12, 13, 14, 3, 4, 5, 6)
_CONTROL_BITS = 88
_OBSERVE_BITS = 16
_SPARES = {f"PLANE/t6_spare{i}" for i in range(1, 8)} | {
    "PLANE/aux2_spare6",
    "PLANE/aux2_spare7",
}


def _net(part: Part, pin: int) -> str:
    net = part.pin(pin).net
    assert net is not None, (part.ref, pin)
    return net.name


def _chain(board: Circuit) -> tuple[list[str], list[str]]:
    """Start at RP2040 SDO and consume every register exactly once."""
    parts = board.parts
    links = {}
    for part in parts.values():
        if part.symbol.ref not in (Sn74hc595.symbol, Sn74hc165.symbol):
            continue
        assert not part.dnp, part.ref
        control = part.symbol.ref == Sn74hc595.symbol
        incoming = _net(part, 14 if control else 10)
        assert incoming not in links
        links[incoming] = part
        assert _net(part, 16) == "3V3"
        assert _net(part, 8) == "GND"
        assert _net(part, 11 if control else 2) == _net(parts["SUP/U1"], 29) == "srclk"
        assert _net(part, 12 if control else 1) == _net(parts["SUP/U1"], 32) == "commit"
        if control:
            assert _net(part, 13) == _net(parts["SUP/U1"], 34) == "oe_n"
            assert _net(part, 10) == "3V3"
        else:
            assert _net(part, 15) == "GND"
    controls: list[str] = []
    senses: list[str] = []
    wire = _net(parts["SUP/U1"], 30)
    while links:
        assert wire in links, wire
        stage = links.pop(wire)
        if stage.symbol.ref == Sn74hc595.symbol:
            assert not senses
            controls.extend(_net(stage, n) for n in _Q)
        else:
            senses.extend(_net(stage, n) for n in _D)
        wire = _net(stage, 9)
    assert wire == _net(parts["SUP/U1"], 31)
    assert len(set(controls)) == len(controls) == _CONTROL_BITS
    assert len(set(senses)) == len(senses) == _OBSERVE_BITS
    return controls, senses


def _walk(
    controls: list[str],
    senses: list[str],
    tx: tuple[str | None, ...],
    rx: tuple[str, ...],
) -> None:
    """At each rising clock sample SDI first, then shift one bit in from SDO."""
    assert len(tx) == _CONTROL_BITS + _OBSERVE_BITS
    assert len(rx) == _OBSERVE_BITS
    assert all(net is None for net in tx[:_OBSERVE_BITS])
    assert {name for name in tx if name is not None} == set(controls) - _SPARES
    # Start with dirty storage. Padded zero shifts establish reset with /OE high.
    shift = [True] * len(tx)
    latched = shift[:_CONTROL_BITS]
    frames = zip_longest((None, *controls, None), (None, *senses))
    for drive, sense in frames:
        # /SH_LD loads the 165s while COMMIT is low. QH reaches SDI first.
        shift[_CONTROL_BITS:] = [name == sense for name in senses]
        samples = []
        for name in tx:
            samples.append(shift.pop())
            shift.insert(0, name is not None and name == drive)
        assert samples[:_OBSERVE_BITS] == [name == sense for name in rx], sense
        assert samples[_OBSERVE_BITS:] == latched[::-1]
        # COMMIT rising copies the 595 shift stages to their storage latches.
        latched = shift[:_CONTROL_BITS]
        active = {net for net, high in zip(controls, latched, strict=True) if high}
        expected = {drive} if drive and drive not in _SPARES else set()
        assert active == expected, drive


def test_band_walk(kicad_libs: KiCadLibraries) -> None:
    clustered = x035_full.clustered_capture(kicad_libs)
    selected = x035_full.capture(kicad_libs)
    old_controls, old_senses = _chain(clustered)
    controls, senses = _chain(selected)
    assert set(controls) == set(old_controls)
    assert set(senses) == set(old_senses)
    assert tuple(controls) == x035_band.CONTROL
    assert tuple(senses) == x035_band.OBSERVE
    _walk(controls, senses, x035_band.TX, x035_band.RX)
    _same_loads(clustered, selected)


def _same_loads(clustered: Circuit, selected: Circuit) -> None:
    controls, _ = _chain(selected)
    # With /OE released, identical loads and pulls must establish the same
    # logical reset levels before the supervisor enables the all-zero latch.
    baseline = clustered.parts
    assert baseline.keys() == selected.parts.keys()
    pulls = set()
    for path, part in selected.parts.items():
        original = baseline[path]
        assert part.symbol.ref == original.symbol.ref
        if part.symbol.ref in (Sn74hc595.symbol, Sn74hc165.symbol):
            continue
        assert (part.value, part.dnp) == (original.value, original.dnp)
        assert {p.number: p.net.name for p in part.pins if p.net} == {
            p.number: p.net.name for p in original.pins if p.net
        }, path
        if part.symbol.ref == "Device:R" and not part.dnp:
            pulls.add((part.value, frozenset((_net(part, 1), _net(part, 2)))))
    assert ("1k", frozenset(("oe_n", "3V3"))) in pulls
    for name in set(controls) - _SPARES:
        assert ("47k", frozenset((name, "GND"))) in pulls, name
    nets = selected.nets
    for name in _SPARES:
        assert len(nets[name].pins) == 1


@pytest.mark.parametrize("packed", [False, True])
def test_ac_walk(kicad_libs: KiCadLibraries, tmp_path: Path, *, packed: bool) -> None:
    """Walk an alternate serial order with same-family pin swaps on both BOMs."""
    source = x035_ac_board.capture(
        x035_full.capture(kicad_libs), kicad_libs, packed=packed
    )
    trials = search.layouts(source)
    data = trials["wide"]
    assert data.chain.shortest() != data.order
    choice = scan_order.estimate(data, data.chain.shortest(), steps=64, seed=2)
    assert search.replay(data, choice) == choice
    with pytest.raises(ValueError, match="unexpected scan order"):
        search.replay(data, replace(choice, order=data.order))
    with pytest.raises(ValueError, match="stale search"):
        search.verify_search(data, replace(choice, parallel_mm=0))
    wrong = choice.signals.copy()
    wrong["OBS0.11"], wrong["T1.15"] = wrong["T1.15"], wrong["OBS0.11"]
    with pytest.raises(ValueError, match="family mismatch"):
        search.replay(data, replace(choice, signals=wrong))
    board = x035_band.remap(
        source, kicad_libs, source.name, choice.order, choice.signals
    )
    controls, senses = _chain(board)
    tx, rx = search.frame(choice)
    _walk(controls, senses, tx, rx)
    assert set(controls) == set(x035_band.CONTROL)
    assert set(senses) == set(x035_band.OBSERVE)
    _same_loads(source, board)
    path = search.emit(tmp_path, source, kicad_libs, "wide", choice)
    saved = json.loads(path.with_suffix(".scan.json").read_text())
    assert saved["candidate"]["signals"] == choice.signals
    assert saved["tx"] == list(tx)
    assert saved["rx"] == list(rx)
    assert saved["sites"] == (870 if packed else 878)
    assert search.frame(scan_order.estimate(trials["band"], trials["band"].order)) == (
        x035_band.TX,
        x035_band.RX,
    )
    _interfaces(board, packed=packed)
    mapping = json.loads(path.with_suffix(".json").read_text())
    pcb = pcbnew.LoadBoard(str(path))
    ref = next(ref for ref, name in mapping.items() if name == "T1/AC/U2")
    pcb.FindFootprintByReference(ref).FindPadByNumber("5").SetNet(pcb.FindNet("3V3"))
    with pytest.raises(ValueError, match="pad map differs"):
        search.verify_pads(pcb, mapping, board)


def _interfaces(board: Circuit, *, packed: bool) -> None:
    assert all("PHY1" not in name for name in board.parts)
    for unit in x035_ac_board.UNITS:

        def net(ref: str, pin: int, root: str = unit) -> str:
            return _net(board.parts[f"{root}/{ref}"], pin)

        rail = "3V3" if unit == "SUP" else f"{unit}/3V3N"
        assert net("AC/U1", 5) == net("AC/U2", 5) == net("AC/RN1", 8) == rail
        if unit != "SUP":
            assert net("AC/U1", 6) == net("CORE/U1", 12)
            assert net("AC/U1", 4) == net("CORE/U1", 19)
            assert net("AC/U2", 1) == net("CORE/U1", 11)
            assert net("AC/U2", 3) == net("CORE/U1", 18)
        for n, resistor, pin in ((1, 3, 1), (2, 1, 2), (3, 2, 2), (4, 4, 1)):
            assert net(f"TPA{n}", 1) == net(f"AC/R{resistor}", pin)
        if unit in x035_ac_board.INPUTS:
            if packed:
                assert net("RN2", 7) == net("RN2", 6) == rail
                assert net("RN2", 2) == f"{unit}/btn_a"
                assert net("RN2", 3) == f"{unit}/btn_b"
                assert net("RN2", 1) == net("FI1/CPF", 1)
                assert net("RN2", 8) == f"{unit}/POT_PWM"
                assert all(
                    board.parts[f"{unit}/RN2"].pin(i).net is None for i in (4, 5)
                )
            else:
                assert net("RPA", 2) == net("RPB", 2) == rail
                assert net("FI1/RPF", 2) == net("FI1/CPF", 1)
    assert _net(board.parts["SUP/AC/D2"], 1) == "SEG0_A"
    assert _net(board.parts["SUP/AC/D4"], 1) == "SEG0_B"
    assert _net(board.parts["T0/AC/R3"], 1) == "CABLE_A"
    assert _net(board.parts["T6/FI1/RSH"], 2) == "T6/3V3N"
    assert _net(board.parts["T6/AC/R2"], 2) == "SEG7_A"
    assert _net(board.parts["T6/AC/R4"], 1) == "SEG7_B"


def test_discrete_frame(kicad_libs: KiCadLibraries) -> None:
    """Keep all 36 pull elements on their individual UART and rail pairs."""
    fixture = x035_full.capture(kicad_libs)
    baseline = x035_ac_board.capture(fixture, kicad_libs, packed=False)
    source = x035_discrete.capture(fixture, kicad_libs)
    selected = x035_discrete.selected(kicad_libs)
    assert len(selected.parts) == len(baseline.parts) + 3 * len(x035_ac_board.UNITS)
    assert all("R_Array" not in str(part.footprint) for part in selected.parts.values())
    for root in x035_ac_board.UNITS:
        pack = baseline.parts[f"{root}/AC/RN1"]
        for i in range(1, 5):
            part = selected.parts[f"{root}/RP{i}"]
            assert part.value == pack.value == "10k"
            assert "R_0603" in str(part.footprint)
            assert (_net(part, 1), _net(part, 2)) == (_net(pack, i), _net(pack, 9 - i))
    _same_loads(source, selected)
    layout = search.layouts(selected, x035_discrete.placement(selected))["band"]
    assert layout.order == layout.chain.shortest() == x035_discrete.ORDER
    choice = scan_order.estimate(layout, layout.order)
    assert choice.signals == x035_band.pin_map(x035_discrete.ROWS)
    _walk(*_chain(selected), *search.frame(choice))
