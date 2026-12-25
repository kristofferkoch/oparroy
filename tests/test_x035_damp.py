"""Check both split scan trees against the local board's measured forks."""

import pytest

from oparroy.dsl import (
    KiCadLibraries,
    Tier,
    annotate,
    apply_annotation,
    raise_on_errors,
    solve,
)

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import emc  # noqa: E402
from design import x035_damp  # noqa: E402
from design.ci_quote import source_for  # noqa: E402


def test_scan_forks(kicad_libs: KiCadLibraries) -> None:
    capture = x035_damp.capture(kicad_libs)
    raise_on_errors(solve(capture).issues)
    board = apply_annotation(capture, annotate(capture))

    def pins(name: str) -> set[str]:
        return {f"{p.part.ref}.{p.number}" for p in board.nets[name].pins}

    receivers = ((17, 19, 22, 29), (23,), (18, 20, 24, 25), (21, 26, 27, 28))
    for tree, gpio, source, shift, observe in (
        ("srclk", 29, 343, 11, 2),
        ("commit", 32, 348, 12, 1),
    ):
        assert pins(f"{tree}_src") == {f"U39.{gpio}", f"R{source}.1"}
        assert pins(tree) == {f"R{source}.2"} | {
            f"R{source + i}.1" for i in range(1, 5)
        }
        for i, group in enumerate(receivers, 1):
            assert pins(f"{tree}_{i}") == {f"R{source + i}.2"} | {
                f"U{u}.{observe if u in (20, 21) else shift}" for u in group
            }
        for i in range(5):
            resistor = board.parts[f"R{source + i}"]
            assert resistor.value == ("68" if i else "33")
            assert resistor.footprint == "Resistor_SMD:R_0603_1608Metric"
            assert not resistor.dnp
            order = source_for(str(resistor.value), resistor.footprint)
            assert order.lcsc == ("C27592" if i else "C23140")
            assert order.tier == (Tier.EXTENDED if i else Tier.BASIC)


def test_damping_return_scope() -> None:
    """One surviving split branch must trigger checks on both complete trees."""
    board = pcbnew.BOARD()
    board.Add(pcbnew.NETINFO_ITEM(board, "commit_2"))
    missing = emc.screen_x035(board)["incomplete"]
    assert {
        f"{net}_{end}" for net in ("srclk", "commit") for end in ("src", 1, 2, 3, 4)
    } <= set(missing)
