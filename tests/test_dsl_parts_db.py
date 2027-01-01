"""Parts-DB tests (DESIGN.md §6: part selection is inventory-driven)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from design import ci_instrumentation, parts_db, phy_frontend, watchdog_chargepump
from design.ch32v003 import Ch32v003f4p6
from design.ci_power import Ams1117v33
from design.x035_core import Ch32x035g8r6, X035Symbols
from oparroy.dsl import (
    RANGE_CONTAINMENT,
    Bat54s,
    Circuit,
    Interval,
    Limits,
    PartFilter,
    PartRecord,
    PartsDb,
    PartsDbError,
    PinLimits,
    Resistor,
    Stock,
    Tier,
    ValueBin,
    ValueSource,
    check,
)
from oparroy.dsl.parts_db import STOCK_MAX_AGE_DAYS
from oparroy.dsl.sexpr import parse

if TYPE_CHECKING:
    from conftest import StubSymbols
    from oparroy.dsl import KiCadLibraries

REPO_ROOT = Path(__file__).parent.parent
TODAY = date(2026, 9, 28)
FRESH = date(2026, 9, 26)
STALE = FRESH - timedelta(days=STOCK_MAX_AGE_DAYS + 1)
BASIC_STOCK = 10_000
TI_STOCK = 51_000

_GOLDEN_NETS = (
    REPO_ROOT / "tests" / "golden" / "oparroy-node.net",
    REPO_ROOT / "tests" / "golden" / "oparroy-ci.net",
)
_PASSIVE_FOOTPRINTS = {
    "Resistor_SMD:R_0603_1608Metric",
    "Oparroy:R_0603_1608Metric_Kelvin",
    "Capacitor_SMD:C_0603_1608Metric",
}


def _record(name: str, **overrides: object) -> PartRecord:
    fields: dict[str, object] = {
        "name": name,
        "kind": "resistor",
        "symbol": "Stub:R",
        "footprint": "StubFP:R_0603",
    }
    return PartRecord(**(fields | overrides))  # ty: ignore[invalid-argument-type]


def _names(records: list[PartRecord]) -> list[str]:
    return [record.name for record in records]


@pytest.fixture
def db() -> PartsDb:
    """Build a small table exercising every filter dimension."""
    return PartsDb(
        [
            _record(
                "r-basic",
                tier=Tier.BASIC,
                area_mm2=1.28,
                stock=Stock(BASIC_STOCK, FRESH, "test"),
            ),
            _record(
                "r-tht",
                tier=Tier.NONE,
                footprint="StubFP:R_THT",
                area_mm2=5.0,
            ),
            _record(
                "d-sot23",
                kind="diode",
                symbol="Stub:DSER",
                footprint="StubFP:SOT23",
                lcsc="C727126",
                tier=None,
                area_mm2=3.77,
                value="BAT54S",
            ),
            _record(
                "sw-ti",
                kind="analog-switch",
                lcsc="C10426",
                tier=Tier.EXTENDED,
                stock=Stock(TI_STOCK, FRESH, "test"),
                area_mm2=4.64,
            ),
            _record(
                "sw-umw",
                kind="analog-switch",
                lcsc="C3040658",
                tier=Tier.EXTENDED,
                stock=Stock(0, FRESH, "test"),
                area_mm2=4.64,
            ),
        ]
    )


def test_duplicate_names_raise() -> None:
    with pytest.raises(PartsDbError, match="duplicate part names"):
        PartsDb([_record("r"), _record("r")])


def test_duplicate_lcsc_raises() -> None:
    with pytest.raises(PartsDbError, match="duplicate LCSC"):
        PartsDb([_record("a", lcsc="C1"), _record("b", lcsc="C1")])


def test_duplicate_lcsc_across_value_source_raises() -> None:
    bin_record = _record(
        "r-bin",
        tier=Tier.BASIC,
        bin=ValueBin("resistor", 24, 0.01, 1.0, 1e6),
        value_sources=(ValueSource("10k", "C1", Tier.BASIC),),
    )
    with pytest.raises(PartsDbError, match="duplicate LCSC"):
        PartsDb([_record("a", lcsc="C1"), bin_record])


def test_value_source_needs_a_bin() -> None:
    with pytest.raises(PartsDbError, match="value bin"):
        _record(
            "r",
            value_sources=(ValueSource("10k", "C1", Tier.BASIC),),
        )


def test_duplicate_value_source_value_raises() -> None:
    with pytest.raises(PartsDbError, match="duplicate value source"):
        _record(
            "r",
            bin=ValueBin("resistor", 24, 0.01, 1.0, 1e6),
            value_sources=(
                ValueSource("10k", "C1", Tier.BASIC),
                ValueSource("10k", "C2", Tier.BASIC),
            ),
        )


def test_malformed_lcsc_raises() -> None:
    with pytest.raises(PartsDbError, match="malformed LCSC"):
        _record("r", lcsc="727126")


def test_negative_stock_count_raises() -> None:
    with pytest.raises(PartsDbError, match="negative"):
        Stock(-1, FRESH, "test")


def test_find_by_name_and_lcsc(db: PartsDb) -> None:
    assert db.find("sw-ti").lcsc == "C10426"
    assert db.find("C10426").name == "sw-ti"
    with pytest.raises(PartsDbError, match="no part"):
        db.find("nope")


def test_select_without_filter_returns_the_whole_table(db: PartsDb) -> None:
    assert _names(db.select()) == ["r-basic", "r-tht", "d-sot23", "sw-ti", "sw-umw"]


def test_select_by_kind(db: PartsDb) -> None:
    assert _names(db.select(PartFilter(kind="analog-switch"))) == ["sw-ti", "sw-umw"]


def test_select_by_tier_excludes_unverified(db: PartsDb) -> None:
    assert _names(db.select(PartFilter(tier=Tier.BASIC))) == ["r-basic"]
    assert _names(db.select(PartFilter(tier=Tier.EXTENDED))) == ["sw-ti", "sw-umw"]


def test_select_by_area_bounds(db: PartsDb) -> None:
    assert _names(db.select(PartFilter(min_area_mm2=4.0))) == [
        "r-tht",
        "sw-ti",
        "sw-umw",
    ]
    assert _names(db.select(PartFilter(max_area_mm2=4.0))) == ["r-basic", "d-sot23"]
    assert _names(db.select(PartFilter(min_area_mm2=3.0, max_area_mm2=4.0))) == [
        "d-sot23"
    ]


def test_select_by_required_footprints(db: PartsDb) -> None:
    wanted = frozenset({"StubFP:SOT23", "StubFP:R_THT"})
    assert _names(db.select(PartFilter(footprints=wanted))) == ["r-tht", "d-sot23"]


def test_select_excludes_by_name_or_lcsc(db: PartsDb) -> None:
    assert _names(db.select(PartFilter(exclude=frozenset({"sw-ti"})))) == [
        "r-basic",
        "r-tht",
        "d-sot23",
        "sw-umw",
    ]
    assert _names(db.select(PartFilter(exclude=frozenset({"C10426", "C3040658"})))) == [
        "r-basic",
        "r-tht",
        "d-sot23",
    ]


def test_select_require_pins_one_record(db: PartsDb) -> None:
    assert _names(db.select(PartFilter(require="sw-ti"))) == ["sw-ti"]
    assert _names(db.select(PartFilter(require="C10426"))) == ["sw-ti"]
    overconstrained = PartFilter(kind="diode", require="sw-ti")
    assert db.select(overconstrained) == []


def test_select_in_stock(db: PartsDb) -> None:
    # sw-umw is a stock-out; r-tht and d-sot23 were never queried.
    assert _names(db.select(PartFilter(in_stock=True))) == ["r-basic", "sw-ti"]


def test_knobs_compose_conjunctively(db: PartsDb) -> None:
    assert _names(db.select(PartFilter(kind="analog-switch", in_stock=True))) == [
        "sw-ti"
    ]


def test_resolve_unique(db: PartsDb) -> None:
    assert db.resolve(PartFilter(kind="analog-switch", in_stock=True)).name == "sw-ti"


def test_resolve_zero_matches_raises(db: PartsDb) -> None:
    with pytest.raises(PartsDbError, match="no part"):
        db.resolve(PartFilter(kind="mcu"))


def test_resolve_ambiguous_raises_and_names_matches(db: PartsDb) -> None:
    with pytest.raises(PartsDbError, match=r"sw-ti.*sw-umw|sw-umw.*sw-ti"):
        db.resolve(PartFilter(kind="analog-switch"))


def test_bind_carries_the_record_identity(db: PartsDb) -> None:
    bound = db.bind("d-sot23", Bat54s)
    assert bound.__name__ == "d-sot23"
    assert bound.symbol == "Stub:DSER"
    assert bound.default_value == "BAT54S"
    assert bound.default_footprint == "StubFP:SOT23"
    named = db.bind("d-sot23", Bat54s, class_name="DbDiode")
    assert named.__name__ == "DbDiode"


def test_bound_class_places_and_wires(db: PartsDb, symbols: StubSymbols) -> None:
    bound = db.bind("d-sot23", Bat54s, class_name="DbDiode")
    c = Circuit("t", symbols)
    for name in ("g", "s", "x"):
        c.net(name)
    d1 = c.part("D1", bound(anode="g", cathode="s", com="x"))
    assert d1.symbol.ref == "Stub:DSER"
    assert d1.value == "BAT54S"
    assert d1.footprint == "StubFP:SOT23"
    assert d1["1"].net is c.nets["g"]


def test_bind_over_resistor_keeps_positional_value(
    db: PartsDb, symbols: StubSymbols
) -> None:
    bound = db.bind("r-basic", Resistor, class_name="DbR")
    c = Circuit("t", symbols)
    c.net("a")
    c.net("b")
    r1 = c.part("R1", bound("1k", a="a", b="b"))
    assert r1.value == "1k"
    assert r1.footprint == "StubFP:R_0603"


def test_bind_unknown_part_raises(db: PartsDb) -> None:
    with pytest.raises(PartsDbError, match="no part"):
        db.bind("nope", Resistor)


def test_fresh_table_checks_clean() -> None:
    db = PartsDb(
        [_record("r", tier=Tier.BASIC, stock=Stock(BASIC_STOCK, FRESH, "test"))]
    )
    assert db.check_stock(today=TODAY) == []


def test_stale_stock_is_flagged() -> None:
    db = PartsDb(
        [_record("r", tier=Tier.BASIC, stock=Stock(BASIC_STOCK, STALE, "test"))]
    )
    (issue,) = db.check_stock(today=TODAY)
    assert "stale" in issue.message
    assert str(STOCK_MAX_AGE_DAYS) in issue.message


def test_never_queried_stock_is_flagged(db: PartsDb) -> None:
    messages = [issue.message for issue in db.check_stock(today=TODAY)]
    assert any("d-sot23" in m and "never queried" in m for m in messages)


def test_value_source_staleness_and_stock_out_are_flagged() -> None:
    bin_record = _record(
        "r-bin",
        tier=Tier.BASIC,
        bin=ValueBin("resistor", 24, 0.01, 1.0, 1e6),
        value_sources=(
            ValueSource("10k", "C1", Tier.BASIC, Stock(BASIC_STOCK, FRESH, "test")),
            ValueSource("470", "C2", Tier.BASIC, Stock(0, FRESH, "test")),
        ),
    )
    issues = PartsDb([bin_record]).check_stock(today=TODAY)
    assert [issue.message for issue in issues] == [
        f"r-bin[470]: out of stock (0 as of {FRESH})"
    ]
    stale_bin = _record(
        "r-bin",
        tier=Tier.BASIC,
        bin=ValueBin("resistor", 24, 0.01, 1.0, 1e6),
        value_sources=(
            ValueSource("10k", "C1", Tier.BASIC, Stock(BASIC_STOCK, STALE, "test")),
        ),
    )
    (issue,) = PartsDb([stale_bin]).check_stock(today=TODAY)
    assert "r-bin[10k]" in issue.message
    assert "stale" in issue.message


def test_stock_out_is_flagged(db: PartsDb) -> None:
    messages = [issue.message for issue in db.check_stock(today=TODAY)]
    assert any("sw-umw" in m and "out of stock" in m for m in messages)


def test_tier_none_is_not_assembler_placed_and_skips() -> None:
    db = PartsDb([_record("r-tht", tier=Tier.NONE)])
    assert db.check_stock(today=TODAY) == []


def test_unverified_tier_is_flagged(db: PartsDb) -> None:
    messages = [issue.message for issue in db.check_stock(today=TODAY)]
    assert any("d-sot23" in m and "tier unverified" in m for m in messages)


# --- the seeded project table (design/parts_db.py) ---


def test_seed_datasheet_and_spice_paths_exist() -> None:
    for record in parts_db.PARTS.records:
        if record.datasheet is not None:
            assert (REPO_ROOT / record.datasheet).is_dir(), record.name
        if record.spice is not None:
            assert (REPO_ROOT / record.spice.path).is_file(), record.name


def test_seed_assembler_placed_records_have_lcsc_or_a_bin_note() -> None:
    for record in parts_db.PARTS.records:
        if record.tier is Tier.EXTENDED:
            assert record.lcsc is not None, record.name
        if record.lcsc is None and record.tier is not Tier.NONE:
            assert record.note, record.name


def test_seed_freshness_checks_clean() -> None:
    assert parts_db.PARTS.check_stock(today=TODAY) == []


def test_watchdog_capture_binds_its_bins_from_the_db() -> None:
    db = parts_db.PARTS
    r = db.find("r-0603")
    bound_r = watchdog_chargepump.R0603
    assert (bound_r.symbol, bound_r.default_footprint) == (r.symbol, r.footprint)
    c = db.find("c-0603")
    bound_c = watchdog_chargepump.C0603
    assert (bound_c.symbol, bound_c.default_footprint) == (c.symbol, c.footprint)
    d = db.find("bat54s")
    bound_d = watchdog_chargepump.Bat54s
    assert (bound_d.symbol, bound_d.default_value, bound_d.default_footprint) == (
        d.symbol,
        d.value,
        d.footprint,
    )


def test_seed_records_resolve_against_kicad_libraries(
    kicad_libs: KiCadLibraries,
) -> None:
    for record in parts_db.PARTS.records:
        assert X035Symbols(kicad_libs).lookup(record.symbol).ref == record.symbol, (
            record.name
        )
        assert kicad_libs.exists(record.footprint), record.name


def test_3157_bindings_share_the_stocked_record() -> None:
    record = parts_db.PARTS.find("sn74lvc1g3157-umw")
    for bound in (phy_frontend.Sn74lvc1g3157, ci_instrumentation.FiSwitch):
        assert bound.symbol == record.symbol
        assert bound.default_value == record.value
        assert bound.default_footprint == record.footprint


def test_outlier_resistor_bindings_match_their_records() -> None:
    for key, bound in (
        ("r-0603-0r", parts_db.R0R),
        ("r-0603-27", parts_db.R27),
        ("r-0603-68", parts_db.R68),
        ("r-0603-r082", parts_db.R082),
    ):
        record = parts_db.PARTS.find(key)
        assert (bound.symbol, bound.default_value, bound.default_footprint) == (
            record.symbol,
            record.value,
            record.footprint,
        )


def test_seed_bin_value_lookup() -> None:
    assert parts_db.PARTS.value_source("r-0603", "10k").lcsc == "C25804"
    with pytest.raises(PartsDbError, match="no value source"):
        parts_db.PARTS.value_source("r-0603", "999")


def test_seed_value_sources_cover_board_passives() -> None:
    expected: set[str] = set()
    for net_path in _GOLDEN_NETS:
        components = next(
            node
            for node in parse(net_path.read_text(encoding="utf-8"))
            if isinstance(node, list) and node and node[0] == "components"
        )
        for comp in components[1:]:
            if not (isinstance(comp, list) and comp and comp[0] == "comp"):
                continue
            fields = {
                item[0]: item[1] for item in comp[1:] if isinstance(item, list) and item
            }
            value = fields["value"]
            footprint = fields["footprint"]
            assert isinstance(value, str)
            assert isinstance(footprint, str)
            if footprint not in _PASSIVE_FOOTPRINTS or value == "DNP":
                continue
            expected.add(value)
            matches = []
            for record in parts_db.PARTS.records:
                if record.footprint != footprint:
                    continue
                if record.value == value and record.lcsc is not None:
                    matches.append(
                        (record.name, record.lcsc, record.tier, record.stock)
                    )
                matches.extend(
                    (
                        f"{record.name}[{source.value}]",
                        source.lcsc,
                        source.tier,
                        source.stock,
                    )
                    for source in record.value_sources
                    if source.value == value
                )
            assert len(matches) == 1, (net_path.name, value, matches)
            name, lcsc, tier, stock = matches[0]
            assert lcsc
            assert tier is not None
            assert stock is not None, name
    assert expected == {
        "0R",
        "27",
        "47",
        "220",
        "470",
        "1k",
        "4k7",
        "5k1",
        "10k",
        "47k",
        "R082",
        "15p",
        "1n",
        "10n",
        "22n",
        "100n",
        "1u",
        "10u",
        "22u",
    }


def test_regulator_and_mcu_supply_limits(kicad_libs: KiCadLibraries) -> None:
    board = Circuit("supply", X035Symbols(kicad_libs))
    vin, gnd = board.port("vin"), board.port("gnd")
    rail = board.net("3V3")
    board.part("U1", Ams1117v33(vin=vin, gnd=gnd, vout=rail))
    board.part("U2", Ch32v003f4p6(vdd=rail, vss=gnd))
    # A hypothetical tighter load rejects the upper end of the AMS1117 range.
    tight = replace(
        parts_db.PARTS.find("ch32v003f4p6"),
        pin_limits=(PinLimits("9", sink=Limits(Interval(3.2, 3.35))),),
    )
    load = PartsDb([tight]).bind(tight.name, Ch32v003f4p6)
    board.part("U3", load(vdd=rail, vss=gnd))
    low = board.port("low", source=Limits(Interval(1.9, 2.1)))
    board.part("U4", Ch32x035g8r6(vdd=low, gnd=gnd, gpio={}))
    board.part("U5", Ch32v003f4p6(vdd=low, vss=gnd))
    errors = {i.path: i.message for i in check(board) if i.check == RANGE_CONTAINMENT}
    assert set(errors) == {"U3.9", "U4.6", "U5.9"}
    assert "pin 'U1.2' drives 3.201..3.399 V" in errors["U3.9"]
    assert "2.0..5.5 V" in errors["U4.6"]
    assert "2.7..5.5 V" in errors["U5.9"]
