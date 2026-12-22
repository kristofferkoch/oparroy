"""Check the saved route against the fixed board and actual KiCad fills."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.replay import replay  # noqa: E402

_ROOT = Path(__file__).parents[1]
_CI = _ROOT / "boards/ci"
_INPUT = "a431eb00a4d28babb7b50a8c8fd11ebbb56e30b680f349b95436da173a94c5ad"


def test_stale_source_and_dropped_route(tmp_path: Path) -> None:
    stale = tmp_path / "stale.kicad_pcb"
    stale.write_bytes((_CI / "oparroy-ci.kicad_pcb").read_bytes() + b"\n")
    with pytest.raises(ValueError, match="fixed board changed"):
        replay(source=stale)
    lines = (_CI / "candidates/scan-route.txt").read_bytes().splitlines(keepends=True)
    partial = tmp_path / "partial.txt"
    partial.write_bytes(b"".join(lines[:-1]))
    with pytest.raises(ValueError, match="incomplete"):
        replay(route=partial)


@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="requires KiCad CLI")
def test_filled_review_candidate(tmp_path: Path) -> None:
    candidate = tmp_path / "review.kicad_pcb"
    assert pcbnew.SaveBoard(str(candidate), replay(), aSkipSettings=True)
    assert hashlib.sha256(candidate.read_bytes()).hexdigest() == _INPUT
    output = tmp_path / "scored"
    result = subprocess.run(  # noqa: S603 — project scoring command
        [
            sys.executable,
            "-m",
            "boards.ci.score",
            str(output),
            "--candidate",
            str(candidate),
        ],
        cwd=_ROOT,
        check=False,
    )
    report = json.loads((output / "score.json").read_text())
    for key in (
        "unconnected_pairs",
        "drc_unconnected_items",
        "violations",
        "layout_issues",
        "plane_issues",
        "via_land_conflicts",
        "missing_source_tracks_or_vias",
    ):
        assert not report[key], key
    returns = report["return_paths"]
    assert not returns["incomplete"]
    assert not returns["plane_crossings"]
    # Keep the actual failure visible until routing closes the transfer budget.
    distant = sum(t["too_far"] for t in returns["transfers"])
    assert distant == returns["violations"]
    assert distant <= 44  # noqa: PLR2004 — measured review baseline
    assert result.returncode == int(bool(distant))
