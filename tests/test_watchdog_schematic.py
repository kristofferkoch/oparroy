"""Review the captured watchdog and reject drawings that hide circuit changes."""

from dataclasses import replace
from pathlib import Path

import pytest

from design.watchdog_chargepump import (
    _LAYOUT,
    Bat54s,
    WatchdogChargePump,
    capture,
    schematic,
)
from oparroy.dsl import Capacitor, Circuit, DefinitionError, SymbolTable, to_block_html
from oparroy.dsl.schematic import CLAMP, Contact

_GOLDEN = Path(__file__).parent / "golden" / "watchdog-chargepump.svg"


def _without(symbols: SymbolTable, ref: str) -> Circuit:
    """Copy the capture except for a single branch to remove or rewire."""
    source = capture(symbols)
    result = Circuit(source.name, symbols)
    for name in source.ports:
        result.port(name)
    for part in source.parts.values():
        if part.ref != ref:
            result.layout_part(
                part, {p.number: p.net.name for p in part.pins if p.net is not None}
            )
    return result


def test_watchdog_svg_matches_golden(symbols: SymbolTable) -> None:
    assert schematic(capture(symbols)).encode() == _GOLDEN.read_bytes()


def test_reversed_diode_pair(symbols: SymbolTable) -> None:
    circuit = _without(symbols, "D1")
    circuit.part("D1", Bat54s(anode="sel", com="x", cathode="GND"))
    with pytest.raises(DefinitionError, match="D1"):
        schematic(circuit)


def test_missing_bleed_path(symbols: SymbolTable) -> None:
    circuit = _without(symbols, "Rb")
    with pytest.raises(DefinitionError, match="Rb"):
        schematic(circuit)


def test_same_wiring_wrong_symbol(symbols: SymbolTable) -> None:
    circuit = _without(symbols, "Rb")
    circuit.part("Rb", Capacitor("10n", a="sel", b="GND"))
    with pytest.raises(DefinitionError, match="Rb"):
        schematic(circuit)


def test_extra_branch(symbols: SymbolTable) -> None:
    circuit = capture(symbols)
    circuit.part("Cextra", Capacitor("1n", a="x", b="GND"))
    with pytest.raises(DefinitionError, match="Cextra"):
        schematic(circuit)


def test_report_embeds_the_actual_child(symbols: SymbolTable) -> None:
    board = Circuit("board", symbols)
    child = board.instance(
        "WD1",
        WatchdogChargePump(),
        ka=board.net("KEEP_ALIVE"),
        sel=board.net("SELECT"),
        GND=board.net("GND"),
    ).circuit
    child.parts["Rs"].value = "150 < 220 & 330"
    svg = schematic(child)
    assert "150 &lt; 220 &amp; 330" in svg
    assert svg.strip() in to_block_html(board)

    child.part("Cextra", Capacitor("1n", a="x", b="GND"))
    report = to_block_html(board)
    assert "Cextra" in report
    assert "KEEP_ALIVE" in report
    assert "<svg" not in report


def test_undrawn_port(symbols: SymbolTable) -> None:
    circuit = capture(symbols)
    circuit.export_net("kap")
    with pytest.raises(DefinitionError, match="kap"):
        schematic(circuit)


def test_undrawn_net(symbols: SymbolTable) -> None:
    circuit = capture(symbols)
    circuit.net("sense")
    with pytest.raises(DefinitionError, match="sense"):
        schematic(circuit)


def test_undrawn_instance(symbols: SymbolTable) -> None:
    circuit = capture(symbols)
    circuit.instance("other", WatchdogChargePump(), ka="ka", sel="sel", GND="GND")
    with pytest.raises(DefinitionError, match="other"):
        schematic(circuit)


def test_template_cannot_bridge_distinct_nets(symbols: SymbolTable) -> None:
    layout = replace(_LAYOUT, ports={**_LAYOUT.ports, "ka": 250})
    with pytest.raises(DefinitionError, match="overlap"):
        layout.svg(capture(symbols))


def test_template_cannot_draw_one_branch_twice(symbols: SymbolTable) -> None:
    copy = replace(_LAYOUT.branches[-1], start=("sel", 700), end=("GND", 700))
    layout = replace(_LAYOUT, branches=(*_LAYOUT.branches, copy))
    with pytest.raises(DefinitionError, match="duplicate symbol"):
        layout.svg(capture(symbols))


def test_template_cannot_omit_clamp(symbols: SymbolTable) -> None:
    layout = replace(
        _LAYOUT, branches=tuple(b for b in _LAYOUT.branches if b.glyph != CLAMP)
    )
    with pytest.raises(DefinitionError, match="D1"):
        layout.svg(capture(symbols))


@pytest.mark.parametrize("contact", [("kap", 92), ("kap", 148)])
def test_unsupported_branch_span(symbols: SymbolTable, contact: Contact) -> None:
    resistor, *rest = _LAYOUT.branches
    layout = replace(_LAYOUT, branches=(replace(resistor, end=contact), *rest))
    with pytest.raises(DefinitionError, match="Rs"):
        layout.svg(capture(symbols))


def test_odd_span_preserves_both_contacts(symbols: SymbolTable) -> None:
    resistor, *rest = _LAYOUT.branches
    layout = replace(_LAYOUT, branches=(replace(resistor, end=("kap", 229)), *rest))
    svg = layout.svg(capture(symbols))
    assert "translate(159.5 142)" in svg
    assert "M-69.5 0H-30M30 0H69.5" in svg


def test_template_cannot_superimpose_storage_and_bleed(symbols: SymbolTable) -> None:
    *others, bleed = _LAYOUT.branches
    storage = others[-1]
    overlaid = replace(bleed, start=storage.start, end=storage.end)
    layout = replace(_LAYOUT, branches=(*others, overlaid))
    with pytest.raises(DefinitionError, match="overlapping schematic branch"):
        layout.svg(capture(symbols))
