"""Typed jellybean parts (DESIGN.md §7): real classes for common parts.

Common passives and transistors get typed classes so the type checker
and autocomplete cover declaration and connection alike; one-off parts
stay string-declared (``Circuit.part(symbol=...)``). Pin names are
keyword-only parameters in the class signature — construction carries
the wiring, ``Circuit.part`` places and connects in one step, and a
missing or misspelled pin fails at construction. A value is a literal
string, a ``ValueRange``, a ``DividerHalf``, or a ``Generator``; it may
be positional only for unpolarized two-pin parts (``Resistor``,
``Capacitor``), and anything direction-sensitive is keyword-only
throughout. Classes accrete as captures need them (YAGNI — no
speculative zoo). Footprints default per class — subclass per
footprint bin (``class R0603(Resistor)``) — overridable per instance.

Multi-unit packages (a quad switch, a BAT54ADW) follow KiCad's unit
model (DESIGN.md §7): ``MultiUnitPart`` declares the placed unit
subset with typed per-unit pin names; construction places but wires
nothing — units wire individually through typed handles
(``board.connect(net, u1.unit(1).anode)``) or pack into subcircuit
component sockets (``SocketSpec``) at instantiation. Parts whose units
are used as one element, like the BAT54S series pair, stay
package-as-one-part — as does KiCad's own library.

Error policy: a missing or misspelled pin on the built-in classes is
signature misuse and raises ``TypeError`` from argument binding;
``DefinitionError`` is for IR-level violations (including the
``TypedPart`` validation that guards subclasses forwarding
hand-built kwargs).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from oparroy.dsl.ir import Bundle, DefinitionError, Residuals, SocketSpec

if TYPE_CHECKING:
    from oparroy.dsl.ir import Net, PinLimits
    from oparroy.dsl.values import DividerHalf, Generator, ValueBin, ValueRange


class TypedPart:
    """A typed part spec: symbol, value, footprint, and pin wiring.

    Subclasses fix ``symbol`` and ``pin_map`` (keyword name → pin
    number, or a tuple of numbers for a keyword owning several pins)
    and declare the pins as keyword-only parameters, then pass the
    collected wiring here. ``Circuit.part`` consumes the spec.

    Every pin in ``pin_map`` is required unless the subclass narrows
    ``required_pins`` — a many-pinned part placed with unused pins (an
    MCU) wires the pins it uses and leaves the rest unconnected, which
    the checker's unconnected-pin warnings then report by name.
    """

    symbol: ClassVar[str]
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]]
    default_value: ClassVar[str | None] = None
    default_footprint: ClassVar[str | None] = None
    required_pins: ClassVar[frozenset[str] | None] = None
    #: Electrical residual magnitudes (``PartsDb.bind`` threads the
    #: record's in); placement copies them onto the placed part.
    residuals: ClassVar[Residuals | None] = None
    #: Operating ranges keyed by physical pin number.
    pin_limits: ClassVar[tuple[PinLimits, ...]] = ()
    #: Partial-power-down (Ioff) support from the parts DB record,
    #: threaded like ``residuals``: None means no data, False means
    #: the datasheet specifies none.
    partial_power_down: ClassVar[bool | None] = None
    #: The stocked value grid (``ValueBin``) from the parts DB record,
    #: threaded like ``residuals``: the solve pass resolves value specs
    #: against it; None means no bin.
    value_bin: ClassVar[ValueBin | None] = None

    def __init__(
        self,
        value: str | ValueRange | DividerHalf | Generator | None,
        footprint: str | None,
        nets: dict[str, Net | str],
    ) -> None:
        unknown = sorted(nets.keys() - self.pin_map.keys())
        if unknown:
            msg = f"{type(self).__name__} has no pins {unknown}"
            raise DefinitionError(msg)
        required = self.required_pins
        if required is None:
            required = frozenset(self.pin_map)
        missing = sorted(required - nets.keys())
        if missing:
            msg = f"{type(self).__name__} is missing pins {missing}"
            raise DefinitionError(msg)
        self.value = self.default_value if value is None else value
        self.footprint = self.default_footprint if footprint is None else footprint
        self._nets = dict(nets)

    @property
    def nets(self) -> dict[str, Net | str]:
        """Wiring by pin keyword name, as passed at construction."""
        return dict(self._nets)


class Resistor(TypedPart):
    """Unpolarized resistor (``Device:R``); pins ``a``/``b`` are 1/2."""

    symbol = "Device:R"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {"a": "1", "b": "2"}

    def __init__(
        self,
        value: str | ValueRange | DividerHalf | Generator,
        *,
        a: Net | str,
        b: Net | str,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"a": a, "b": b})


class Capacitor(TypedPart):
    """Unpolarized capacitor (``Device:C``); pins ``a``/``b`` are 1/2."""

    symbol = "Device:C"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {"a": "1", "b": "2"}

    def __init__(
        self,
        value: str | ValueRange | Generator,
        *,
        a: Net | str,
        b: Net | str,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"a": a, "b": b})


class Inductor(TypedPart):
    """Unpolarized inductor (``Device:L``); pins ``a``/``b`` are 1/2."""

    symbol = "Device:L"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {"a": "1", "b": "2"}

    def __init__(
        self,
        value: str,
        *,
        a: Net | str,
        b: Net | str,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"a": a, "b": b})


class Diode(TypedPart):
    """Single diode (``Device:D``); ``anode`` is pin 2, ``cathode`` pin 1.

    Keyword-only: orientation is the whole point of a diode. No
    class-default footprint — subclass per footprint bin, like
    ``Resistor``/``Capacitor``.
    """

    symbol = "Device:D"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "anode": "2",
        "cathode": "1",
    }

    def __init__(
        self,
        *,
        anode: Net | str,
        cathode: Net | str,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"anode": anode, "cathode": cathode})


class MultiUnitPart(TypedPart):
    """A multi-unit package (a quad switch, a BAT54ADW): units wire singly.

    Subclasses fix ``symbol`` and ``unit_pins`` — placed unit number →
    pin keyword → physical pin number. The declared units are the
    placed subset (DESIGN.md §7): unplaced units materialize no pins,
    and one physical pin repeating *across* units (the BAT54ADW
    anodes) is the shared-pin case — it sits on one net. Construction
    places but wires nothing: units wire at board level through typed
    handles (``board.connect(net, u1.unit(1).anode)``) or pack into
    subcircuit component sockets at instantiation.
    """

    unit_pins: ClassVar[dict[int, dict[str, str]]]

    def __init__(
        self, *, value: str | None = None, footprint: str | None = None
    ) -> None:
        self.value = self.default_value if value is None else value
        self.footprint = self.default_footprint if footprint is None else footprint
        self._nets: dict[str, Net | str] = {}


class Bat54adw(MultiUnitPart):
    """BAT54ADW quad Schottky (``Diode:BAT54ADW``, SOT-363): two com-anode pairs.

    Units 1/2 share anode pin 6, units 3/4 share anode pin 3. Unit
    pins follow the ``DiodeSocket`` protocol (``anode``/``cathode``),
    so any unit packs into a diode socket.
    """

    symbol = "Diode:BAT54ADW"
    unit_pins: ClassVar[dict[int, dict[str, str]]] = {
        1: {"cathode": "1", "anode": "6"},
        2: {"cathode": "2", "anode": "6"},
        3: {"anode": "3", "cathode": "4"},
        4: {"anode": "3", "cathode": "5"},
    }
    default_value = "BAT54ADW"
    default_footprint = "Package_TO_SOT_SMD:SOT-363_SC-70-6"


class DiodeSocket(SocketSpec):
    """A single-diode socket: ``anode``/``cathode`` pin handles.

    Satisfied standalone by a ``Diode`` (the default) or packed into
    any unit of a ``Bat54adw``-class package — the instantiating
    parent's directed choice (DESIGN.md §7, T7bc).
    """

    pins: ClassVar[tuple[str, ...]] = ("anode", "cathode")
    default: ClassVar[type[TypedPart]] = Diode


class Bat54s(TypedPart):
    """BAT54S series Schottky pair (``Diode:BAT54S``, SOT-23).

    Pins are the pair's overall ``anode`` (pin 1) and ``cathode``
    (pin 2) plus the shared middle ``com`` (pin 3). Keyword-only:
    orientation is the whole point of a series pair.
    """

    symbol = "Diode:BAT54S"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "anode": "1",
        "cathode": "2",
        "com": "3",
    }
    default_value = "BAT54S"
    default_footprint = "Package_TO_SOT_SMD:SOT-23"

    def __init__(
        self,
        *,
        anode: Net | str,
        cathode: Net | str,
        com: Net | str,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(
            value,
            footprint,
            {"anode": anode, "cathode": cathode, "com": com},
        )


class Led(TypedPart):
    """An LED (``Device:LED``); pin 1 is the cathode, pin 2 the anode.

    Keyword-only: orientation is the whole point of a diode.
    """

    symbol = "Device:LED"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "cathode": "1",
        "anode": "2",
    }
    default_value = "LED"

    def __init__(
        self,
        *,
        cathode: Net | str,
        anode: Net | str,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"cathode": cathode, "anode": anode})


class TvsDiode(TypedPart):
    """A bidirectional TVS/ESD diode (``Device:D_TVS``); pins ``a``/``b``.

    Bidirectional parts are symmetric, so like ``Resistor`` the pins
    carry no orientation — the value picks the standoff voltage.
    """

    symbol = "Device:D_TVS"
    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {"a": "1", "b": "2"}

    def __init__(
        self,
        *,
        a: Net | str,
        b: Net | str,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(value, footprint, {"a": a, "b": b})


class BundleConnector(TypedPart):
    """A connector block: pins wired from a bundle, declared as data.

    Subclasses fix ``symbol`` and ``pin_map`` — bundle member name →
    pin number, or a tuple of numbers for a member owning several pins
    (the §3 segment connector's paired grounds) — plus optional
    ``default_value``/``default_footprint``. Construction takes the
    bundle: member names must match ``pin_map`` exactly, and drift
    reports through ``TypedPart``'s unknown/missing-pin errors.
    """

    def __init__(self, bundle: Bundle, *, footprint: str | None = None) -> None:
        if not isinstance(bundle, Bundle):
            msg = f"{type(self).__name__} wires a Bundle, got {bundle!r}"
            raise TypeError(msg)
        super().__init__(None, footprint, dict(bundle.items()))
