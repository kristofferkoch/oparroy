"""Cross-check the CI ngspice screen against the closed-form RC response."""

import math
import shutil
from dataclasses import replace

import pytest

from design.ci_board import capture
from design.ci_reset import Pull, pulls, release, report_corners, simulate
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
    assert report_corners([oe, cs]) == 0
    assert release(oe).high_margin == pytest.approx(0.88476, abs=1e-5)
    assert release(cs).high_margin == pytest.approx(0.51386, abs=1e-5)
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


@pytest.mark.parametrize(
    ("line", "issue"),
    [
        (Pull("oe_n", "R1", 47000, 11, 2.24), "reset high"),
        (Pull("T6/F8_cs", "R231", 47000, 1, 2.4), "reset high"),
        (Pull("oe_n", "R1", 4700, 11, 2.24), "enable rise"),
        (Pull("oe_n", "R1", 820, 11, 2.24), "sink current"),
    ],
)
def test_unsafe_pull_rejected(line: Pull, issue: str) -> None:
    assert issue in release(line).issues(line)
    assert report_corners([line]) == 1


def test_enable_release_window() -> None:
    line = Pull("oe_n", "R1", 1000, 11, 2.24)
    result = release(line)
    assert result.time_to_high == pytest.approx(249.84e-9, abs=1e-11)
    assert result.rise == pytest.approx(482.88e-9, abs=1e-11)
    assert result.sink == pytest.approx(3.64836e-3, abs=1e-8)
    assert release(line, 210e-12).issues(line) == ["enable rise"]
    assert math.isinf(release(replace(line, ohms=47000)).time_to_high)
