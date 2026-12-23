"""Follow physical scan links independently of the X035 supervisor map."""

from itertools import zip_longest

import pytest

from design.ci_parts import Sn74hc165, Sn74hc595
from oparroy.dsl import Circuit, KiCadLibraries, Part

pytest.importorskip("pcbnew")
from design import x035_band, x035_full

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


def _walk(controls: list[str], senses: list[str]) -> None:
    """At each rising clock sample SDI first, then shift one bit in from SDO."""
    tx, rx = x035_band.TX, x035_band.RX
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
    _walk(controls, senses)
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
