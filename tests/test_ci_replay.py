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
from boards.ci.score import RouteError, _kicad_env  # noqa: E402
from boards.ci.stitch import _sites, _supplement  # noqa: E402

_ROOT = Path(__file__).parents[1]
_CI = _ROOT / "boards/ci"
_INPUT = "2b84b623c0e8725340f41cc078fea0d7766f0803577d31c5e5f2a32b6c7d47be"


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
    # A single pass grounds a 61 mm B.Cu finger near (67.5, 67.9).
    # Recheck the CLI refill independently of the generator's cached sites.
    _check_stitches(output / "oparroy-ci.kicad_pcb")
    returns = report["return_paths"]
    assert not returns["incomplete"]
    assert not returns["plane_crossings"]
    # Keep the actual failure visible until routing closes the transfer budget.
    distant = sum(t["too_far"] for t in returns["transfers"])
    assert distant == returns["violations"]
    assert distant <= 23  # noqa: PLR2004 — measured review baseline
    assert result.returncode == int(bool(distant))


def test_kicad_env_supplies_stock_libraries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    libraries = tmp_path / "footprints"
    (libraries / "Resistor_SMD.pretty").mkdir(parents=True)
    monkeypatch.setenv("OPARROY_KICAD_FOOTPRINT_DIR", str(libraries))
    config_home = tmp_path / "config"
    env = _kicad_env(config_home)
    assert env["KICAD_CONFIG_HOME"] == str(config_home)
    version = ".".join(pcbnew.GetBuildVersion().split(".")[:2])
    table = (config_home / version / "fp-lib-table").read_text()
    assert '"Resistor_SMD"' in table
    assert str(libraries / "Resistor_SMD.pretty") in table

    monkeypatch.delenv("OPARROY_KICAD_FOOTPRINT_DIR")
    monkeypatch.delenv("KICAD10_FOOTPRINT_DIR", raising=False)
    with pytest.raises(RouteError, match="OPARROY_KICAD_FOOTPRINT_DIR"):
        _kicad_env(tmp_path / "empty-config")


def _check_stitches(path: Path) -> None:
    board = pcbnew.LoadBoard(str(path))
    outer = [z for z in board.Zones() if z.GetZoneName().startswith("outer-ground-")]
    assert {z.GetLayer() for z in outer} == {pcbnew.F_Cu, pcbnew.B_Cu}
    assert all(z.GetFilledPolysList(z.GetLayer()).Area() for z in outer)
    assert not _supplement(outer, *_sites(board, outer))
