"""Compare the CI PCB directly with the solved, annotated design capture."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from design.ci_board import capture
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    LibraryError,
    annotate,
    apply_annotation,
    raise_on_errors,
    solve,
)

pcbnew = pytest.importorskip("pcbnew")
pytestmark = pytest.mark.heavy

PCB = Path(__file__).parents[1] / "boards/ci/oparroy-ci.kicad_pcb"


def _check(board: pcbnew.BOARD, circuit: Circuit) -> None:
    parts = {r: p for r, p in circuit.parts.items() if not p.symbol.is_power}
    footprints = list(board.GetFootprints())
    assert {fp.GetReference() for fp in footprints} == parts.keys(), "reference set"
    assert len(footprints) == len(parts), "duplicate reference"
    for fp in footprints:
        ref = fp.GetReference()
        part = parts[ref]
        assert fp.GetValue() == part.value, f"{ref} value"
        assert fp.GetFPIDAsString() == part.footprint, f"{ref} footprint"
        assert fp.IsDNP() == part.dnp, f"{ref} DNP"
        nets = {pin.number: pin.net.name if pin.net else "" for pin in part.pins}
        # Repeated numbers (e.g. regulator tab and output lead) must agree
        # on every physical pad. Unnumbered locating holes have no net.
        pads = list(fp.Pads())
        # The potentiometer's mounting tabs have no symbol pin.
        numbers = {p.GetNumber() for p in pads if p.GetNumber()}
        if (
            part.footprint
            == "Potentiometer_THT:Potentiometer_Alps_RK09K_Single_Vertical"
        ):
            nets["MP"] = ""
        assert numbers == nets.keys(), f"{ref} pins"
        for pad in pads:
            number = pad.GetNumber()
            assert pad.GetNetname() == nets.get(number, ""), f"{ref}.{number} net"


@pytest.fixture(scope="module")
def annotated() -> Circuit:
    try:
        libs = KiCadLibraries.from_env()
    except LibraryError:
        pytest.skip("KiCad libraries not provisioned")
    circuit = capture(libs)
    raise_on_errors(solve(circuit).issues)
    return apply_annotation(circuit, annotate(circuit))


def test_board_matches_capture(annotated: Circuit) -> None:
    _check(pcbnew.LoadBoard(str(PCB)), annotated)


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (lambda fp: fp.SetReference("X999"), "reference set"),
        (lambda fp: fp.SetValue("wrong"), "C1 value"),
        (
            lambda fp: fp.SetFPIDAsString("Resistor_SMD:R_0603_1608Metric"),
            "C1 footprint",
        ),
        (lambda fp: fp.SetDNP(not fp.IsDNP()), "C1 DNP"),
        (lambda fp: fp.FindPadByNumber("1").SetNumber("9"), "C1 pins"),
    ],
)
def test_reject_drift(
    annotated: Circuit, change: Callable[[pcbnew.FOOTPRINT], None], error: str
) -> None:
    board = pcbnew.LoadBoard(str(PCB))
    change(board.FindFootprintByReference("C1"))
    with pytest.raises(AssertionError, match=error):
        _check(board, annotated)


def test_reject_one_wrong_regulator_output_pad(annotated: Circuit) -> None:
    board = pcbnew.LoadBoard(str(PCB))
    regulator = board.FindFootprintByReference("U21")
    lead, _tab = (pad for pad in regulator.Pads() if pad.GetNumber() == "2")
    lead.SetNetCode(board.FindNet("GND").GetNetCode())
    with pytest.raises(AssertionError, match=r"U21\.2 net"):
        _check(board, annotated)


def test_reject_duplicate_reference(annotated: Circuit) -> None:
    board = pcbnew.LoadBoard(str(PCB))
    board.Add(pcbnew.FOOTPRINT(board.FindFootprintByReference("C1")))
    with pytest.raises(AssertionError, match="duplicate reference"):
        _check(board, annotated)


def test_reject_unexpected_connection(annotated: Circuit) -> None:
    board = pcbnew.LoadBoard(str(PCB))
    pad = board.FindFootprintByReference("J2").FindPadByNumber("A8")
    pad.SetNetCode(board.FindNet("GND").GetNetCode())
    with pytest.raises(AssertionError, match=r"J2\.A8 net"):
        _check(board, annotated)
