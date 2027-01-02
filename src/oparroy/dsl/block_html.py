"""Inspect one hierarchy level by bundle and parent net, before flattening."""

import re
from collections import Counter
from html import escape
from pathlib import Path
from string import Template

from oparroy.dsl._signals import Endpoint, Group, Signal, groups
from oparroy.dsl.ir import Circuit, DefinitionError, PortDirection, natural_key
from oparroy.dsl.subcircuit import Subcircuit

type _Hint = tuple[str, str]
_INPUT = PortDirection.INPUT
_OUTPUT = PortDirection.OUTPUT


def _tokens(name: str) -> list[str]:
    return re.findall("[A-Z]+|[0-9]+", name.upper())


def _review(signal: Signal) -> _Hint:
    """Give naming clues, never an electrical verdict."""
    if not signal.net:
        return "check", "Unbound port"
    if any(e.member and e.member != signal.member for e in signal.ends):
        return "check", "Member changed"
    names = {e.port for e in signal.ends}
    tokens = {t for name in names | {signal.net} for t in _tokens(name)}
    if {"SDA", "SCL"} <= tokens:
        return "check", "SDA / SCL"
    if sum(e.direction == _OUTPUT for e in signal.ends) > 1:
        return "check", "Multiple outputs"
    if {"TX", "RX"} <= tokens:
        return _serial(signal.ends)
    return _aliases(signal, names)


def _aliases(signal: Signal, names: set[str]) -> _Hint:
    if len(names) > 1:
        return "rename", "Port rename"
    if names and signal.net not in names:
        return "rename", "Net alias"
    return "same", "Same name" if names else "No instance port"


def _serial(ends: tuple[Endpoint, ...]) -> _Hint:
    """Only label a direction when declarations and lane names support it."""
    tx = [e for e in ends if "TX" in _tokens(e.port)]
    rx = [e for e in ends if "RX" in _tokens(e.port)]
    if any(e.direction == _INPUT for e in tx) or any(
        e.direction == _OUTPUT for e in rx
    ):
        return "check", "TX / RX direction"
    tx = [e for e in tx if e.direction == _OUTPUT]
    rx = [e for e in rx if e.direction == _INPUT]
    if len(tx) == len(rx) == 1:
        lane = _tokens(tx[0].port)
        lane[lane.index("TX")] = "RX"
        if lane != _tokens(rx[0].port):
            return "check", "TX / RX names"
        return "serial", "TX → RX"
    return "rename", "TX / RX"


def _path(end: Endpoint) -> str:
    return end.instance + (f".{end.face}" if end.face else "")


def _endpoint(end: Endpoint, signal: Signal) -> str:
    direction = {None: "?", _INPUT: "in", _OUTPUT: "out", PortDirection.INOUT: "in/out"}
    owner = escape(_path(end))
    name = escape(end.port)
    if end.member:
        member = escape(end.member)
        if end.member != signal.member:
            member = f"<mark>{member}</mark>"
        owner += f".{member}"
    if end.port != signal.net:
        name = f"<mark>{name}</mark>"
    return (
        f'<span class="end"><small>{direction[end.direction]}</small> '
        f"{owner} <b>{name}</b></span>"
    )


def _row(signal: Signal, hint: _Hint) -> str:
    kind, label = hint
    ends = sorted(signal.ends, key=lambda e: (e.direction != _OUTPUT, not e.face))
    ports = "".join(_endpoint(e, signal) for e in ends)
    return (
        f'<tr class="{kind}"><td>{escape(signal.member)}</td>'
        f'<th scope="row">{escape(signal.net) or "—"}</th>'
        f'<td>{ports}</td><td><span class="hint">{label}</span></td></tr>'
    )


def _section(group: Group, *, expanded: bool) -> str:
    hints = [_review(s) for s in group.signals]
    counts = Counter(kind for kind, _ in hints)
    badges = "".join(
        f'<span class="{kind} hint">{counts[kind]} {label}</span>'
        for kind, label in (
            ("check", "check"),
            ("serial", "TX → RX"),
            ("rename", "renamed"),
        )
        if counts[kind]
    )
    faces = dict.fromkeys(_path(e) for s in group.signals for e in s.ends if e.face)
    peers = escape("  /  ".join(faces))
    rows = "\n".join(_row(s, h) for s, h in zip(group.signals, hints, strict=True))
    opened = " open" if counts["check"] or expanded else ""
    return (
        f"<details{opened}><summary><strong>{escape(group.name)}</strong>"
        f'<span class="peers">{peers}</span><span>{badges}</span>'
        f'<span class="count">{len(hints)}</span></summary>\n'
        '<div class="scroll"><table><thead><tr><th>Member</th><th>Parent net</th>'
        "<th>Instance ports</th><th>Review</th></tr></thead>\n"
        f"<tbody>{rows}</tbody></table></div></details>"
    )


def _drawings(circuit: Circuit) -> str:
    drawings = []
    children = circuit.instances
    for name in sorted(children, key=natural_key):
        child = children[name]
        source = child.subcircuit
        if isinstance(source, Subcircuit):
            try:
                svg = source.schematic(child.circuit)
            except DefinitionError as exc:
                svg = f'<p role="alert">Schematic unavailable. {escape(str(exc))}</p>'
            if svg:
                drawings.append(
                    f"<details open><summary><strong>{escape(name)}</strong>"
                    f' Schematic</summary><div class="scroll">{svg}</div>'
                    f'<button hidden type="button" data-instance="{escape(name)}">'
                    f"Show {escape(name)} connections</button></details>"
                )
    return "\n".join(drawings)


def to_block_html(circuit: Circuit) -> str:
    """Return a standalone, searchable review of direct instance bindings.

    Use the hierarchical capture. Names and declared directions give review
    hints only. A parent net can participate in more than one bundle.
    """
    items = groups(circuit)
    # Prefer a complete link over an unconnected boundary connector.
    first = next(
        (
            g
            for g in items
            if any(sum(bool(e.face) for e in s.ends) > 1 for s in g.signals)
        ),
        items[0] if items else None,
    )
    sections = "\n".join(_section(g, expanded=g is first) for g in items)
    template = Template(
        Path(__file__).with_name("block.html").read_text(encoding="utf-8")
    )
    return template.substitute(
        name=escape(circuit.name),
        instances=len(circuit.instances),
        bundles=sum(g.bundle for g in items),
        nets=len({s.net for g in items for s in g.signals if s.net}),
        drawings=_drawings(circuit),
        sections=sections or "<p>No instance ports at this level.</p>",
    )
