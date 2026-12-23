"""Packet-level feasibility of the recovery candidate in DESIGN.md.

Positions 0 and n+1 are the two supervisor ports. Only the wire model
knows the cut. One transaction starts after the previous timeout or reply.
A step transfers one complete packet, including acquisition and guard time.
"""

from dataclasses import dataclass
from itertools import product

import pytest

_NODES = 8
_A = 1
_B = -1


@dataclass(frozen=True)
class _Request:
    sequence: int
    hops: int
    target: int | None = None


@dataclass(frozen=True)
class _Reply:
    sequence: int
    uid: int
    sample: int


@dataclass
class _Node:
    uid: int
    sample: int
    rx: int
    applied: int | None = None
    waiting: int | None = None

    def acquire(self, direction: int) -> bool:
        # One preamble spans two listen windows. Only the selected
        # input can see the training signal. Silence advances the scan.
        if self.rx == direction:
            return True
        if self.waiting is None:
            self.rx = -self.rx
        return self.rx == direction

    def accept(
        self, direction: int, packet: _Request | _Reply
    ) -> _Request | _Reply | None:
        if not self.acquire(direction):
            return None
        if isinstance(packet, _Reply):
            if self.waiting != packet.sequence:
                return None
            self.waiting = None
            return packet
        if self.waiting is not None:
            return None
        if packet.hops > 1:
            self.waiting = packet.sequence
            self.rx = -direction
            return _Request(packet.sequence, packet.hops - 1, packet.target)
        return self.answer(packet)

    def answer(self, packet: _Request) -> _Reply | None:
        if packet.target is not None:
            if packet.target != self.uid:
                return None
            self.applied = packet.sequence
        return _Reply(packet.sequence, self.uid, self.sample)


@dataclass
class _Ring:
    nodes: list[_Node]
    cut: int
    ring_b: bool = True

    def exchange(self, outward: int, request: _Request) -> _Reply | None:
        # No outstanding transaction survives the bounded quiet interval.
        for node in self.nodes:
            node.waiting = None
        port = 0 if outward == _A else len(self.nodes) + 1
        position = port
        packet: _Request | _Reply = request
        for _ in range(2 * request.hops):
            direction = outward if isinstance(packet, _Request) else -outward
            neighbor = position + direction
            if direction == _B and not self.ring_b:
                return None
            if min(position, neighbor) == self.cut:
                return None
            if neighbor == port and isinstance(packet, _Reply):
                return packet
            assert 1 <= neighbor <= len(self.nodes)
            position = neighbor
            forwarded = self.nodes[position - 1].accept(direction, packet)
            if forwarded is None:
                return None
            packet = forwarded
        pytest.fail("transaction exceeded the round-trip hop budget")


def _ring(cut: int, inputs: tuple[int, ...]) -> _Ring:
    return _Ring([_Node(100 - i, i * i, rx) for i, rx in enumerate(inputs)], cut)


@pytest.mark.parametrize("cut", range(_NODES + 1))
def test_discover_and_exchange_from_both_ports(cut: int) -> None:
    for inputs in product((_A, _B), repeat=_NODES):
        ring = _ring(cut, inputs)
        seen: list[int] = []
        sequence = 0
        for outward in (_A, _B):
            for hops in range(1, _NODES + 1):
                sequence += 1
                probe = ring.exchange(outward, _Request(sequence, hops))
                if probe is None:
                    break
                seen.append(probe.uid)
                index = hops - 1 if outward == _A else _NODES - hops
                node = ring.nodes[index]
                assert probe.uid == node.uid
                node.sample += 1
                sequence += 1
                reply = ring.exchange(outward, _Request(sequence, hops, probe.uid))
                assert reply == _Reply(sequence, node.uid, node.sample)
                assert node.applied == sequence
        assert sorted(seen) == sorted(node.uid for node in ring.nodes)


def test_reused_distance_cannot_command_a_replacement() -> None:
    ring = _ring(_NODES, (_A,) * _NODES)
    old = ring.exchange(_A, _Request(1, 2))
    assert old is not None
    ring.nodes[1].uid += 1000
    assert ring.exchange(_A, _Request(2, 2, old.uid)) is None
    assert all(node.applied is None for node in ring.nodes)


def test_relay_ignores_a_stale_reply() -> None:
    node = _Node(7, 8, _A)
    assert node.accept(_A, _Request(1, 2)) == _Request(1, 1)
    assert node.accept(_B, _Reply(0, 9, 10)) is None
    assert node.accept(_B, _Reply(1, 9, 11)) == _Reply(1, 9, 11)


def test_one_way_spur_delivers_a_command_but_loses_the_reply() -> None:
    ring = _ring(2, (_A,) * _NODES)
    ring.ring_b = False
    target = ring.nodes[1]
    assert ring.exchange(_A, _Request(1, 2, target.uid)) is None
    assert target.applied == 1
    assert ring.exchange(_B, _Request(2, 1)) is None


def test_waiting_relay_cannot_scan_or_start_another_request() -> None:
    node = _Node(7, 8, _A)
    assert node.accept(_A, _Request(1, 2)) == _Request(1, 1)
    assert node.accept(_A, _Reply(1, 9, 10)) is None
    assert node.accept(_B, _Request(2, 1, node.uid)) is None
    assert node.applied is None
