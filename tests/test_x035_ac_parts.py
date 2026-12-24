"""Freeze trial sourcing independently of the shared watchdog BOM."""

from pathlib import Path

from design.x035_ac import capture
from design.x035_ac_parts import fitted
from oparroy.dsl import KiCadLibraries


def test_trial_orders(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    orders = fitted(board)
    expected = {
        "U1 U2": "C80500",
        "D1 D2 D3 D4": "C85389",
        "D5 D6 D7 D8": "C7420333",
        "D9": "C12743",
        "D10": "C7502691",
        "D11": "C22375299",
        "R1 R2": "C22808",
        "R3 R4": "C23179",
        "R5 R6": "C4216",
        "RN1": "C110924",
        "R11": "C22978",
        "R12": "C23253",
        "C1 C2 C3 C4": "C14663",
        "C5 C6": "C16033",
    }
    assert {ref: part.lcsc for ref, part in orders.items()} == {
        ref: code for group, code in expected.items() for ref in group.split()
    }
    for ref, part in orders.items():
        assert part.datasheet
        sheet = Path(part.datasheet)
        assert any(sheet.glob("*.pdf"))
        assert part.lcsc
        assert part.lcsc in (sheet / "notes/facts.md").read_text()
        assert part.lcsc in (board.parts[ref].note or "")
