"""Read back the first copper pass and break a real bypass connection."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import bypass, x035_route  # noqa: E402
from design import x035_band  # noqa: E402


def test_scan_and_flash_copper(tmp_path: Path) -> None:
    path = x035_route.generate(tmp_path)
    refs = {
        key: ref
        for ref, key in json.loads(path.with_suffix(".json").read_text()).items()
    }
    expected = {f"{refs[f'PLANE/{stage}/U1']}.16" for stage in x035_band.ORDER}
    expected.add(f"{refs['SUP/U2']}.8")
    report = bypass.review(path)
    assert not report["issues"]
    assert isinstance(report["pins"], dict)
    assert report["pins"].keys() == expected

    board = pcbnew.LoadBoard(str(path))
    stage = refs["PLANE/AUX0/U1"]
    power = board.FindFootprintByReference(stage).FindPadByNumber("16")
    (trace,) = (
        track for track in board.GetTracks() if track.GetStart() == power.GetPosition()
    )
    board.Remove(trace)
    broken = tmp_path / "broken.kicad_pcb"
    assert pcbnew.SaveBoard(str(broken), board, aSkipSettings=True)
    issues = bypass.review(broken)["issues"]
    assert isinstance(issues, list)
    assert any(f"{stage}.16 lacks a track" in issue for issue in issues)

    cli = shutil.which("kicad-cli")
    if cli is None:
        pytest.skip("kicad-cli not provisioned")
    drc = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603 — pinned KiCad CLI, generated board
        [cli, "pcb", "drc", "--format", "json", "-o", str(drc), str(path)],
        check=True,
    )
    assert not json.loads(drc.read_text())["violations"]
