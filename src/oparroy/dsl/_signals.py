"""Recover one level of interface wiring from the unflattened capture."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from oparroy.dsl.ir import Circuit, Net, PortDirection, natural_key


@dataclass(frozen=True)
class Endpoint:
    """A child port with its local signal name and optional bundle alias."""

    instance: str
    port: str
    direction: PortDirection | None
    face: str = ""
    member: str = ""


@dataclass(frozen=True)
class Signal:
    """One parent net and all its visible child endpoints."""

    net: str
    member: str
    ends: tuple[Endpoint, ...]


@dataclass(frozen=True)
class Group:
    """A declared or inferred bundle, or individual nets with the same peers."""

    name: str
    signals: tuple[Signal, ...]
    bundle: bool


type _Ends = dict[Net, list[Endpoint]]
type _Peers = dict[tuple[str, ...], list[Signal]]


@dataclass(frozen=True)
class _Face:
    name: str
    members: dict[str, Net]
    instance: str = ""

    @property
    def nets(self) -> set[Net]:
        return set(self.members.values())


def _interfaces(circuit: Circuit) -> tuple[list[_Face], _Ends, list[Endpoint]]:
    """Index each bound port once per alias. Never join unrelated open ports."""
    faces = []
    ends: _Ends = defaultdict(list)
    opened = []
    instances = circuit.instances
    for name in sorted(instances, key=natural_key):
        child = instances[name]
        bindings = child.connections
        covered = set()
        bundles = child.circuit.bundles
        for face in sorted(bundles, key=natural_key):
            members = {}
            for member in sorted(bundles[face], key=natural_key):
                port = bundles[face][member]
                if port.name in bindings:
                    net = bindings[port.name]
                    members[member] = net
                    covered.add(port)
                    ends[net].append(
                        Endpoint(name, port.name, port.direction, face, member)
                    )
            if members:
                faces.append(_Face(face, members, name))
        for port in sorted(
            child.circuit.ports.values(), key=lambda p: natural_key(p.name)
        ):
            if port not in covered:
                end = Endpoint(name, port.name, port.direction)
                if port.name in bindings:
                    ends[bindings[port.name]].append(end)
                else:
                    opened.append(end)
    return faces, ends, opened


type _Aliases = dict[tuple[str, str], set[Net]]


def _bundle(face: _Face, ends: _Ends, aliases: _Aliases, shared: Counter[Net]) -> Group:
    """Select a face by all its wires so shared rails cannot join adjacent links."""
    nets = face.nets
    seen = set()
    rows = []
    for member in sorted(face.members, key=natural_key):
        net = face.members[member]
        if net not in seen:
            visible = tuple(
                end
                for end in ends[net]
                if shared[net] <= 1
                or not end.face
                or aliases[end.instance, end.face] <= nets
            )
            rows.append(Signal(net.name, member, visible))
            seen.add(net)
    name = f"{face.instance}.{face.name}" if face.instance else face.name
    return Group(name, tuple(rows), bundle=True)


def groups(circuit: Circuit) -> tuple[Group, ...]:
    """Inspect parent bundles first, then mapped faces and remaining scalar nets.

    When a mapping replaces a named parent bundle, take the first face
    as the member reference. Compare by net identity so a crossed pair
    stays in one group with the actual member at each end.
    """
    faces, ends, opened = _interfaces(circuit)
    parent = circuit.bundles
    bundles = [
        _Face(name, dict(parent[name])) for name in sorted(parent, key=natural_key)
    ]
    aliases = {(f.instance, f.name): f.nets for f in faces}
    # A member unique to one parent bundle still shows a partially wired
    # child. Count inferred faces separately so they cannot mask that tap.
    declared = Counter(net for b in bundles for net in b.nets)
    inferred = Counter(net for f in faces for net in f.nets)
    for face in faces:
        if not any(face.nets <= b.nets for b in bundles):
            bundles.append(face)
    result = [
        _bundle(face, ends, aliases, inferred if face.instance else declared)
        for face in bundles
    ]
    covered = {net for face in bundles for net in face.members.values()}
    peers: _Peers = defaultdict(list)
    for net in sorted(ends.keys() - covered, key=lambda n: natural_key(n.name)):
        names = tuple(dict.fromkeys(e.instance for e in ends[net]))
        peers[names].append(Signal(net.name, "", tuple(ends[net])))
    for end in opened:
        peers[end.instance,].append(Signal("", "", (end,)))
    result.extend(
        Group(" · ".join(names), tuple(peers[names]), bundle=False)
        for names in sorted(peers, key=lambda ns: tuple(map(natural_key, ns)))
    )
    return tuple(result)
