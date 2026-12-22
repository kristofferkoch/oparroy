"""Cross-check the CI ngspice screen against the closed-form RC response."""

import math
import shutil

import pytest

from design.ci_board import capture
from design.ci_reset import Pull, pulls, simulate
from oparroy.dsl import (
    KiCadLibraries,
    annotate,
    apply_annotation,
    raise_on_errors,
    solve,
)


def test_pulls_follow_capture(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    raise_on_errors(solve(board).issues)
    annotated = apply_annotation(board, annotate(board))
    oe, cs = pulls(annotated)
    assert (oe.ref, oe.receivers) == ("R1", 11)
    assert (cs.ref, cs.receivers) == ("R231", 1)
    assert oe.ohms > 0
    assert cs.ohms > 0
    annotated.cut_net("oe_n", [annotated.parts["U8"].pin("13")], name="open_oe")
    with pytest.raises(ValueError, match="topology"):
        pulls(annotated)


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
@pytest.mark.parametrize(("up", "above"), [(47000, False), (4700, True)])
def test_release_matches_rc_and_distinguishes_weak_pull(
    up: int, *, above: bool
) -> None:
    line = Pull("oe_n", "R1", up, 11, 2.24)
    early, late = simulate([line], 50000, 1e-6, 200e-12)[line.net]
    parallel = 1 / (1 / up + 1 / 50000)
    final = parallel * (3.2 / up - 11e-6)
    assert early == pytest.approx(
        final * (1 - math.exp(-2e-6 / (parallel * 200e-12))), abs=0.0002
    )
    assert late == pytest.approx(final, abs=0.0001)
    assert (late > line.threshold) == above
