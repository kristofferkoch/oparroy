"""Netlist emitter tests: golden output, determinism, order independence."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import pytest

from oparroy.dsl import (
    Capacitor,
    Circuit,
    DefinitionError,
    annotate,
    apply_annotation,
    emit_netlist,
)

if TYPE_CHECKING:
    from conftest import StubSymbols

# Independent recomputation of the emitter's tstamp namespace — if the
# emitter's scheme drifts, this golden test goes red.
_TSTAMP_NS = uuid.uuid5(uuid.NAMESPACE_URL, "https://oparroy.koch.no/dsl/tstamp")

EXPECTED_TEMPLATE = """\
(export (version "E")
  (design
    (source "emit")
    (tool "oparroy-dsl"))
  (components
    (comp (ref "R1")
      (value "1k")
      (footprint "StubFP:R_0603")
      (sheetpath (names "/") (tstamps "/"))
      (tstamps "{r1}"))
    (comp (ref "R2")
      (value "1k")
      (footprint "StubFP:R_0603")
      (sheetpath (names "/") (tstamps "/"))
      (tstamps "{r2}"))
  )
  (nets
    (net (code "1") (name "a")
      (node (ref "R1") (pin "1") (pintype "passive"))
      (node (ref "R2") (pin "2") (pintype "passive")))
    (net (code "2") (name "mid")
      (node (ref "R1") (pin "2") (pintype "passive"))
      (node (ref "R2") (pin "1") (pintype "passive")))
  )
)
"""

EXPECTED = EXPECTED_TEMPLATE.format(
    r1=uuid.uuid5(_TSTAMP_NS, "emit/R1"),
    r2=uuid.uuid5(_TSTAMP_NS, "emit/R2"),
)


def build(symbols: StubSymbols, *, swap: bool = False) -> Circuit:
    c = Circuit("emit", symbols)
    r1 = c.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
    r2 = c.part("R2", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
    a = c.net("a")
    mid = c.net("mid")
    pins = (r2[2], r1[1]) if swap else (r1[1], r2[2])
    c.connect(a, *pins)
    c.connect(mid, r1[2], r2[1])
    return c


def test_emit_matches_golden(symbols: StubSymbols) -> None:
    assert emit_netlist(build(symbols)) == EXPECTED


def test_emission_is_byte_identical_across_runs(symbols: StubSymbols) -> None:
    assert emit_netlist(build(symbols)) == emit_netlist(build(symbols))


def test_emission_independent_of_connect_order(symbols: StubSymbols) -> None:
    assert emit_netlist(build(symbols)) == emit_netlist(build(symbols, swap=True))


def test_empty_net_emits_without_nodes(symbols: StubSymbols) -> None:
    circuit = build(symbols)
    circuit.net("spare")
    rendered = emit_netlist(circuit)
    assert '(net (code "3") (name "spare"))' in rendered


def test_quoting_escapes_strings(symbols: StubSymbols) -> None:
    c = Circuit("esc", symbols)
    r1 = c.part("R1", symbol="Stub:R", value='4k7 "1%"', footprint="StubFP:R_0603")
    n = c.net("a")
    c.connect(n, r1[1], r1[2])
    rendered = emit_netlist(c)
    assert '(value "4k7 \\"1%\\"")' in rendered


def test_quoting_escapes_backslashes(symbols: StubSymbols) -> None:
    c = Circuit("esc", symbols)
    r1 = c.part("R1", symbol="Stub:R", value=r"10k\5%", footprint="StubFP:R_0603")
    n = c.net("a")
    c.connect(n, r1[1], r1[2])
    rendered = emit_netlist(c)
    assert r'(value "10k\\5%")' in rendered


def test_emission_independent_of_declaration_order(symbols: StubSymbols) -> None:
    def reversed_build() -> Circuit:
        c = Circuit("emit", symbols)
        r2 = c.part("R2", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        r1 = c.part("R1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        mid = c.net("mid")
        a = c.net("a")
        c.connect(mid, r2[1], r1[2])
        c.connect(a, r2[2], r1[1])
        return c

    assert emit_netlist(build(symbols)) == emit_netlist(reversed_build())


def test_power_symbols_excluded_from_netlist(symbols: StubSymbols) -> None:
    # Power-library symbols mark the rail for checks but never reach
    # the board: no comp, no node (eeschema excludes them likewise).
    c = build(symbols)
    marker = c.part("P1", symbol="power:+3V3", value="+3V3")
    c.connect("a", marker[1])
    rendered = emit_netlist(c)
    assert '(comp (ref "P1")' not in rendered
    assert '(node (ref "P1")' not in rendered
    assert '(node (ref "R1") (pin "1") (pintype "passive"))' in rendered


def test_note_emits_as_comment_field(symbols: StubSymbols) -> None:
    c = Circuit("emit", symbols)
    r1 = c.part(
        "R1",
        symbol="Stub:R",
        value="1k",
        footprint="StubFP:R_0603",
        note="power LED current limit",
    )
    n = c.net("a")
    c.connect(n, r1[1], r1[2])
    rendered = emit_netlist(c)
    assert '(field (name "Comment") "power LED current limit")' in rendered


def test_note_on_typed_part(symbols: StubSymbols) -> None:
    c = Circuit("emit", symbols)
    c.net("a")
    c.net("b")
    c.part("C1", Capacitor("100n", a="a", b="b"), note="bulk decoupling")
    rendered = emit_netlist(c)
    assert '(field (name "Comment") "bulk decoupling")' in rendered


def test_note_ref_resolves_to_annotated_refdes(symbols: StubSymbols) -> None:
    # The note names the capture identity; emission resolves it to
    # whatever refdes annotation assigned — the text is annotation-proof.
    c = Circuit("emit", symbols)
    u1 = c.part("U1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
    cb = c.part(
        "CBYP",
        symbol="Stub:C",
        value="100n",
        footprint="StubFP:C_0603",
        note="decoupling cap for {U1}",
    )
    n = c.net("a")
    c.connect(n, u1[1], cb[1])
    rules = (("Stub:R", "R"), ("Stub:C", "C"))
    annotation = annotate(c, rules=rules)
    rendered = emit_netlist(apply_annotation(c, annotation))
    assert '(comp (ref "R1")' in rendered
    assert '(field (name "Comment") "decoupling cap for R1")' in rendered


def test_note_ref_prefixes_through_flatten(symbols: StubSymbols) -> None:
    # A note captured inside a subcircuit names the sibling next to it;
    # flattening prefixes the placeholder with the instance path, and
    # the note text itself gains the path as its prefix.
    def child(c: Circuit) -> None:
        u1 = c.part("u1", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
        cb = c.part(
            "cb",
            symbol="Stub:C",
            value="100n",
            footprint="StubFP:C_0603",
            note="decoupling cap for {u1}",
        )
        n = c.net("x")
        c.connect(n, u1[1], cb[1])

    board = Circuit("emit", symbols)
    board.instance("PHY1", child)
    flat = board.flatten()
    assert flat.parts["PHY1/cb"].note == "PHY1: decoupling cap for {PHY1/u1}"
    rendered = emit_netlist(board)
    assert '(field (name "Comment") "PHY1: decoupling cap for PHY1/u1")' in rendered


def test_note_prefixes_with_instance_path(symbols: StubSymbols) -> None:
    # Annotation renumbers refdes board-wide, so a tiled capture's
    # identical notes would be indistinguishable in pcbnew; flattening
    # prepends the instance path. Top-level notes pass through.
    def child(c: Circuit) -> None:
        c.part(
            "u1",
            symbol="Stub:R",
            value="1k",
            footprint="StubFP:R_0603",
            note="node MCU",
        )

    board = Circuit("emit", symbols)
    board.instance("T2", child)
    board.part(
        "U1",
        symbol="Stub:R",
        value="1k",
        footprint="StubFP:R_0603",
        note="supervisor MCU",
    )
    rendered = emit_netlist(board)
    assert '(field (name "Comment") "T2: node MCU")' in rendered
    assert '(field (name "Comment") "supervisor MCU")' in rendered


def test_note_unknown_ref_raises(symbols: StubSymbols) -> None:
    c = Circuit("emit", symbols)
    r1 = c.part(
        "R1",
        symbol="Stub:R",
        value="1k",
        footprint="StubFP:R_0603",
        note="decoupling cap for {U9}",
    )
    n = c.net("a")
    c.connect(n, r1[1], r1[2])
    with pytest.raises(DefinitionError, match="U9"):
        emit_netlist(c)


def test_dnp_emits_kicad_dnp_property(symbols: StubSymbols) -> None:
    # KiCad 10's netlist dialect carries DNP as an empty-valued "dnp"
    # property; pcbnew's importer turns it into the footprint's DNP flag.
    c = Circuit("emit", symbols)
    r1 = c.part(
        "R1",
        symbol="Stub:R",
        value="DNP",
        footprint="StubFP:R_0603",
        dnp=True,
    )
    r2 = c.part("R2", symbol="Stub:R", value="1k", footprint="StubFP:R_0603")
    n = c.net("a")
    c.connect(n, r1[1], r2[1])
    rendered = emit_netlist(c)
    comps = rendered.split('    (comp (ref "')[1:]
    by_ref = {comp.split('"', 1)[0]: comp for comp in comps}
    assert '(property (name "dnp"))' in by_ref["R1"]
    assert '(property (name "dnp"))' not in by_ref["R2"]
    assert rendered.count('(property (name "dnp"))') == 1


def test_dnp_survives_flatten_and_rename(symbols: StubSymbols) -> None:
    def child(c: Circuit) -> None:
        c.part(
            "r",
            symbol="Stub:R",
            value="DNP",
            footprint="StubFP:R_0603",
            dnp=True,
        )

    board = Circuit("emit", symbols)
    board.instance("S1", child)
    flat = board.flatten()
    assert flat.parts["S1/r"].dnp is True
    renamed = flat.renamed({"S1/r": "R9"})
    assert renamed.parts["R9"].dnp is True
