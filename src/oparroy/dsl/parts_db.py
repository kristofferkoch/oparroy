"""The DSL parts DB: the assembler-inventory view over the parts in play.

DESIGN.md §6 settles part selection as **inventory-driven**: prefer
what the prototype assembler (JLCPCB) stocks, because every unique
Extended BOM line costs a setup fee. One :class:`PartRecord` per part
carries the sourcing columns — LCSC number, Basic/Extended tier, a
stock snapshot with its as-of date and source — plus the capture
bindings: the KiCad symbol/footprint pair, the ngspice model, and the
datasheet pointer into ``datasheets/``.

Selection is **constraint filtering over the table**, not lookup: a
:class:`PartFilter` is refinement data (kind, tier, area bounds,
allowed footprints, exclusions, a required part, an in-stock
constraint) and :meth:`PartsDb.select` returns every record the
filter admits. :meth:`PartsDb.bind` turns one record into a typed
part class, so captures draw their part bins from the table instead
of re-declaring symbol/footprint pairs per capture.

:meth:`PartsDb.check_stock` is the freshness audit: a snapshot older
than the budget is stale (re-query the assembler), a never-queried
part and an unverified tier are flagged, and a stock-out surfaces for
the checker's unsourcable-part check. Stock numbers are snapshots with
provenance, never live data. Given a :class:`FeedCache` — the local
overlay mirror of the kicad-jlcpcb-tools parts feed that
``oparroy.stock`` maintains (docs/konnect-lessons.md §4) — staleness
becomes machine-sourced: a committed snapshot older than the feed
snapshot is stale, a tier disagreement is drift, and an LCSC number
absent from the feed is flagged outright.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, TypeVar, cast

from oparroy.dsl.check import Issue, Severity
from oparroy.dsl.ir import Residuals

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oparroy.dsl.ir import PinLimits
    from oparroy.dsl.parts import TypedPart
    from oparroy.dsl.values import ValueBin

#: How old a stock snapshot may get before the freshness check flags it.
STOCK_MAX_AGE_DAYS = 90

_LCSC_RE = re.compile(r"C[1-9][0-9]*")

_TypedPartT = TypeVar("_TypedPartT", bound="TypedPart")


class PartsDbError(Exception):
    """A parts-table violation: bad table data or a failed resolution."""


class Tier(StrEnum):
    """The JLCPCB assembly tier — the §6 per-unique-BOM-line cost driver."""

    BASIC = "basic"
    EXTENDED = "extended"
    NONE = "none"  # not assembler-placed (through-hole, hand-soldered)


@dataclass(frozen=True)
class Stock:
    """One assembler stock snapshot: a count, good as of one date.

    >>> stock = Stock(count=51_000, as_of=date(2026, 9, 26), source="jlcsearch")
    >>> stock.age_days(date(2026, 10, 1))
    5
    """

    count: int
    as_of: date
    source: str

    def __post_init__(self) -> None:
        if self.count < 0:
            msg = f"stock count must not be negative, got {self.count}"
            raise PartsDbError(msg)

    def age_days(self, today: date) -> int:
        """Days from the snapshot to ``today`` (negative if ``today`` precedes it)."""
        return (today - self.as_of).days


#: The feed's verbatim Library Type strings onto the assembly tier.
#: ``Preferred`` maps to Extended: it is an Extended-class listing, so
#: the §6 per-line fee budget treats it as one — a DB/feed disagreement
#: surfaces as drift in :meth:`PartsDb.check_stock`.
_LIBRARY_TYPE_TIERS = {
    "Basic": Tier.BASIC,
    "Extended": Tier.EXTENDED,
    "Preferred": Tier.EXTENDED,
}


def tier_from_library_type(library_type: str) -> Tier | None:
    """Map a feed Library Type string onto the assembly tier; None if unknown.

    >>> tier_from_library_type("Preferred") is Tier.EXTENDED
    True
    >>> tier_from_library_type("") is None
    True
    """
    return _LIBRARY_TYPE_TIERS.get(library_type)


@dataclass(frozen=True)
class FeedRow:
    """One LCSC row of the feed overlay cache.

    ``library_type`` is the feed's verbatim Library Type string;
    ``stock=None`` means the feed carries no figure — unknown, never
    zero (docs/konnect-lessons.md §4).
    """

    library_type: str
    stock: int | None


class FeedCache(Protocol):
    """Read view over the local feed overlay cache (``oparroy.stock``).

    ``snapshot_date`` is the feed snapshot's own date (the archive's
    HTTP Last-Modified, or the fetch date when the server omits it) —
    the staleness yardstick for committed :class:`Stock` snapshots.
    """

    @property
    def snapshot_date(self) -> date:
        """The feed snapshot's own date — the staleness yardstick."""
        ...

    def row(self, lcsc: str) -> FeedRow | None:
        """Return the cache row for an LCSC number; None when the feed lacks it."""
        ...


@dataclass(frozen=True)
class SpiceModel:
    """An ngspice binding: the repo-relative model file, an optional subckt."""

    path: str
    subckt: str | None = None


@dataclass(frozen=True)
class ValueSource:
    """One orderable part for a literal value of a generic value bin.

    ``value`` is the house-style literal (``"10k"``, ``"100n"``);
    ``lcsc``, ``tier`` and ``stock`` are the concrete sourcing columns
    the BOM stage needs. This is how a solver ``ValueBin`` record
    (``r-0603``/``c-0603``) carries per-value orderability without
    pretending the bin itself is a purchasable part. ``note`` carries
    manufacturer/part-number provenance and rating constraints (for
    example a capacitor's voltage).
    """

    value: str
    lcsc: str
    tier: Tier
    stock: Stock | None = None
    note: str = ""

    def __post_init__(self) -> None:
        if not self.value:
            msg = "value source needs a value literal"
            raise PartsDbError(msg)
        if not _LCSC_RE.fullmatch(self.lcsc):
            msg = f"{self.value}: malformed LCSC number {self.lcsc!r}"
            raise PartsDbError(msg)

    @property
    def in_stock(self) -> bool:
        """True when a snapshot shows positive stock."""
        return self.stock is not None and self.stock.count > 0


@dataclass(frozen=True)
class PartRecord:
    """One part: the sourcing columns plus the capture bindings.

    ``kind`` is the part class a filter draws from (``"resistor"``,
    ``"diode"``, ``"analog-switch"``, …). ``tier=None`` means the
    assembly tier is unverified — a conservative filter never admits
    it. ``stock=None`` means the assembler was never queried for this
    part. ``area_mm2`` is the nominal body rectangle, the currency of
    the area-bound filter knobs. ``residuals`` carries the electrical
    residual magnitudes the reset-state equivalence proof enumerates
    (``docs/instrumentation-equivalence.md`` §4 Q3) — the
    parts DB is the single home for part facts.
    Pin limits declare operating ranges by physical pin number.
    ``partial_power_down`` records the datasheet's partial-power-down
    (Ioff) support: None is no data — never a finding — and False is
    a cited absence, consumed by the power-domain crossing check's
    ``AlwaysPowered`` rule. ``bin`` declares the stocked value grid
    (``oparroy.dsl.values.ValueBin``) the solve pass resolves
    ``ValueRange`` specs against; None means the part carries literal
    values only. ``value_sources`` is the per-literal sourcing table
    for a bin record — one concrete LCSC/tier/stock row per board-used
    value (a lone ``lcsc``/``stock`` pair stays for fixed-value parts).
    """

    name: str
    kind: str
    symbol: str
    footprint: str
    lcsc: str | None = None
    tier: Tier | None = None
    stock: Stock | None = None
    value: str | None = None
    area_mm2: float | None = None
    spice: SpiceModel | None = None
    datasheet: str | None = None
    residuals: Residuals | None = None
    partial_power_down: bool | None = None
    bin: ValueBin | None = None
    value_sources: tuple[ValueSource, ...] = ()
    note: str = ""
    pin_limits: tuple[PinLimits, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            msg = "part record name must not be empty"
            raise PartsDbError(msg)
        if self.lcsc is not None and not _LCSC_RE.fullmatch(self.lcsc):
            msg = f"{self.name}: malformed LCSC number {self.lcsc!r}"
            raise PartsDbError(msg)
        if self.value_sources and self.bin is None:
            msg = f"{self.name}: value_sources need a value bin"
            raise PartsDbError(msg)
        seen: set[str] = set()
        for source in self.value_sources:
            if source.value in seen:
                msg = f"{self.name}: duplicate value source {source.value!r}"
                raise PartsDbError(msg)
            seen.add(source.value)

    @property
    def in_stock(self) -> bool:
        """True when every sourced value (or the fixed part) is in stock."""
        if self.value_sources:
            return all(source.in_stock for source in self.value_sources)
        return self.stock is not None and self.stock.count > 0


@dataclass(frozen=True)
class PartFilter:
    """Refinement data narrowing the table; every knob composes conjunctively.

    All knobs are optional; an empty filter admits the whole table.
    ``exclude`` and ``require`` take record names or LCSC numbers —
    exclusions are how a later pass rules a stock-out out, ``require``
    pins the selection to exactly one record. ``footprints`` is the
    allowed-footprint set. ``in_stock`` turns assembler-stock status
    from a column into a checked constraint.
    """

    kind: str | None = None
    tier: Tier | None = None
    min_area_mm2: float | None = None
    max_area_mm2: float | None = None
    footprints: frozenset[str] = frozenset()
    exclude: frozenset[str] = frozenset()
    require: str | None = None
    in_stock: bool = False

    def matches(self, record: PartRecord) -> bool:
        """Return True when ``record`` passes every knob of this filter.

        >>> r = PartRecord(
        ...     name="r", kind="resistor", symbol="S:R",
        ...     footprint="F:R", tier=Tier.BASIC,
        ... )
        >>> PartFilter(kind="resistor", tier=Tier.BASIC).matches(r)
        True
        >>> PartFilter(tier=Tier.EXTENDED).matches(r)
        False
        """
        return all(
            (
                self.kind is None or record.kind == self.kind,
                self.tier is None or record.tier is self.tier,
                self.min_area_mm2 is None
                or (
                    record.area_mm2 is not None and record.area_mm2 >= self.min_area_mm2
                ),
                self.max_area_mm2 is None
                or (
                    record.area_mm2 is not None and record.area_mm2 <= self.max_area_mm2
                ),
                not self.footprints or record.footprint in self.footprints,
                record.name not in self.exclude
                and (record.lcsc is None or record.lcsc not in self.exclude),
                self.require is None or self.require in (record.name, record.lcsc),
                not self.in_stock or record.in_stock,
            )
        )


class PartsDb:
    """The parts table: records plus constraint-filtered selection over them."""

    def __init__(self, records: Iterable[PartRecord]) -> None:
        self._records = tuple(records)
        names = Counter(record.name for record in self._records)
        if dupes := sorted(name for name, n in names.items() if n > 1):
            msg = f"duplicate part names in the DB: {dupes}"
            raise PartsDbError(msg)
        lcscs = Counter(
            record.lcsc for record in self._records if record.lcsc is not None
        )
        for record in self._records:
            lcscs.update(source.lcsc for source in record.value_sources)
        if dupes := sorted(lcsc for lcsc, n in lcscs.items() if n > 1):
            msg = f"duplicate LCSC numbers in the DB: {dupes}"
            raise PartsDbError(msg)

    @property
    def records(self) -> tuple[PartRecord, ...]:
        """All records, in table order."""
        return self._records

    def find(self, key: str) -> PartRecord:
        """Look up one record by name or LCSC number; unknown keys raise."""
        for record in self._records:
            if record.name == key:
                return record
        for record in self._records:
            if record.lcsc == key:
                return record
        msg = f"no part named or numbered {key!r} in the DB"
        raise PartsDbError(msg)

    def select(self, part_filter: PartFilter | None = None) -> list[PartRecord]:
        """Every record the filter admits, in table order (None = the table)."""
        pf = part_filter if part_filter is not None else PartFilter()
        return [record for record in self._records if pf.matches(record)]

    def resolve(self, part_filter: PartFilter | None = None) -> PartRecord:
        """Resolve a filter to exactly one record; zero or several matches raise."""
        matches = self.select(part_filter)
        if not matches:
            msg = f"no part in the DB matches {part_filter!r}"
            raise PartsDbError(msg)
        if len(matches) > 1:
            names = ", ".join(record.name for record in matches)
            msg = f"filter admits {len(matches)} parts ({names}) — tighten it"
            raise PartsDbError(msg)
        return matches[0]

    def value_source(self, key: str, literal: str) -> ValueSource:
        """Return the per-value source for bin record ``key``'s ``literal``.

        >>> from oparroy.dsl.values import ValueBin
        >>> record = PartRecord(
        ...     name="r",
        ...     kind="resistor",
        ...     symbol="S:R",
        ...     footprint="F:R",
        ...     bin=ValueBin("resistor", 24, 0.01, 1.0, 1e6),
        ...     value_sources=(ValueSource("10k", "C1", Tier.BASIC),),
        ... )
        >>> PartsDb([record]).value_source("r", "10k").lcsc
        'C1'
        """
        record = self.find(key)
        for source in record.value_sources:
            if source.value == literal:
                return source
        msg = f"{record.name}: no value source for {literal!r}"
        raise PartsDbError(msg)

    def bind(
        self,
        key: str,
        base: type[_TypedPartT],
        *,
        class_name: str | None = None,
    ) -> type[_TypedPartT]:
        """Build a typed part class whose symbol/value/footprint come from the DB.

        The record is authoritative: the returned subclass of ``base``
        carries its symbol, default value, and default footprint —
        including Nones, which clear a base-class default — plus the
        electrical residual magnitudes (``residuals``), the equivalence
        proof's per-part data, and the stocked value grid
        (``value_bin``), the solve pass's per-part data. Binding is
        unconditional: stock status constrains *selection*, and stale
        or missing stock is the freshness audit's job, so a moving
        stock number never breaks a capture at import.
        """
        record = self.find(key)
        namespace = {
            "__doc__": (
                f"{record.name} from the parts DB "
                f"({record.lcsc or 'no LCSC number'}); bound via PartsDb.bind."
            ),
            "symbol": record.symbol,
            "default_value": record.value,
            "default_footprint": record.footprint,
            "residuals": record.residuals,
            "partial_power_down": record.partial_power_down,
            "pin_limits": record.pin_limits,
            "value_bin": record.bin,
        }
        return cast(
            "type[_TypedPartT]",
            type(class_name or record.name, (base,), namespace),
        )

    def check_stock(
        self,
        *,
        today: date | None = None,
        max_age_days: int = STOCK_MAX_AGE_DAYS,
        cache: FeedCache | None = None,
    ) -> list[Issue]:
        """Audit the freshness of the table's stock snapshots (§6).

        Flags, per assembler-placed record: an unverified tier, a
        never-queried stock, a stale snapshot (older than
        ``max_age_days`` — re-query the assembler), and a stock-out
        (feeds the checker's unsourcable-part check). Tier-NONE parts are not
        assembler-placed and are skipped. All findings are warnings;
        the per-capture gate is the check pass's.

        With a ``cache`` (the local feed overlay mirror), LCSC-carrying
        records are audited against it instead of the age budget: a
        committed snapshot older than the cache's feed snapshot is
        stale (refresh via ``python -m oparroy.stock diff``), a mapped
        feed Library Type disagreeing with the record's tier is drift,
        and an LCSC number the feed does not list is flagged. Records
        without an LCSC number keep the age-based audit.
        """
        if today is None:
            today = date.today()  # noqa: DTZ011 — stock snapshots are calendar dates
        issues: list[Issue] = []
        for record in self._records:
            if record.tier is Tier.NONE:
                continue
            issues.extend(
                _record_stock_issues(
                    record, today=today, max_age_days=max_age_days, cache=cache
                )
            )
        return issues


def _record_stock_issues(
    record: PartRecord,
    *,
    today: date,
    max_age_days: int,
    cache: FeedCache | None,
) -> list[Issue]:
    """All freshness findings for one record, cache-aware when given."""
    if record.value_sources:
        issues: list[Issue] = []
        if record.tier is None:
            issues.append(
                Issue(Severity.WARNING, f"{record.name}: assembly tier unverified")
            )
        for source in record.value_sources:
            issues.extend(
                _sourcing_issues(
                    f"{record.name}[{source.value}]",
                    source.lcsc,
                    source.tier,
                    source.stock,
                    today=today,
                    max_age_days=max_age_days,
                    cache=cache,
                )
            )
        return issues
    return _sourcing_issues(
        record.name,
        record.lcsc,
        record.tier,
        record.stock,
        today=today,
        max_age_days=max_age_days,
        cache=cache,
    )


def _sourcing_issues(  # noqa: PLR0913 — one sourcing row plus audit context
    label: str,
    lcsc: str | None,
    tier: Tier | None,
    stock: Stock | None,
    *,
    today: date,
    max_age_days: int,
    cache: FeedCache | None,
) -> list[Issue]:
    """Audit one fixed part or one per-value source row."""
    issues: list[Issue] = []
    if tier is None:
        issues.append(Issue(Severity.WARNING, f"{label}: assembly tier unverified"))
    row: FeedRow | None = None
    snapshot: date | None = None
    if cache is not None and lcsc is not None:
        row = cache.row(lcsc)
        snapshot = cache.snapshot_date
        if row is None:
            issues.append(
                Issue(
                    Severity.WARNING,
                    f"{label}: {lcsc} absent from the feed cache "
                    f"(snapshot {snapshot}) — not listed at the assembler",
                )
            )
    if stock is None:
        issues.append(Issue(Severity.WARNING, f"{label}: stock never queried"))
        return issues
    if freshness := _freshness_issue(
        label, stock, today=today, max_age_days=max_age_days, snapshot=snapshot
    ):
        issues.append(freshness)
    if drift := _tier_drift_issue(label, tier, row, snapshot):
        issues.append(drift)
    return issues


def _freshness_issue(
    label: str,
    stock: Stock,
    *,
    today: date,
    max_age_days: int,
    snapshot: date | None,
) -> Issue | None:
    """Return the freshness finding for one committed stock snapshot.

    A feed ``snapshot`` newer than the committed one makes it stale
    regardless of the age budget; the feed never condemns a newer
    hand-verified snapshot.
    """
    if snapshot is not None and snapshot > stock.as_of:
        return Issue(
            Severity.WARNING,
            f"{label}: stock snapshot predates the feed cache — "
            f"as of {stock.as_of}, cache snapshot {snapshot}; run the stock "
            "refresh (python -m oparroy.stock diff)",
        )
    if stock.count == 0:
        return Issue(
            Severity.WARNING,
            f"{label}: out of stock (0 as of {stock.as_of})",
        )
    if (age := stock.age_days(today)) > max_age_days:
        return Issue(
            Severity.WARNING,
            f"{label}: stock snapshot stale — {age} days old "
            f"(as of {stock.as_of}, budget {max_age_days} days); "
            "re-query the assembler",
        )
    return None


def _tier_drift_issue(
    label: str, tier: Tier | None, row: FeedRow | None, snapshot: date | None
) -> Issue | None:
    """Return the tier-drift finding when the feed's Library Type is comparable."""
    if row is None or tier is None:
        return None
    feed_tier = tier_from_library_type(row.library_type)
    if feed_tier is None:
        return Issue(
            Severity.WARNING,
            f"{label}: feed Library Type {row.library_type!r} not "
            "understood — tier not checked",
        )
    if feed_tier is not tier:
        return Issue(
            Severity.WARNING,
            f"{label}: tier drift — the DB records {tier}, the "
            f"feed lists {row.library_type!r} (cache snapshot {snapshot})",
        )
    return None
