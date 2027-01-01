"""Candidate two-port node. See docs/two-ports.md for assumptions and limits."""

from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import combinations, pairwise, product
from math import ceil, floor
from zlib import crc32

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


type Branches = tuple[tuple[int, ...], tuple[int, ...]]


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

    def branches(self) -> Branches:
        """Shortest maximum depth among disjoint prefixes covering observed IDs."""
        return _split(_inventory(self))


def _split(inventory: Branches) -> Branches:
    left, right = inventory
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


@dataclass(frozen=True)
class Trace:
    """Arrival times in microseconds, indexed from the supervisor."""

    first: tuple[float, ...]
    complete: tuple[float, ...]
    returned: float


def _trace(
    depth: int, lookahead: int, ticks: int = _TICKS, *, wait_for_request: bool = False
) -> Trace:
    """Optionally delay the first return byte until the whole command arrives."""
    byte_us = 10 * ticks * _ratio_bound(_DRIFT, ticks) / (_TICKS * _MIN)
    ready = [0.0] * (8 + 4 * depth)
    first = []
    complete = []
    for hop in range(2 * depth):
        if wait_for_request and hop == depth:
            ready = [ready[-1]] * len(ready)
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
            complete.append(ready[-1])
    return Trace(tuple(first), tuple(complete), ready[-1])


def _round_trip(depth: int, lookahead: int, ticks: int = _TICKS) -> tuple[float, float]:
    """Return pipelined telemetry latency and first-byte skew on one branch."""
    trace = _trace(depth, lookahead, ticks)
    return trace.returned, trace.first[-1] - trace.first[0]


@pytest.mark.parametrize("depth", range(1, _N + 1))
def test_train_deadlines(depth: int) -> None:
    latency, skew = _round_trip(depth, 1)
    assert latency <= _TARGET_US
    assert skew <= _SKEW_US


def test_longest_branch_needs_streaming() -> None:
    latency, skew = _round_trip(_N, 2)
    assert latency > _TARGET_US
    assert skew > _SKEW_US


_HEALTHY = Fault(frozenset(), frozenset())
_WRITE = 1
_TOGGLE = 2
_ACK = 3
_OVERHEAD = 8
_SLOT = 4


def _inventory(wires: Fault) -> Branches:
    return wires.discover(0), wires.discover(_N + 1)


@dataclass
class _Map:
    """Quiet staging barrier. No service until all IDs confirm the same map."""

    epoch: int
    inventory: Branches
    branches: Branches
    staged: dict[int, Assignment] = field(default_factory=dict)

    @classmethod
    def begin(cls, epoch: int, wires: Fault) -> _Map:
        return cls(epoch, _inventory(wires), wires.branches())

    def stage(self, count: int) -> None:
        # A successful stage ACK echoes the installed generation and port.
        left, right = self.branches
        for uid in (left + right)[:count]:
            self.staged[uid] = Assignment(self.epoch, int(uid in self.branches[1]))

    def ready(self, wires: Fault) -> bool:
        return self.confirmed(_inventory(wires))

    def confirmed(self, inventory: Branches) -> bool:
        return self.inventory == inventory and all(
            (ack := self.staged.get(uid)) is not None
            and ack.epoch == self.epoch
            and ack.parent == port
            for port, branch in enumerate(self.branches)
            for uid in branch
        )


_STABLE_PROBES = 3


@dataclass
class _Hold:
    """Shrink each verified prefix immediately. Require stable probes to expand."""

    allowed: Branches = field(default_factory=lambda: _inventory(_HEALTHY))
    previous: Branches | None = None
    repeats: int = 0
    stable: int = _STABLE_PROBES

    def observe(self, epoch: int, inventory: Branches) -> _Map:
        self.repeats = self.repeats + 1 if inventory == self.previous else 1
        self.previous = inventory
        if self.repeats >= self.stable:
            self.allowed = inventory
        else:
            left, right = inventory
            self.allowed = (left[: len(self.allowed[0])], right[: len(self.allowed[1])])
        # Reprobe against the actual snapshot, even when a restored path
        # is deliberately withheld from the assignment.
        return _Map(epoch, inventory, _split(self.allowed))


def _cut(*gaps: int) -> Fault:
    edges = frozenset(gaps)
    return Fault(edges, edges)


def test_flap_then_repair() -> None:
    for gap, (lost_a, lost_b) in product(
        _LINKS, ((True, True), (True, False), (False, True))
    ):
        cut = Fault(
            frozenset({gap} if lost_a else ()), frozenset({gap} if lost_b else ())
        )
        hold = _Hold()
        for epoch, wires in enumerate((cut, _HEALTHY, _HEALTHY) * 4, 1):
            plan = hold.observe(epoch, _inventory(wires))
            assert plan.branches == cut.branches()
            assert hold.allowed == _inventory(cut)
            plan.stage(_N)
            assert plan.ready(wires)
            assert not plan.ready(cut if wires == _HEALTHY else _HEALTHY)
        healed = hold.observe(epoch + 1, _inventory(_HEALTHY))
        assert healed.branches == _HEALTHY.branches()
        assert hold.allowed == _inventory(_HEALTHY)


def test_second_cut_during_hold() -> None:
    for first, second in combinations(_LINKS, 2):
        island = set(range(first + 1, second + 1))
        for old, new in ((first, second), (second, first)):
            prior = _cut(old)
            current = _cut(new)
            hold = _Hold()
            hold.observe(1, _inventory(prior))
            for epoch, wires in enumerate((current, prior) * 4, 2):
                plan = hold.observe(epoch, _inventory(wires))
                left, right = plan.branches
                assert sorted(left + right) == sorted(_ALL - island)
                assert all(
                    wires.probe((port * (_N + 1), *branch))
                    for port, branch in enumerate(plan.branches)
                )
            # Both cuts coexist, then only one remains. A stable partial
            # repair must release the island even without a healthy ring.
            for epoch, wires in enumerate((_cut(old, new), current, current), 10):
                plan = hold.observe(epoch, _inventory(wires))
                assert plan.branches == _cut(old, new).branches()
            restored = hold.observe(13, _inventory(current))
            assert restored.branches == current.branches()


@dataclass(frozen=True)
class _Contact:
    """Physical state for one slot. A silent MCU leaves its watchdog powered."""

    wires: Fault = _HEALTHY
    silent: int | None = None

    def probes(self) -> Branches:
        if self.silent is None:
            return _inventory(self.wires)
        edges = {self.silent - 1, self.silent}
        return _inventory(Fault(self.wires.a | edges, self.wires.b | edges))

    def circulation(self, silent_slots: int, watchdog: int) -> Branches:
        # Only a complete A return reveals IDs. The local switch bridges
        # the MCU after missed strobes. It cannot bridge a broken cable.
        if self.wires.a or (self.silent is not None and silent_slots < watchdog):
            return (), ()
        return tuple(uid for uid in range(1, _N + 1) if uid != self.silent), ()


@dataclass(frozen=True)
class _Budget:
    """Illustrative whole slots. Each slot fits one full inventory."""

    drain: int = 1
    stage: int = 1
    watchdog: int = 2
    stable: int = _STABLE_PROBES


@dataclass(frozen=True)
class _Service:
    """Compare both policies against the union of physically viable paths."""

    reachable: frozenset[int]
    served: frozenset[int]

    @property
    def withheld(self) -> int:
        return len(self.reachable - self.served)


def _service(
    observations: list[Branches], *, reroute: bool, budget: _Budget
) -> list[frozenset[int]]:
    """Replay only returned IDs. The supervisor never sees the injected fault."""
    hold = _Hold(stable=budget.stable)
    active = _HEALTHY.branches() if reroute else (tuple(range(1, _N + 1)), ())
    served: list[frozenset[int]] = [frozenset()] * len(observations)
    slot = 0
    while slot < len(observations):
        seen = observations[slot]
        plan = hold.observe(slot, seen) if reroute else _Map(slot, seen, seen)
        if active is not None:
            if plan.branches == active:
                served[slot] = frozenset(active[0] + active[1])
                slot += 1
                continue
            # Missed transaction or deliberate rebalance. Stop both ports.
            active = None
            slot += 1 + budget.drain
            continue
        if not any(plan.branches):
            slot += 1
            continue
        # Inventory, stage all parents, then verify on a fresh probe. A
        # changed inventory during staging prevents a full set of ACKs.
        verify = slot + 1 + budget.stage
        if verify >= len(observations):
            break
        if all(item == seen for item in observations[slot + 1 : verify]):
            plan.stage(_N)
        # Only decision probes count toward growth. Even a transient
        # disagreement during the barrier breaks the run.
        if plan.confirmed(observations[verify]):
            active = plan.branches
            slot = verify + 1
        else:
            hold.previous = None
            slot = verify + 1 + budget.drain
    return served


_DEFAULT_BUDGET = _Budget()


def _replay(
    trace: list[_Contact], *, reroute: bool, budget: _Budget = _DEFAULT_BUDGET
) -> list[_Service]:
    inventories = [contact.probes() for contact in trace]
    returns = []
    silent_slots = 0
    previous = None
    for contact in trace:
        if contact.silent != previous:
            silent_slots = 0
        returns.append(contact.circulation(silent_slots, budget.watchdog))
        silent_slots += 1
        previous = contact.silent
    served = _service(
        inventories if reroute else returns, reroute=reroute, budget=budget
    )
    return [
        # The oracle grants immediate switch closure. Even if B has two
        # cuts, every live ID can still be reachable by circulation on A.
        _Service(frozenset(left + right + contact.circulation(0, 0)[0]), ids)
        for contact, (left, right), ids in zip(trace, inventories, served, strict=True)
    ]


_OPEN = _Contact(_cut(2))
_CLOSED = _Contact()
_B_ONLY = _Contact(Fault(frozenset(), frozenset({2})))


@pytest.mark.parametrize(
    ("trace", "reachable", "circulate", "immediate", "hold"),
    [
        ([_CLOSED] * 24, 192, 0, 0, 0),
        ([_OPEN] * 24, 192, 192, 40, 40),
        ([_B_ONLY] * 24, 192, 0, 40, 40),
        ([_Contact(silent=4)] * 24, 168, 35, 35, 35),
        ([_OPEN] * 2 + [_CLOSED] * 22, 192, 40, 40, 80),
        ([_OPEN] * 6 + [_CLOSED, _CLOSED, _OPEN] * 6, 192, 192, 184, 40),
        ([_OPEN] * 6 + [_Contact(_cut(6))] * 18, 192, 192, 80, 120),
    ],
)
def test_withheld_node_slots(
    trace: list[_Contact], reachable: int, circulate: int, immediate: int, hold: int
) -> None:
    for reroute, stable, cost in (
        (False, 1, circulate),
        (True, 1, immediate),
        (True, 3, hold),
    ):
        slots = _replay(trace, reroute=reroute, budget=_Budget(stable=stable))
        assert sum(len(s.reachable) for s in slots) == reachable
        assert all(s.served <= s.reachable for s in slots)
        assert sum(s.withheld for s in slots) == cost


def test_unreachable_island_and_intact_circulation() -> None:
    island = frozenset(range(3, 7))
    for wires in (_cut(2, 6), Fault(frozenset(), frozenset({2, 6}))):
        trace = [_Contact(wires)] * 12
        bypass = _replay(trace, reroute=False)[-1]
        dual = _replay(trace, reroute=True)[-1]
        assert dual.reachable == bypass.reachable
        assert dual.served == _ALL - island
        if wires.a:
            assert dual.reachable == _ALL - island
            assert dual.withheld == 0
            assert not bypass.served
        else:
            assert bypass.served == _ALL
            assert dual.withheld == len(island)


def test_handover_budget() -> None:
    for drain, stage in product((1, 3), (1, 4)):
        budget = _Budget(drain=drain, stage=stage)
        # One miss, drain, one inventory, stage, one verification.
        resume = 1 + drain + 1 + stage + 1
        trace = [_OPEN] * (resume + 1)
        slots = _replay(trace, reroute=True, budget=budget)
        assert not any(s.served for s in slots[:resume])
        assert slots[resume].served == _ALL


def test_watchdog_requires_continuous_silence() -> None:
    for silent in _ALL:
        stopped = _Contact(silent=silent)
        # Reboot before expiry, then stop again. The initial missed
        # strobes do not count toward the second watchdog interval.
        delay = 4
        trace = [stopped, _CLOSED] + [stopped] * 12
        slots = _replay(trace, reroute=False, budget=_Budget(watchdog=delay))
        resume = 2 + delay + 3
        assert not any(s.served for s in slots[:resume])
        assert slots[resume].served == _ALL - {silent}
        # A missing return alone cannot make the cable conduct.
        cable = _replay([_OPEN] * len(trace), reroute=False)
        assert not any(s.served for s in cable)


@pytest.mark.parametrize("repair", [3, 4])
def test_repair_breaks_staging_even_when_the_cut_returns(repair: int) -> None:
    # A changed inventory during staging or the final probe forces a
    # fresh drain. The restored cut is identical to the initial one.
    trace = [_OPEN] * 10
    trace[repair] = _CLOSED
    slots = _replay(trace, reroute=True)
    assert not any(s.served for s in slots[:-1])
    assert slots[-1].served == _ALL


@pytest.mark.parametrize("change", [9, 10])
def test_failed_stage_restarts_growth_count(change: int) -> None:
    # The gap moves from 2 to 6. One old observation during stage or
    # verification cancels the count. After restaging, the first service
    # still has the conservative split even though every ID is reachable.
    trace = [_OPEN] * 6 + [_Contact(_cut(6))] * 16
    trace[change] = _OPEN
    slots = _replay(trace, reroute=True)
    assert slots[15].reachable == _ALL
    assert slots[15].served == {1, 2, 7, 8}
    assert slots[-1].served == _ALL


def _seal(body: bytes) -> bytes:
    return body + crc32(body).to_bytes(4)


def _train(branch: tuple[int, ...], epoch: int, action: int = _WRITE) -> bytes:
    # Each position gets a distinct absolute setpoint or one toggle.
    slots = b"".join(bytes((uid, action)) + (1000 + uid).to_bytes(2) for uid in branch)
    return _seal(bytes((_WRITE, epoch, 1, len(branch))) + slots)


@dataclass
class _Window:
    """One delimited transfer. Time is in microseconds from launch."""

    start: int
    size: int
    pending: bytes = b""

    def receive(self, now: int, chunk: bytes = b"") -> bytes | None:
        if now >= self.start + 2 * _TARGET_US:
            self.pending = b""
            return None
        self.pending += chunk
        if len(self.pending) != self.size:
            return None
        body = self.pending[:-4]
        if self.pending != _seal(body):
            return None
        return body


@dataclass
class _Actuator:
    """The external effect survives loss of the node's volatile assignment."""

    uid: int
    assignment: Assignment | None
    value: int = 0

    def apply(self, port: int, index: int, body: bytes | None) -> bool:
        if body is None:
            return False
        kind, epoch, seq, count = body[:4]
        offset = 4 + index * _SLOT
        uid, action, high, low = body[offset : offset + _SLOT]
        if (
            kind != _WRITE
            or len(body) != 4 + count * _SLOT
            or uid != self.uid
            or self.assignment is None
            or not self.assignment.accept(epoch, port, seq)
        ):
            return False
        if action == _TOGGLE:
            self.value ^= 1
        else:
            self.value = high * 256 + low
        return True


def _drop(frame: bytes, offset: int) -> bytes:
    return frame[:offset] + frame[offset + 1 :]


def _confirmed(reply: bytes, command: bytes) -> bool:
    body = _Window(0, len(command)).receive(0, reply)
    return body == bytes((_ACK,)) + command[1:-4]


@pytest.mark.parametrize("depth", range(1, _N + 1))
def test_drop_each_byte(depth: int) -> None:
    branch = tuple(range(1, depth + 1))
    command = _train(branch, 1)
    reply = _seal(bytes((_ACK,)) + command[1:-4])
    assert _confirmed(reply, command)
    assert not _confirmed(reply, _train(branch, 2))
    assert _Window(0, len(command)).receive(0, _seal(command[:-5])) is None
    for lost in range(len(command)):
        # Even a valid prefix must not consume a sequence or change an output.
        rx = _Window(0, _OVERHEAD + depth * _SLOT)
        partial = rx.receive(0, _drop(command, lost))
        assert partial is None
        for index, uid in enumerate(branch):
            assignment = Assignment(1, 0)
            node = _Actuator(uid, assignment)
            assert not node.apply(0, index, partial)
            assert node.value == 0
            assert assignment.last == -1
        assert rx.receive(2 * _TARGET_US, command[lost : lost + 1]) is None
        assert not rx.pending
        assert not _confirmed(_drop(reply, lost), command)

    assert _round_trip(depth, 2)[0] < 2 * _TARGET_US
    rx = _Window(1, len(command))
    assert rx.receive(1, command[:-1]) is None
    body = rx.receive(2 * _TARGET_US, command[-1:])
    assert body is not None
    for index, uid in enumerate(branch):
        node = _Actuator(uid, Assignment(1, 0))
        assert not node.apply(0, index, reply[:-4])
        wrong_count = body[:3] + bytes((depth + 1,)) + body[4:]
        assert not node.apply(0, index, wrong_count)
        assert not node.apply(1, index, body)
        assert node.apply(0, index, body)
        assert node.value == 1000 + uid
        assert not node.apply(0, index, body)
        replacement = _Actuator(uid + _N, Assignment(1, 0))
        assert not replacement.apply(0, index, body)
        assert replacement.value == 0
    damaged = bytes((command[0] ^ 1,)) + command[1:]
    assert _Window(1, len(command)).receive(1, damaged) is None


@pytest.mark.parametrize("gap", _LINKS)
def test_reconnect_during_staging(gap: int) -> None:
    edges = frozenset({gap})
    cut = Fault(edges, edges)
    for count in range(_N + 1):
        degraded = _Map.begin(2, cut)
        degraded.stage(count)
        assert degraded.ready(cut) == (count == _N)
        # A repair after any ACK, even at the unused middle span, changes
        # the full inventory. Completing the old ACK set cannot resume service.
        assert not degraded.ready(_HEALTHY)
        degraded.stage(_N)
        assert not degraded.ready(_HEALTHY)
        fresh = _Map.begin(3, _HEALTHY)
        fresh.staged.update(degraded.staged)
        assert not fresh.ready(_HEALTHY)
        fresh.stage(_N)
        fresh.staged[1].epoch = 2
        assert not fresh.ready(_HEALTHY)
        fresh.stage(_N)
        fresh.staged[1].parent = 1
        assert not fresh.ready(_HEALTHY)
        fresh.stage(_N)
        assert fresh.ready(_HEALTHY)
        for port, branch in enumerate(fresh.branches):
            body = _train(branch, 3)[:-4]
            for index, uid in enumerate(branch):
                node = _Actuator(uid, fresh.staged[uid])
                assert not node.apply(port, index, _train(branch, 2)[:-4])
                assert not node.apply(1 - port, index, body)
                assert node.apply(port, index, body)


@pytest.mark.parametrize("action", [_WRITE, _TOGGLE])
@pytest.mark.parametrize("gap", _LINKS)
def test_lost_reply_across_reassignment(action: int, gap: int) -> None:
    edges = frozenset({gap})
    cut = Fault(edges, edges)
    original = _Map.begin(1, _HEALTHY)
    original.stage(_N)
    assert original.ready(_HEALTHY)
    retry = _Hold().observe(2, _inventory(cut))
    retry.stage(_N)
    assert retry.ready(cut)
    for port, branch in enumerate(original.branches):
        root = port * (_N + 1)
        command = _train(branch, 1, action)
        for index, uid in enumerate(branch):
            node = _Actuator(uid, original.staged[uid])
            assert node.apply(port, index, command[:-4])
            effect = node.value
            assert effect != 0
            if cut.probe((root, *branch[: index + 1])):
                continue
            # Power fails after the effect and before acknowledgement.
            node.assignment = None
            late = command[:2] + bytes((2,)) + command[3:-4]
            assert not node.apply(port, index, late)
            node.assignment = retry.staged[uid]
            target = retry.branches[1 - port]
            replay = _train(target, 2, action)
            assert node.apply(1 - port, target.index(uid), replay[:-4])
            assert node.value == (effect if action == _WRITE else 0)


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


def test_telemetry_is_not_a_post_validation_ack() -> None:
    early = _trace(_N, 1)
    late = _trace(_N, 1, wait_for_request=True)
    assert early.complete == late.complete
    assert early.returned < _TARGET_US < late.returned
    assert late.returned == pytest.approx(2 * early.complete[-1] + 3)


def test_unequal_branches_need_a_latch() -> None:
    short, long = _trace(2, 2), _trace(6, 2)
    for trace in (short, long):
        assert trace.returned < _TARGET_US
        assert trace.first[-1] - trace.first[0] < _SKEW_US
    completions = short.complete + long.complete
    assert max(completions) - min(completions) > _SKEW_US
    # Applying the previous validated train at the next first-byte marker
    # is feasible for this example only if every output was ready in time.
    markers = short.first + long.first
    assert max(completions) < _TARGET_US
    assert max(markers) - min(markers) < _SKEW_US


# Aligned AC service. Round character times outwards to integer ns.
_FAST = floor(10000 / (_MAX * _ratio_bound(_DRIFT)))
_SLOW = ceil(10000 * _ratio_bound(_DRIFT) / _MIN)
_FORWARD = 3000
_PERIOD = _TARGET_US * 1000


def _characters(depth: int) -> int:
    return 1 + ceil(8 * (8 + 4 * depth) / 6)


def _grid(time: int, width: int, phase: int) -> int:
    return time + (phase - time) % width


@dataclass(frozen=True)
class Stream:
    """Frame start times and peak completed RX characters awaiting TX start."""

    starts: list[int]
    peak: int


def _prefill(size: int) -> int:
    return 1 + ceil((size - 1) * (_SLOW - _FAST) / _SLOW)


def _relay(
    starts: list[int],
    size: int,
    link: tuple[int, int],
    phase: int,
    *,
    fixed: bool = False,
) -> Stream:
    rx, tx = link
    # Delay sync until even the tail can meet its continuous TX deadline.
    lead = rx + _FORWARD + (size - 1) * max(0, rx - tx)
    if fixed:
        lead = _prefill(size) * rx + _FORWARD
    output: list[int] = []
    free = 0
    for start in starts:
        launch = _grid(max(free, start + lead), tx, phase)
        output.append(launch)
        free = launch + size * tx

    # Count across frame boundaries. TX start frees a slot before a tied RX.
    departures = [t + j * tx for t in output for j in range(size)]
    peak = 0
    for frame, start in enumerate(starts):
        for j in range(size):
            index = frame * size + j
            arrival = start + (j + 1) * rx
            assert departures[index] >= arrival + _FORWARD
            peak = max(peak, index + 1 - bisect_right(departures, arrival))
    return Stream(output, peak)


def _capacity(size: int, grids: int, *, fixed: bool = False) -> int:
    # Each preceding grid contributes less than one slow character of slip.
    if fixed:
        return max(
            ceil(
                (
                    _prefill(size) * rx
                    + _FORWARD
                    + (size - 1) * max(0, tx - rx)
                    + grids * _SLOW
                )
                / tx
            )
            for rx, tx in product((_FAST, _SLOW), repeat=2)
        )
    span = _SLOW + _FORWARD + (size - 1) * (_SLOW - _FAST)
    return ceil((span + grids * _SLOW) / _FAST)


@pytest.mark.parametrize(
    ("depth", "size", "gap", "capacity"), [(4, 33, 3, 13), (8, 55, 5, 24)]
)
def test_sustained_forwarding(depth: int, size: int, gap: int, capacity: int) -> None:
    assert _characters(depth) == size
    assert _capacity(size, 2 * depth) == capacity
    assert (size + gap - 1) * _FAST < size * _SLOW <= (size + gap) * _FAST
    # A single overloaded relay defeats any finite queue.
    for filler in (0, gap - 1, gap):
        period = (size + filler) * _FAST
        starts = [i * period for i in range(128)]
        result = _relay(starts, size, (_FAST, _SLOW), 0)
        growth = result.starts[-1] - starts[-1] - result.starts[0]
        if filler < gap:
            assert growth == (len(starts) - 1) * (size * _SLOW - period)
        else:
            assert abs(growth) < _SLOW
        assert (result.peak > capacity) == (filler < gap)


@pytest.mark.parametrize("depth", range(1, _N + 1))
@pytest.mark.parametrize("fixed", [False, True])
def test_periodic_forwarding(depth: int, *, fixed: bool) -> None:
    size = _characters(depth)
    assert size * _SLOW <= _PERIOD
    mid = (_FAST + _SLOW) // 2
    for first, second in product((_FAST, mid, _SLOW), repeat=2):
        widths = (first, second) * depth
        starts = [_grid(i * _PERIOD, first, 0) for i in range(128)]
        for hop, (rx, tx) in enumerate(pairwise(widths), 1):
            stream = _relay(starts, size, (rx, tx), hop * 7919 % tx, fixed=fixed)
            assert stream.peak <= _capacity(size, hop + 1, fixed=fixed)
            starts = stream.starts


@pytest.mark.parametrize(("depth", "count", "capacity"), [(4, 4, 15), (8, 6, 27)])
def test_fixed_prefill(depth: int, count: int, capacity: int) -> None:
    size = _characters(depth)
    assert _prefill(size) == count
    assert _capacity(size, 2 * depth, fixed=True) == capacity
    needed = (size - 1) * (_SLOW - _FAST)
    assert (count - 2) * _SLOW < needed <= (count - 1) * _SLOW


def _return_dependencies(depth: int) -> tuple[int, ...]:
    """Index of the last required input character, including the sync at zero."""
    size = _characters(depth)
    body_bits = 8 * (_OVERHEAD - 4 + _SLOT * depth)
    # Re-encode from whole decoded bytes, including the cached slot rewrite.
    # Any output symbol touching CRC (even a mixed body/CRC symbol) waits
    # for the complete inbound frame so a corrupt child trailer cannot gain
    # a fresh valid CRC on the way back to the supervisor.
    dependencies = [0]
    for symbol in range(1, size):
        symbol_end = 6 * symbol
        last_byte_end = 8 * ceil(symbol_end / 8)
        dependencies.append(
            ceil(last_byte_end / 6) if symbol_end <= body_bits else size - 1
        )
    return tuple(dependencies)


def _branch_deadlines(
    depth: int, rates: tuple[int, ...], *, boundary_wait: bool
) -> tuple[int, int]:
    """Latest command and early telemetry wire completion from launch, in ns."""
    if depth == 0:
        return 0, 0
    size = _characters(depth)
    command = tuple(range(size))
    reply = _return_dependencies(depth)
    # Latest start on the preceding wire, indexed by its character duration.
    latest = dict.fromkeys(rates, 0)
    command_end = 0
    for hop in range(1, 2 * depth):
        if hop == depth:
            command_end = max(start + size * width for width, start in latest.items())
            # The endpoint triggers from command sync and sends an already
            # sampled reply. Each return relay rewrites and checks the CRC.
            dependencies = (0,)
        else:
            dependencies = command if hop < depth else reply
        latest = {
            tx: max(
                start
                + max(
                    (required + 1) * rx - index * tx
                    for index, required in enumerate(dependencies)
                )
                for rx, start in latest.items()
            )
            + _FORWARD
            + (tx if boundary_wait else 0)
            for tx in rates
        }
    return command_end, max(start + size * width for width, start in latest.items())


@pytest.mark.parametrize("depth", range(1, _N + 1))
def test_streamed_return_crc_gates_mixed_and_trailer_symbols(depth: int) -> None:
    dependencies = _return_dependencies(depth)
    body_bytes = _OVERHEAD - 4 + _SLOT * depth
    first_crc_symbol = 1 + (8 * body_bytes) // 6
    assert dependencies[0] == 0
    assert dependencies[first_crc_symbol - 1] < len(dependencies) - 1
    assert dependencies[first_crc_symbol:] == (len(dependencies) - 1,) * (
        len(dependencies) - first_crc_symbol
    )
    # The first 6-bit symbol cannot be re-encoded until byte zero has
    # arrived, even though a transparent command relay can copy it sooner.
    first_byte_ready = 2
    assert dependencies[1] == first_byte_ready


def test_streamed_return_deadlines_retain_independent_branches() -> None:
    nominal = (10_000,)
    envelope = (_FAST, _SLOW)
    balanced = _branch_deadlines(4, envelope, boundary_wait=True)
    short = _branch_deadlines(2, envelope, boundary_wait=True)
    long = _branch_deadlines(6, envelope, boundary_wait=True)
    deepest = _branch_deadlines(8, envelope, boundary_wait=True)
    assert _branch_deadlines(0, envelope, boundary_wait=True) == (0, 0)
    assert short[1] < _PERIOD < balanced[1] < long[1] < deepest[1]
    assert short[0] < balanced[0] < _PERIOD < long[0] < deepest[0]
    assert long[1] < 2 * _PERIOD < deepest[1]
    assert _branch_deadlines(4, nominal, boundary_wait=False)[1] < _PERIOD
    assert _branch_deadlines(8, nominal, boundary_wait=False)[1] > _PERIOD


@pytest.mark.parametrize(
    ("depth", "nominal", "envelope"),
    [
        (2, (243_000, 319_000), (264_000, 380_320)),
        (4, (369_000, 571_000), (440_700, 717_360)),
        (6, (505_000, 833_000), (645_836, 1_083_654)),
        (8, (641_000, 1_095_000), (868_968, 1_467_944)),
    ],
)
def test_streamed_return_documented_deadlines(
    depth: int, nominal: tuple[int, int], envelope: tuple[int, int]
) -> None:
    assert _branch_deadlines(depth, (10_000,), boundary_wait=False) == nominal
    assert _branch_deadlines(depth, (_FAST, _SLOW), boundary_wait=True) == envelope
