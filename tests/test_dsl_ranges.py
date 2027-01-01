"""Port limit ranges, interval containment, and waivers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oparroy.dsl import (
    RANGE_CONTAINMENT,
    Circuit,
    DefinitionError,
    Interval,
    Issue,
    Limits,
    PartRecord,
    PartsDb,
    PinLimits,
    Resistor,
    Severity,
    check,
    raise_on_errors,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from conftest import StubFootprints, StubSymbols


def messages(issues: list[Issue], severity: Severity) -> list[str]:
    return [i.message for i in issues if i.severity is severity]


def sink_child(circuit: Circuit) -> None:
    """Capture a subcircuit whose ``vin`` port accepts 0..3.6 V, 0..20 mA."""
    vin = circuit.port(
        "vin", sink=Limits(voltage=Interval(0, 3.6), current=Interval(0, 0.02))
    )
    gnd = circuit.port("gnd")
    r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
    circuit.connect(vin, r1[1])
    circuit.connect(gnd, r1[2])


def board_driving(
    symbols: StubSymbols,
    source: Limits,
    child: Callable[[Circuit], None] = sink_child,
) -> Circuit:
    """Build a board whose ``VCC`` port drives ``source`` limits into the child."""
    board = Circuit("board", symbols)
    vcc = board.port("VCC", source=source)
    gnd = board.port("GND")
    board.instance("U1", child, vin=vcc, gnd=gnd)
    return board


def test_interval_rejects_inverted_range() -> None:
    with pytest.raises(DefinitionError):
        Interval(3.6, 0)


def test_port_carries_limit_ranges(symbols: StubSymbols) -> None:
    c = Circuit("c", symbols)
    vin = c.port(
        "vin", sink=Limits(voltage=Interval(0, 3.6), current=Interval(0, 0.02))
    )
    assert vin.sink == Limits(voltage=Interval(0, 3.6), current=Interval(0, 0.02))
    assert vin.source is None
    plain = c.net("n")
    assert plain.sink is None
    assert plain.source is None


def test_flatten_preserves_unbound_port_ranges(symbols: StubSymbols) -> None:
    board = board_driving(symbols, Limits(voltage=Interval(0, 3.3)))
    flat = board.flatten()
    assert flat.nets["VCC"].source == Limits(voltage=Interval(0, 3.3))
    assert flat.nets["VCC"].is_port


@pytest.mark.parametrize("bundle", [False, True])
def test_array_limits_follow_each_binding(
    symbols: StubSymbols, footprints: StubFootprints, *, bundle: bool
) -> None:
    def receiver(circuit: Circuit) -> None:
        inputs = circuit.port_array("rx", 2, sink=Limits(voltage=Interval(0, 3.6)))
        if bundle:
            circuit.bundle("pair", left=inputs[0], right=inputs[1])

    board = Circuit("board", symbols)
    safe = board.port_array("tx", 2, source=Limits(voltage=Interval(0, 3.3)))
    high = board.port_array("boost", 2, source=Limits(voltage=Interval(0, 5)))
    if bundle:
        board.instance("U1", receiver, pair={"right": high[0], "left": safe[1]})
    else:
        board.instance("U1", receiver, rx=[safe[1], high[0]])
    (issue,) = check(board, footprints=footprints)
    assert issue.check == RANGE_CONTAINMENT
    assert issue.path == "U1/rx[1]"
    assert "boost[0]" in issue.message


def test_dump_shows_port_ranges(symbols: StubSymbols) -> None:
    c = Circuit("dump", symbols)
    c.port("vin", sink=Limits(voltage=Interval(0, 3.6)))
    c.port("iout", source=Limits(voltage=Interval(0, 3.3), current=Interval(0, 0.1)))
    dump = c.dump()
    assert "vin [port, sink 0..3.6 V]:" in dump
    assert "iout [port, source 0..3.3 V, 0..0.1 A]:" in dump


def test_covering_ranges_check_clean(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # Source 0..3.3 V / 0..10 mA fits inside the sink's 0..3.6 V / 0..20 mA.
    board = board_driving(
        symbols, Limits(voltage=Interval(0, 3.3), current=Interval(0, 0.01))
    )
    assert check(board, footprints=footprints) == []


def test_sink_must_cover_source_voltage(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    board = board_driving(symbols, Limits(voltage=Interval(-0.5, 5)))
    issues = check(board, footprints=footprints)
    errors = [i for i in issues if i.severity is Severity.ERROR]
    (error,) = errors
    assert error.message == (
        "port 'U1/vin' accepts 0..3.6 V but net 'VCC' drives -0.5..5 V "
        "(sink range must cover source)"
    )
    assert error.check == RANGE_CONTAINMENT
    assert error.path == "U1/vin"


def test_sink_must_cover_source_current(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # Voltage fits; the source can push 500 mA into a 20 mA sink.
    board = board_driving(
        symbols, Limits(voltage=Interval(0, 3.3), current=Interval(0, 0.5))
    )
    errors = messages(check(board, footprints=footprints), Severity.ERROR)
    assert errors == [
        (
            "port 'U1/vin' accepts 0..0.02 A but net 'VCC' drives 0..0.5 A "
            "(sink range must cover source)"
        )
    ]


def test_current_unchecked_when_one_side_omits_it(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # Only the source declares a current range — no data, no finding.
    def voltage_only_sink(circuit: Circuit) -> None:
        vin = circuit.port("vin", sink=Limits(voltage=Interval(0, 3.6)))
        gnd = circuit.port("gnd")
        r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        circuit.connect(vin, r1[1])
        circuit.connect(gnd, r1[2])

    board = board_driving(
        symbols,
        Limits(voltage=Interval(0, 3.3), current=Interval(0, 99)),
        child=voltage_only_sink,
    )
    assert check(board, footprints=footprints) == []


def test_port_source_into_parent_sink(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # The reverse direction: the child drives, the parent accepts.
    def source_child(circuit: Circuit) -> None:
        vout = circuit.port("vout", source=Limits(voltage=Interval(0, 3.3)))
        gnd = circuit.port("gnd")
        r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        circuit.connect(vout, r1[1])
        circuit.connect(gnd, r1[2])

    board = Circuit("board", symbols)
    out = board.port("OUT", sink=Limits(voltage=Interval(0, 3.6)))
    gnd = board.port("GND")
    board.instance("U1", source_child, vout=out, gnd=gnd)
    assert check(board, footprints=footprints) == []

    tight = Circuit("tight", symbols)
    out = tight.port("OUT", sink=Limits(voltage=Interval(0, 3)))
    gnd = tight.port("GND")
    tight.instance("U1", source_child, vout=out, gnd=gnd)
    errors = messages(check(tight, footprints=footprints), Severity.ERROR)
    assert errors == [
        (
            "net 'OUT' accepts 0..3 V but port 'U1/vout' drives 0..3.3 V "
            "(sink range must cover source)"
        )
    ]


def board_wiring_siblings(
    symbols: StubSymbols,
    source_limits: Limits,
    sink_voltage: Interval,
) -> Circuit:
    """Wire a source instance straight into a sink instance over a plain net."""

    def sink(circuit: Circuit) -> None:
        vin = circuit.port("vin", sink=Limits(voltage=sink_voltage))
        gnd = circuit.port("gnd")
        r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        circuit.connect(vin, r1[1])
        circuit.connect(gnd, r1[2])

    def source(circuit: Circuit) -> None:
        vout = circuit.port("vout", source=source_limits)
        gnd = circuit.port("gnd")
        r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        circuit.connect(vout, r1[1])
        circuit.connect(gnd, r1[2])

    board = Circuit("board", symbols)
    sig = board.net("SIG")
    gnd = board.port("GND")
    board.instance("A", source, vout=sig, gnd=gnd)
    board.instance("B", sink, vin=sig, gnd=gnd)
    return board


def test_sibling_ports_check_through_undeclared_net(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # The board-level case: one instance's output feeds another's input
    # over a plain net — no parent-side ranges involved.
    board = board_wiring_siblings(
        symbols, Limits(voltage=Interval(0, 5)), Interval(0, 3.6)
    )
    issues = check(board, footprints=footprints)
    errors = [i for i in issues if i.severity is Severity.ERROR]
    (error,) = errors
    assert error.path == "B/vin"
    assert error.message == (
        "port 'B/vin' accepts 0..3.6 V but port 'A/vout' drives 0..5 V "
        "(sink range must cover source)"
    )


def test_sibling_ports_covering_ranges_check_clean(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    board = board_wiring_siblings(
        symbols, Limits(voltage=Interval(0, 3.3)), Interval(0, 3.6)
    )
    assert check(board, footprints=footprints) == []


def test_sibling_port_ranges_waivable(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    board = board_wiring_siblings(
        symbols, Limits(voltage=Interval(0, 5)), Interval(0, 3.6)
    )
    board.waive(RANGE_CONTAINMENT, "B/vin", reason="series resistor drops the excess")
    issues = check(board, footprints=footprints)
    assert messages(issues, Severity.ERROR) == []
    (waived,) = [i for i in issues if i.severity is Severity.WAIVED]
    assert waived.path == "B/vin"


def test_undeclared_side_skips_the_check(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # A plain parent port carries no ranges — nothing to check against.
    board = Circuit("board", symbols)
    vcc = board.port("VCC")
    gnd = board.port("GND")
    board.instance("U1", sink_child, vin=vcc, gnd=gnd)
    assert check(board, footprints=footprints) == []


def test_nested_instances_report_full_paths(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # A pass-through port declares both faces: what it accepts from its
    # parent and what it passes on to its children.
    def tight_sink(circuit: Circuit) -> None:
        vin = circuit.port("vin", sink=Limits(voltage=Interval(0, 3)))
        gnd = circuit.port("gnd")
        r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        circuit.connect(vin, r1[1])
        circuit.connect(gnd, r1[2])

    def mid(circuit: Circuit) -> None:
        vin = circuit.port(
            "vin",
            sink=Limits(voltage=Interval(0, 3.6)),
            source=Limits(voltage=Interval(0, 3.3)),
        )
        gnd = circuit.port("gnd")
        circuit.instance("IN1", tight_sink, vin=vin, gnd=gnd)

    board = Circuit("board", symbols)
    vcc = board.port("VCC", source=Limits(voltage=Interval(0, 3.3)))
    gnd = board.port("GND")
    board.instance("MID1", mid, vin=vcc, gnd=gnd)
    issues = check(board, footprints=footprints)
    errors = [i for i in issues if i.severity is Severity.ERROR]
    (error,) = errors
    assert error.path == "MID1/IN1/vin"
    assert "accepts 0..3 V" in error.message


def test_waiver_turns_error_into_waived_finding(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    board = board_driving(symbols, Limits(voltage=Interval(-0.5, 5)))
    board.waive(RANGE_CONTAINMENT, "U1/vin", reason="bench harness clamps to the rails")
    issues = check(board, footprints=footprints)
    (waived,) = [i for i in issues if i.severity is Severity.WAIVED]
    assert "waived: bench harness clamps to the rails" in waived.message
    assert waived.check == RANGE_CONTAINMENT
    assert waived.path == "U1/vin"
    assert messages(issues, Severity.ERROR) == []
    assert messages(issues, Severity.WARNING) == []
    raise_on_errors(issues)


def test_stale_waiver_warns_and_leaves_errors(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    board = board_driving(symbols, Limits(voltage=Interval(-0.5, 5)))
    board.waive(RANGE_CONTAINMENT, "U1/nope", reason="typo'd path")
    issues = check(board, footprints=footprints)
    assert len(messages(issues, Severity.ERROR)) == 1
    assert messages(issues, Severity.WARNING) == [
        "waiver 'range-containment' at 'U1/nope' matched no issue"
    ]


def test_waiver_matching_warning_does_not_go_stale(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # A waiver may address a warning; it is used, the warning stands.
    board = board_driving(symbols, Limits(voltage=Interval(-0.5, 5)))
    board.waive(RANGE_CONTAINMENT, "U1/vin", reason="noted")
    issues = check(board, footprints=footprints)
    assert messages(issues, Severity.WARNING) == []


def test_waiver_declared_in_subcircuit_applies_with_instance_prefix(
    symbols: StubSymbols, footprints: StubFootprints
) -> None:
    # Waivers live next to the wiring they excuse — inside the
    # subcircuit — and the instance path prefixes them at check time.
    def wide_sink(circuit: Circuit) -> None:
        vin = circuit.port("vin", sink=Limits(voltage=Interval(0, 3)))
        gnd = circuit.port("gnd")
        r1 = circuit.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        circuit.connect(vin, r1[1])
        circuit.connect(gnd, r1[2])

    def driver(circuit: Circuit) -> None:
        circuit.waive(RANGE_CONTAINMENT, "IN1/vin", reason="clamped by the input diode")
        vout = circuit.port("vout", source=Limits(voltage=Interval(0, 5)))
        gnd = circuit.port("gnd")
        circuit.instance("IN1", wide_sink, vin=vout, gnd=gnd)

    board = Circuit("board", symbols)
    sig = board.net("SIG")
    gnd = board.port("GND")
    board.instance("U1", driver, vout=sig, gnd=gnd)
    load = board.part("L1", symbol="Stub:R", value="10k", footprint="StubFP:R_0603")
    board.connect(sig, load[1])
    board.connect(gnd, load[2])
    issues = check(board, footprints=footprints)
    assert messages(issues, Severity.ERROR) == []
    assert messages(issues, Severity.WARNING) == []
    (waived,) = [i for i in issues if i.severity is Severity.WAIVED]
    assert waived.path == "U1/IN1/vin"
    assert "clamped by the input diode" in waived.message


def test_waive_requires_a_reason(symbols: StubSymbols) -> None:
    board = Circuit("board", symbols)
    with pytest.raises(DefinitionError):
        board.waive(RANGE_CONTAINMENT, "U1/vin", reason="")


def test_waive_rejects_duplicates(symbols: StubSymbols) -> None:
    board = Circuit("board", symbols)
    board.waive(RANGE_CONTAINMENT, "U1/vin", reason="one")
    with pytest.raises(DefinitionError):
        board.waive(RANGE_CONTAINMENT, "U1/vin", reason="two")


@pytest.mark.parametrize(("high", "expected"), [(3.3, []), (5, [RANGE_CONTAINMENT])])
def test_renamed_preserves_port_checks(
    symbols: StubSymbols, footprints: StubFootprints, high: float, expected: list[str]
) -> None:
    supply = Circuit("supply", symbols)
    source = Limits(voltage=Interval(0, high))
    sink = Limits(voltage=Interval(0, 3.6))
    supply.port("VCC", source=source)
    supply.port("GND")
    supply.port("vin", sink=sink)

    # Bind after copying so both circuits see the same load at their boundary.
    for board in (supply, supply.renamed({})):
        board.instance("U1", sink_child, vin=board.nets["VCC"], gnd=board.nets["GND"])
        assert [
            issue.check for issue in check(board, footprints=footprints)
        ] == expected
        assert board.nets["vin"].sink == sink


def _two_pin_part(limits: PinLimits) -> type[Resistor]:
    """Use a two-lead stub package for a supply or a load."""
    record = PartRecord(
        name="stub",
        kind="stub",
        symbol="Stub:R",
        footprint="StubFP:R_0603",
        pin_limits=(limits,),
    )
    return PartsDb([record]).bind(record.name, Resistor)


@pytest.mark.parametrize(("high", "compatible"), [(3.4, True), (3.41, False)])
def test_pin_ranges_across_siblings(
    symbols: StubSymbols, high: float, *, compatible: bool
) -> None:
    supply = _two_pin_part(PinLimits("2", source=Limits(Interval(3.2, high))))
    load = _two_pin_part(PinLimits("1", sink=Limits(Interval(3.2, 3.4))))

    def driver(circuit: Circuit) -> None:
        circuit.part("U1", supply("3V3", a=circuit.port("gnd"), b=circuit.port("out")))

    def receiver(circuit: Circuit) -> None:
        circuit.part("U2", load("MCU", a=circuit.port("vin"), b=circuit.port("gnd")))

    board = Circuit("board", symbols)
    rail = board.net("rail")
    gnd = board.port("gnd")
    board.instance("A", driver, gnd=gnd, out=rail)
    board.instance("B", receiver, gnd=gnd, vin=rail)
    errors = [i for i in check(board) if i.severity is Severity.ERROR]
    if compatible:
        assert errors == []
    else:
        (error,) = errors
        assert error.check == RANGE_CONTAINMENT
        assert error.path == "B/U2.1"
        assert "A/U1.2" in error.message
        board.waive(RANGE_CONTAINMENT, "B/U2.1", reason="test waiver")
        assert any(i.severity is Severity.WAIVED for i in check(board))


def test_pin_drives_child_port(symbols: StubSymbols) -> None:
    supply = _two_pin_part(PinLimits("2", source=Limits(Interval(4.9, 5.1))))
    board = Circuit("board", symbols)
    rail = board.net("rail")
    gnd = board.port("gnd")
    board.part("U1", supply("5V", a=gnd, b=rail))
    board.instance("B", sink_child, vin=rail, gnd=gnd)
    flat = board.flatten().renamed({"U1": "U9"})
    (error,) = [i for i in check(flat) if i.check == RANGE_CONTAINMENT]
    assert error.path == "B/vin"
    assert "U9.2" in error.message
    flat.parts["U9"].dnp = True
    assert not any(i.check == RANGE_CONTAINMENT for i in check(flat))


def test_missing_limit_pin_is_an_error(symbols: StubSymbols) -> None:
    load = _two_pin_part(PinLimits("3", sink=Limits(Interval(2, 5))))
    board = Circuit("board", symbols)
    board.part("U1", load("MCU", a=board.port("vdd"), b=board.port("gnd")))
    assert "limits refer to missing pin U1.3" in messages(check(board), Severity.ERROR)
