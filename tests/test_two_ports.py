"""Candidate two-port node. See docs/two-ports.md for assumptions and limits."""

from dataclasses import dataclass
from itertools import combinations, product

import pytest

_N = 8
_LINKS = range(_N + 1)
_ALL = frozenset(range(1, _N + 1))
_MIN = 0.974
_MAX = 1.022
_TICKS = 48
_TRAIN = 64
_CAPTURE_ERROR = 2
_DRIFT = 0.005
_TARGET_US = 625
_SKEW_US = 160


@dataclass(frozen=True)
class Fault:
    """A and B name failed directed wires, indexed from the left supervisor."""

    a: frozenset[int]
    b: frozenset[int]

    def probe(self, path: tuple[int, ...]) -> bool:
        """Outward command then reply to the same port over the reversed path."""
        here = path[0]
        for there in path[1:] + path[-2::-1]:
            if min(here, there) in (self.a if here < there else self.b):
                return False
            here = there
        return True

    def discover(self, root: int) -> tuple[int, ...]:
        """Probe outward until a round trip fails."""
        direction = 1 if root == 0 else -1
        path = (root,)
        for _ in range(_N):
            candidate = (*path, path[-1] + direction)
            if not self.probe(candidate):
                break
            path = candidate
        return path[1:]

    def branches(self) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """Shortest maximum depth among disjoint prefixes covering observed IDs."""
        left = self.discover(0)
        right = self.discover(_N + 1)
        total = len(set(left + right))
        split = min(len(left), max(total - len(right), total // 2))
        return left[:split], right[: total - split]


def test_single_fault_service() -> None:
    for gap, (lost_a, lost_b) in product(
        _LINKS, ((True, True), (True, False), (False, True))
    ):
        left, right = Fault(
            frozenset({gap} if lost_a else ()), frozenset({gap} if lost_b else ())
        ).branches()
        assert left == tuple(range(1, gap + 1))
        assert right == tuple(range(_N, gap, -1))
    for silent in _ALL:
        # Both wires stop at the silent position on either side.
        edges = frozenset({silent - 1, silent})
        left, right = Fault(edges, edges).branches()
        assert sorted(left + right) == sorted(_ALL - {silent})


def test_two_cuts_bound_an_island() -> None:
    for first, second in combinations(_LINKS, 2):
        edges = frozenset({first, second})
        left, right = Fault(edges, edges).branches()
        assert _ALL.difference(left, right) == set(range(first + 1, second + 1))


@dataclass
class Assignment:
    """Supervisor assigns one ingress per ID after a quiet reconfiguration."""

    epoch: int
    parent: int
    last: int = -1

    def accept(self, epoch: int, port: int, sequence: int) -> bool:
        """Accept only fresh commands from the assigned port."""
        if epoch != self.epoch or port != self.parent or sequence <= self.last:
            return False
        self.last = sequence
        return True


def test_heal_and_reassign() -> None:
    normal = Fault(frozenset(), frozenset()).branches()
    assert normal == ((1, 2, 3, 4), (8, 7, 6, 5))
    for gap in _LINKS:
        edges = frozenset({gap})
        degraded = Fault(edges, edges).branches()
        for uid in _ALL:
            incoming = int(uid in degraded[1])
            previous = int(uid in normal[1])
            assignment = Assignment(2, incoming)
            assert not assignment.accept(1, incoming, 77)
            assert not assignment.accept(2, 1 - incoming, 77)
            assert assignment.accept(2, incoming, 1)
            assert not assignment.accept(2, incoming, 1)
            assert assignment.accept(2, incoming, 2)
            restored = Assignment(3, previous)
            assert not restored.accept(2, incoming, 3)
            assert restored.accept(3, previous, 1)


def _ratio_bound(drift: float, ticks: int = _TICKS) -> float:
    # Local ticks per peer bit. Bound rounding over the continuous interval,
    # including half-tick transitions where testing just endpoints misses.
    shortest = ticks * _MIN / _MAX
    e = (0.5 + _CAPTURE_ERROR / _TRAIN) / shortest
    return max((1 + e) * (1 + drift), 1 / ((1 - e) * (1 - drift)))


def _eye_ns(ratio: float, ticks: int = _TICKS) -> float:
    # Conservative symmetric allowance at the stop sample in either direction.
    return (0.5 - 9.5 * (ratio - 1) - ratio / 16) * 1000 * ticks / (
        _TICKS * _MAX * ratio
    ) - 120


def test_training_budget() -> None:
    assert _eye_ns(_MAX / _MIN) < 0
    assert _eye_ns(_ratio_bound(_DRIFT)) > 0
    assert _eye_ns(_ratio_bound(0.03)) < 0
    for local, peer, error in product((_MIN, _MAX), (_MIN, _MAX), (-2, 2)):
        measured = _TRAIN * _TICKS * local / peer + error
        divisor = round(measured / _TRAIN)
        ratio = divisor * peer / (_TICKS * local)
        # Error includes timestamp quantization.
        assert max(ratio, 1 / ratio) <= _ratio_bound(0)


def _round_trip(depth: int, lookahead: int, ticks: int = _TICKS) -> tuple[float, float]:
    """Return last-byte arrival and first-byte skew in microseconds."""
    byte_us = 10 * ticks * _ratio_bound(_DRIFT, ticks) / (_TICKS * _MIN)
    ready = [0.0] * (8 + 4 * depth)
    first = []
    for hop in range(2 * depth):
        wire_free = 0.0
        sent = []
        for i in range(len(ready)):
            # Fixed prefill with drain at the known end of the train.
            available = ready[min(i + lookahead - 1, len(ready) - 1)]
            wire_free = max(wire_free, available + (3 if hop else 0)) + byte_us
            sent.append(wire_free)
        ready = sent
        if hop < depth:
            first.append(ready[0])
    return ready[-1], first[-1] - first[0]


@pytest.mark.parametrize("depth", range(1, _N + 1))
def test_train_deadlines(depth: int) -> None:
    latency, skew = _round_trip(depth, 1)
    assert latency <= _TARGET_US
    assert skew <= _SKEW_US


def test_longest_branch_needs_streaming() -> None:
    latency, skew = _round_trip(_N, 2)
    assert latency > _TARGET_US
    assert skew > _SKEW_US


def test_lost_reply_across_reassignment() -> None:
    # A command may execute just before its acknowledgement wire opens.
    # Fresh routing metadata cannot deduplicate a retried operation.
    for gap in _LINKS:
        edges = frozenset({gap})
        fault = Fault(edges, edges)
        for uid in _ALL:
            original = Assignment(1, 0)
            assert original.accept(1, 0, 1)
            if fault.probe(tuple(range(uid + 1))):
                continue
            reassigned = Assignment(2, 1)
            assert reassigned.accept(2, 1, 1)
            # Retry an absolute setpoint. A toggle here would undo the write.
            assert fault.probe(tuple(range(_N + 1, uid - 1, -1)))


def test_balanced_and_degraded() -> None:
    for ticks, deepest in ((48, 6), (40, 7), (36, 8)):
        for depth in range(1, _N + 1):
            latency, skew = _round_trip(depth, 2, ticks)
            assert (latency <= _TARGET_US and skew <= _SKEW_US) == (depth <= deepest)
    # Eight bytes of mandatory header before any forwarding costs too much
    # even on the balanced branch at 1 Mbaud.
    assert _round_trip(_N // 2, 8)[0] > _TARGET_US


def test_baud_tradeoff() -> None:
    fast = 32  # 1.5 Mbaud
    latency, skew = _round_trip(_N, 2, fast)
    assert latency < _TARGET_US
    assert skew < _SKEW_US
    assert _eye_ns(_ratio_bound(_DRIFT, fast), fast) > 0
    faster = 24  # 2 Mbaud
    assert _eye_ns(_ratio_bound(_DRIFT, faster), faster) < 0
