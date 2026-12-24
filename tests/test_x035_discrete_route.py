"""Verify the 0603 candidate on saved copper after cleanup and ground fill."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import (  # noqa: E402
    copper,
    measurement,
    scan_paths,
    score,
    x035_jig,
    x035_route,
)
from boards.ci import (  # noqa: E402
    x035_discrete_route as route,
)
from design import x035_discrete  # noqa:E402


def test_routed_discrete(tmp_path: Path) -> None:
    path = route.fixed(tmp_path)
    refs = {
        path: ref
        for ref, path in json.loads(path.with_suffix(".json").read_text()).items()
    }
    _challenge_supply(path, refs)
    route.complete(path)
    pcb = pcbnew.LoadBoard(str(path))
    assert not copper.ac_cable_issues(pcb, refs)
    assert not measurement.measurement_issues(pcb, refs)
    assert not score.via_land_conflicts(pcb)
    x035_jig.check_jig_paths(pcb, refs)
    assert x035_jig.jig_clearance(pcb, refs) >= 1.25  # noqa: PLR2004
    paths = scan_paths.scan_routes(pcb, {ref: key for key, ref in refs.items()})
    for net in ("srclk", "commit"):
        values = [p.length_mm for p in paths[net].paths.values()]
        assert len(values) == len(x035_discrete.ORDER)
        assert max(values) - min(values) < 120  # noqa: PLR2004
    cli = shutil.which("kicad-cli")
    assert cli
    drc = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603
        [cli, "pcb", "drc", "--format", "json", "-o", str(drc), str(path)], check=True
    )
    result = json.loads(drc.read_text())
    assert not result["violations"]
    assert not result["unconnected_items"]
    feed = next(
        t
        for t in pcb.GetTracks()
        if t.GetNetname() == "CABLE_A" and t.GetLength() > pcbnew.FromMM(5)
    )
    pcb.Remove(feed)
    assert any("CABLE_A" in issue for issue in copper.ac_cable_issues(pcb, refs))


def _challenge_supply(path: Path, refs: dict[str, str]) -> None:
    pcb = pcbnew.LoadBoard(str(path))
    pcb.FindFootprintByReference(refs["T1/AC/C1"]).FindPadByNumber("1").SetNet(
        pcb.FindNet("3V3")
    )
    with pytest.raises(ValueError, match="bypass rail mismatch"):
        x035_route._buffers(pcb, refs)  # noqa: SLF001
