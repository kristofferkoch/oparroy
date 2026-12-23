"""Packet-level feasibility of the recovery candidate in DESIGN.md.

Positions 0 and n+1 are the two supervisor ports. Only the wire model
knows the cut. One transaction starts after the previous timeout or reply.
A step includes acquisition and guard time. Optional byte events interrupt
the packet on one hop, before the receiving end can act on it.
"""

from dataclasses import dataclass, field
from itertools import product
from zlib import crc32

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


type Packet = _Request | _Reply
_FRAME_BYTES = 20
_PROBE = 0
_WRITE = 1
_RESPONSE = 2


def _encode(packet: Packet) -> bytes:
    # Experiment only. One tag, two sequence bytes, distance or sample,
    # the 96-bit factory ID and a checksum. A probe carries a zero ID.
    if isinstance(packet, _Request):
        tag = _PROBE if packet.target is None else _WRITE
        value = packet.hops
        uid = packet.target or 0
    else:
        tag = _RESPONSE
        value = packet.sample
        uid = packet.uid
    body = (
        bytes((tag,)) + packet.sequence.to_bytes(2) + bytes((value,)) + uid.to_bytes(12)
    )
    return body + crc32(body).to_bytes(4)


def _decode(frame: bytes) -> Packet | None:
    if len(frame) != _FRAME_BYTES or crc32(frame[:-4]) != int.from_bytes(frame[-4:]):
        return None
    tag = frame[0]
    sequence = int.from_bytes(frame[1:3])
    value = frame[3]
    uid = int.from_bytes(frame[4:-4])
    if tag == _RESPONSE:
        return _Reply(sequence, uid, value)
    if tag in (_PROBE, _WRITE):
        return _Request(sequence, value, uid if tag == _WRITE else None)
    return None


@dataclass(frozen=True)
class _Interruption:
    """Open for one byte then reconnect, or reset the receiving node."""

    hop: int
    offset: int
    reset: bool = False


@dataclass
class _Flight:
    """Serial, one outstanding packet. Local receive storage expires at the guard."""

    fault: _Interruption | None = None
    trace: list[int] = field(default_factory=list)

    def transfer(
        self, packet: Packet, neighbor: int, nodes: list[_Node]
    ) -> Packet | None:
        hop = len(self.trace)
        self.trace.append(neighbor)
        frame = _encode(packet)
        if self.fault and self.fault.hop == hop:
            # A brief open leaves the prefix and suffix in the same window.
            # A reset also destroys the prefix and any relay's return grant.
            offset = self.fault.offset
            prefix = frame[:offset]
            if self.fault.reset:
                node = nodes[neighbor - 1]
                node.waiting = None
                node.rx = _A
                prefix = b""
            frame = prefix + frame[offset + 1 :]
        return _decode(frame)


@dataclass
class _Ring:
    nodes: list[_Node]
    cut: int
    ring_b: bool = True

    def exchange(
        self, outward: int, request: _Request, flight: _Flight | None = None
    ) -> _Reply | None:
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
            if flight is not None:
                received = flight.transfer(packet, neighbor, self.nodes)
                if received is None:
                    return None
                packet = received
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


@pytest.mark.parametrize("cut", range(_NODES + 1))
def test_interrupted_spurs(cut: int) -> None:
    # The longest path on each side of every cut exercises depths 1..8
    # in both directions. Derive the oracle from physical positions only.
    for outward, path in (
        (_A, tuple(range(cut + 1))),
        (_B, tuple(range(_NODES + 1, cut, -1))),
    ):
        depth = len(path) - 1
        if not depth:
            continue
        target = path[-1] - 1
        route = list(path[1:] + path[-2::-1])
        uid = 100 - target
        request = _Request(1, depth, uid)
        for hop, offset, reset in product(
            range(len(route)), range(_FRAME_BYTES), (False, True)
        ):
            if reset and route[hop] == path[0]:
                continue  # supervisor reset outside this experiment
            ring = _ring(cut, (-outward,) * _NODES)
            flight = _Flight(_Interruption(hop, offset, reset))
            assert ring.exchange(outward, request, flight) is None
            assert flight.trace == route[: hop + 1]
            if reset:
                restarted = ring.nodes[route[hop] - 1]
                assert restarted.waiting is None
                assert restarted.rx == _A
            expected: list[int | None] = [None] * _NODES
            if hop >= depth:
                expected[target] = 1
            assert [node.applied for node in ring.nodes] == expected
            # Read back a fresh sample after the supervisor's quiet window.
            ring.nodes[target].sample += 1
            read = _Flight()
            assert ring.exchange(outward, _Request(2, depth), read) == _Reply(
                2, uid, target * target + 1
            )
            assert read.trace == route
            assert [node.applied for node in ring.nodes] == expected


def test_frame_integrity_and_identity() -> None:
    frame = _encode(_Request(1, 2, 99))
    assert _decode(frame) == _Request(1, 2, 99)
    assert _decode(frame[:-1] + bytes((frame[-1] ^ 1,))) is None
    assert _decode(b"\x00" * 4) is None
    invalid = bytes((255,)) + frame[1:-4]
    assert _decode(invalid + crc32(invalid).to_bytes(4)) is None
    ring = _ring(2, (_A,) * _NODES)
    ring.nodes[1].uid += 1 << 88
    assert ring.exchange(_A, _Request(1, 2, 99), _Flight()) is None
    assert all(node.applied is None for node in ring.nodes)
    uid = ring.nodes[1].uid
    write = _Request(2, 2, uid)
    assert ring.exchange(_A, write, _Flight()) == _Reply(2, uid, 1)
    assert ring.nodes[1].applied == write.sequence
