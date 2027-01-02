"""Place two-terminal symbols on a reviewed grid of horizontal nets.

Each row segment ends at the outermost contacts on that net. The same
contacts drive the pin check, symbol orientation, leads and junctions.
A split device can expose a physical pin on more than one symbol.
"""

from collections import defaultdict
from dataclasses import dataclass
from html import escape

from oparroy.dsl.ir import Circuit, DefinitionError


@dataclass(frozen=True)
class Glyph:
    """A symbol drawn left to right from the first pin to the second."""

    symbol: str
    pins: tuple[str, str]
    path: str


RESISTOR = Glyph("Device:R", ("1", "2"), "M-30 0H-25M-25 -9H25V9H-25ZM25 0H30")
CAPACITOR = Glyph("Device:C", ("1", "2"), "M-30 0H-5M-5 -19V19M5 -19V19M5 0H30")
_SCHOTTKY = "M-30 0H-14M-14 -15L14 0L-14 15ZM14 0H30M7 -11V-17H14V17H21V11"
CLAMP = Glyph("Diode:BAT54S", ("1", "3"), _SCHOTTKY)
PUMP = Glyph("Diode:BAT54S", ("3", "2"), _SCHOTTKY)

_MIN_SPAN = 60
_JUNCTION = 3

type Contact = tuple[str, int]  # net and x coordinate on its row
type _Point = tuple[int, int]


@dataclass(frozen=True)
class Branch:
    """One glyph between two contacts, in physical pin order."""

    ref: str
    glyph: Glyph
    start: Contact
    end: Contact


@dataclass(frozen=True)
class Sheet:
    """A small circuit with one horizontal span per net and named port anchors."""

    title: str
    rows: dict[str, int]
    ports: dict[str, int]
    branches: tuple[Branch, ...]

    def _check(self, circuit: Circuit) -> None:
        refs = {b.ref for b in self.branches}
        if diff := refs ^ circuit.parts.keys():
            raise DefinitionError(f"Schematic part mismatch: {sorted(diff)}")
        if circuit.instances:
            raise DefinitionError(f"Undrawn instances: {sorted(circuit.instances)}")
        if diff := self.ports.keys() ^ circuit.ports.keys():
            raise DefinitionError(f"Schematic port mismatch: {sorted(diff)}")
        if diff := self.rows.keys() ^ circuit.nets.keys():
            raise DefinitionError(f"Schematic net mismatch: {sorted(diff)}")
        self._check_pins(circuit)

    def _check_pins(self, circuit: Circuit) -> None:
        remaining = {
            (p.ref, pin.number) for p in circuit.parts.values() for pin in p.pins
        }
        units = set()
        for branch in self.branches:
            part = circuit.parts[branch.ref]
            if part.symbol.ref != branch.glyph.symbol:
                raise DefinitionError(f"{part.ref}: unexpected {part.symbol.ref}")
            unit = (part.ref, branch.glyph.pins)
            if unit in units:
                raise DefinitionError(f"{part.ref}: duplicate symbol for {unit[1]}")
            units.add(unit)
            contacts = (branch.start, branch.end)
            for pin, (net, _) in zip(branch.glyph.pins, contacts, strict=True):
                actual = part.pin(pin).net
                if actual is None or actual.name != net:
                    found = actual.name if actual else "open"
                    raise DefinitionError(
                        f"{part.ref}.{pin}: expected {net}, got {found}"
                    )
                remaining.discard((part.ref, pin))
        if remaining:
            raise DefinitionError(f"Undrawn pins: {sorted(remaining)}")

    def _check_spans(self, contacts: dict[str, list[int]]) -> None:
        # Reserve each net including the contacts. A branch may touch the
        # row at either endpoint, but its open interval must be clear.
        occupied: set[_Point] = set()
        for net, xs in contacts.items():
            span = {(x, self.rows[net]) for x in range(min(xs), max(xs) + 1)}
            if occupied & span:
                raise DefinitionError(f"{net}: overlapping schematic nets")
            occupied.update(span)
        for branch in self.branches:
            x, y = self._point(branch.start)
            u, v = self._point(branch.end)
            if (x != u and y != v) or abs(x - u) + abs(y - v) < _MIN_SPAN:
                raise DefinitionError(f"{branch.ref}: symbol needs a straight span")
            span = {(i, y) for i in range(min(x, u) + 1, max(x, u))}
            span.update((x, j) for j in range(min(y, v) + 1, max(y, v)))
            if occupied & span:
                raise DefinitionError(f"{branch.ref}: overlapping schematic branch")
            occupied.update(span)

    def _point(self, contact: Contact) -> _Point:
        net, x = contact
        return x, self.rows[net]

    def svg(self, circuit: Circuit) -> str:
        """Match this layout against the capture before emitting any SVG."""
        self._check(circuit)
        contacts: dict[str, list[int]] = defaultdict(list)
        labels = []
        for net, x in self.ports.items():
            contacts[net].append(x)
            labels.append(_port(net, x, self.rows[net]))
        for branch in self.branches:
            for net, x in (branch.start, branch.end):
                contacts[net].append(x)
        self._check_spans(contacts)
        symbols = []
        for branch in self.branches:
            value = str(circuit.parts[branch.ref].value)
            symbols.append(
                _draw(branch, self._point(branch.start), self._point(branch.end), value)
            )
        wires = []
        for net, xs in contacts.items():
            left, right = min(xs), max(xs)
            y = self.rows[net]
            wires.append(
                f'<path d="M{left} {y}H{right}"><title>{escape(net)}</title></path>'
            )
            for x in sorted(set(xs)):
                degree = xs.count(x) + (left < x) + (x < right)
                if degree >= _JUNCTION:
                    wires.append(f'<circle cx="{x}" cy="{y}" r="4" fill="#136956"/>')
            if net not in self.ports:
                labels.append(
                    f'<text x="{left + 12}" y="{y - 12}">{escape(net)}</text>'
                )
        return "\n".join(
            [
                (
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940 410" '
                    'font-family="monospace" font-size="16" text-anchor="middle">'
                ),
                f"<title>{escape(self.title)}</title>",
                '<rect width="940" height="410" fill="white"/>',
                (
                    f'<text x="36" y="38" text-anchor="start" fill="#20363f" '
                    'font-family="sans-serif" font-weight="bold" font-size="21">'
                    f"{escape(self.title)}</text>"
                ),
                '<g stroke="#136956" stroke-width="2.5" fill="none">',
                *wires,
                "</g>",
                *symbols,
                '<g fill="#136956">',
                *labels,
                "</g>",
                "</svg>",
                "",
            ]
        )


def _draw(branch: Branch, start: _Point, end: _Point, value: str) -> str:
    x1, y1 = start
    x2, y2 = end
    dx, dy = x2 - x1, y2 - y1
    angle = (90 if dy > 0 else -90) if dy else (0 if dx > 0 else 180)
    half = abs(dx + dy) / 2
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    label_x, label_y, align = (38, -4, "start") if dy else (0, -49, "middle")
    first, second = branch.glyph.pins
    ref = escape(branch.ref)
    return (
        f'<g transform="translate({x:g} {y:g})" fill="#223441">'
        f"<title>{ref} · {first} to {second}</title>"
        f'<g transform="rotate({angle})" fill="none" stroke-width="2.5">'
        f'<path stroke="#136956" d="M-{half:g} 0H-30M30 0H{half:g}"/>'
        f'<path stroke="#223441" d="{branch.glyph.path}"/></g>'
        f'<g text-anchor="{align}"><text x="{label_x}" y="{label_y}" '
        f'font-weight="bold">{ref}</text>'
        f'<text x="{label_x}" y="{label_y + 20}">{escape(value)}</text></g>'
        f'<g font-size="12" fill="#596c77">{_numbers(branch, angle)}</g></g>'
    )


def _numbers(branch: Branch, angle: int) -> str:
    labels = []
    for offset, pin in zip((-39, 39), branch.glyph.pins, strict=True):
        pos = -offset if angle in (-90, 180) else offset
        x, y = (-13, pos + 4) if angle in (-90, 90) else (pos, 18)
        labels.append(f'<text x="{x}" y="{y}">{pin}</text>')
    return "".join(labels)


def _port(name: str, x: int, y: int) -> str:
    if name == "GND":
        return (
            f'<g transform="translate({x} {y})"><path stroke="#136956" '
            'stroke-width="2.5" d="M0 0V18M-17 18H17M-11 24H11M-5 30H5"/>'
            '<text y="52">GND</text></g>'
        )
    return (
        f'<circle cx="{x}" cy="{y}" r="4" fill="white" stroke="#136956" '
        f'stroke-width="2.5"/><text x="{x}" y="{y - 15}">{escape(name)}</text>'
    )
