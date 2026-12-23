"""Partial IDC contact hypotheses. See docs/x035-contacts.md."""

from dataclasses import dataclass
from itertools import combinations, product

import pytest

_FEEDS = frozenset({3, 9})
_RETURNS = frozenset({2, 4, 6, 8, 10})
_CONTACTS = _FEEDS | _RETURNS
_V = 3.3
_WIRE = 3 * 0.214
_PULL = 10_000
_PATH = _PULL + 2 * 470 + 50 + _WIRE
_LOAD = 330  # 10 mA at nominal supply
_OFFSET = 0.1
_MIN_VDD = 2.0


@dataclass(frozen=True)
class _Point:
    rail: float
    ground: float
    inbound: float
    outbound: float

    @property
    def supply(self) -> float:
        return self.rail - self.ground


def _solve(
    closed: frozenset[int], resistance: float, *, forward: bool, reverse: bool
) -> _Point:
    """Solve two nodes relative to the source ground, before clamp conduction."""
    feed = len(_FEEDS & closed) / _WIRE
    back = len(_RETURNS & closed) / resistance
    load = 1 / _LOAD
    signal = 1 / _PATH
    # The return TX sits at the remote rail for high, local ground for low.
    # Both levels are hypotheses even when the predicted supply collapses.
    upper = feed + load + (signal if reverse else 0)
    lower = back + load + signal + (0 if reverse else signal)
    source = _V * feed
    data = (_V if forward else 0) * signal
    det = upper * lower - load * load
    rail = (source * lower + data * load) / det
    ground = (data * upper + source * load) / det
    inbound = ((_V if forward else 0) - ground) / _PATH
    outbound = (rail if reverse else ground) / _PATH
    return _Point(rail, ground, inbound, outbound)


def test_all_contact_states() -> None:
    # Every prefix of every contact ordering is one of these subsets.
    states = set()
    for count in range(len(_CONTACTS) + 1):
        for pins in combinations(_CONTACTS, count):
            closed = frozenset(pins)
            states.add(closed)
            for resistance, a, b in product(
                (_WIRE, 10, 100), (False, True), (False, True)
            ):
                p = _solve(closed, resistance, forward=a, reverse=b)
                # Independent KCL using individual contact currents.
                feed = sum((_V - p.rail) / _WIRE for pin in pins if pin in (3, 9))
                back = sum(p.ground / resistance for pin in pins if pin % 2 == 0)
                assert p.supply / _LOAD + (p.outbound if b else 0) == pytest.approx(
                    feed, abs=1e-12
                )
                assert back + p.outbound == pytest.approx(feed + p.inbound, abs=1e-12)
                assert p.inbound * _PATH + p.ground == pytest.approx(
                    _V if a else 0, abs=1e-12
                )
                assert p.outbound * _PATH == pytest.approx(
                    p.rail if b else p.ground, abs=1e-12
                )
    assert frozenset({2, 3, 4, 6, 8, 9, 10}) == _CONTACTS
    assert len(states) == 2 ** len(_CONTACTS)


def test_last_return_and_reconnection() -> None:
    for feed, back in product(_FEEDS, _RETURNS):
        connected = frozenset({feed, back})
        healthy = _solve(connected, _WIRE, forward=False, reverse=True)
        assert healthy.supply > _MIN_VDD
        assert 0 < healthy.ground < _OFFSET
        # A driven low already takes the gate below local ground.
        assert healthy.inbound * _PULL < 0
        weak = _solve(connected, 100, forward=False, reverse=True)
        assert weak.ground > _OFFSET
        no_return = _solve(frozenset({feed}), _WIRE, forward=False, reverse=True)
        assert no_return.supply < _MIN_VDD
        assert no_return.inbound * _PULL < -_MIN_VDD
        no_feed = _solve(frozenset({back}), _WIRE, forward=False, reverse=True)
        assert no_feed.ground == pytest.approx(0)
        assert no_feed.supply == pytest.approx(0)


def test_data_only_divider() -> None:
    # Return TX low ties both signal paths to the same floating ground.
    p = _solve(frozenset(), _WIRE, forward=True, reverse=False)
    assert p.ground == pytest.approx(_V / 2)
    assert p.supply == pytest.approx(0)
    assert p.inbound == pytest.approx(_V / (2 * _PATH))
    assert p.outbound == pytest.approx(p.inbound)
