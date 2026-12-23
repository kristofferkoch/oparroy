"""Check the saved route against the fixed board and actual KiCad fills."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.measurement import measurement_issues  # noqa: E402
from boards.ci.replay import replay  # noqa: E402
from boards.ci.score import RouteError, _kicad_env  # noqa: E402
from boards.ci.stitch import _anchor_lobes, _sites, _supplement  # noqa: E402

_ROOT = Path(__file__).parents[1]
_CI = _ROOT / "boards/ci"
_INPUT = "a5a60796f140742658857705a3c0323028de0056e0210cb07dff92f5e26f4ca0"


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
        "measurement_issues",
        "copper_issues",
        "coupling_issues",
        "plane_issues",
        "via_land_conflicts",
        "missing_source_tracks_or_vias",
    ):
        assert not report[key], key
    # A single pass grounds a 61 mm B.Cu finger near (67.5, 67.9).
    # Recheck the CLI refill independently of the generator's cached sites.
    _check_stitches(output / "oparroy-ci.kicad_pcb")
    _challenge_measurement(output / "oparroy-ci.kicad_pcb")
    returns = report["return_paths"]
    adc = {"T6/F8_cs", "T6/F8_sclk", "T6/F8_sdata"}
    assert {t["net"] for t in returns["transfers"] if t["net"] in adc} == adc
    assert not [t for t in returns["transfers"] if t["net"] in adc and t["too_far"]]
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
    sites, seeds = _sites(board, outer)
    assert not _supplement(outer, sites, seeds)
    assert not _anchor_lobes(board, sites, seeds)


def _challenge_measurement(path: Path) -> None:
    board = pcbnew.LoadBoard(str(path))
    shunt = board.FindFootprintByReference("R234")
    for number in ("1", "2"):
        force, sense = [p for p in shunt.Pads() if p.GetNumber() == number]
        # KiCad allows a same-net bridge. The bare-board test must catch it.
        bridge = pcbnew.PCB_TRACK(board)
        bridge.SetStart(force.GetPosition())
        bridge.SetEnd(sense.GetPosition())
        bridge.SetLayer(pcbnew.F_Cu)
        bridge.SetWidth(pcbnew.FromMM(0.2))
        bridge.SetNet(force.GetNet())
        board.Add(bridge)
        assert any(
            f"R234.{number} needs an isolated pickup" in issue
            for issue in measurement_issues(board)
        )
        assert shunt.GetDuplicatePadNumbersAreJumpers()
        board.Remove(bridge)
    assert not measurement_issues(board)
    board.FindFootprintByReference("C61").SetPosition(pcbnew.VECTOR2I_MM(72, 138))
    assert any("C61.1" in issue for issue in measurement_issues(board))
