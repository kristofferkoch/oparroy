"""Verify the 0603 candidate on saved copper after cleanup and ground fill."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import (  # noqa: E402
    bypass,
    copper,
    coupling,
    emc,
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
    _check_reverse_clock(path, {ref: key for key, ref in refs.items()})
    _challenge_supply(path, refs)
    route.complete(path)
    pcb = pcbnew.LoadBoard(str(path))
    _physical_review(pcb, {ref: key for key, ref in refs.items()})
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


def _check_reverse_clock(path: Path, mapping: dict[str, str]) -> None:
    """Check actual pin paths on the alternative before cleanup or stitching."""
    pcb = pcbnew.LoadBoard(str(path))
    snapshot = route.reverse_signals().encode()
    assert hashlib.sha256(snapshot).hexdigest() == route._REVERSE_SIGNALS  # noqa: SLF001
    route.x035_copper._apply(pcb, snapshot)  # noqa: SLF001
    paths = scan_paths.scan_routes(pcb, mapping)
    links = scan_paths.adjacent_clocks(paths)
    assert len(links) == len(x035_discrete.ORDER) - 1
    assert all(link["capture_minus_launch_mm"] < 0 for link in links)


def _challenge_supply(path: Path, refs: dict[str, str]) -> None:
    pcb = pcbnew.LoadBoard(str(path))
    pcb.FindFootprintByReference(refs["T1/AC/C1"]).FindPadByNumber("1").SetNet(
        pcb.FindNet("3V3")
    )
    with pytest.raises(ValueError, match="bypass rail mismatch"):
        x035_route._buffers(pcb, refs)  # noqa: SLF001


def _physical_review(pcb: pcbnew.BOARD, mapping: dict[str, str]) -> None:
    report = emc.screen_x035(pcb)
    assert not report["incomplete"]
    assert report["transfers"]
    assert not report["violations"]
    assert not coupling.coupling_issues(pcb)
    oscillator = bypass.oscillator_screen(pcb, mapping)
    assert not oscillator["nearby_pads"]
    hits = oscillator["intrusions"]
    assert isinstance(hits, list)
    assert not [hit for hit in hits if hit["near_pad_group_or_trace"]]
    silk = [item for item in pcb.GetDrawings() if item.GetLayer() == pcbnew.F_SilkS]
    labels = {item.GetText() for item in silk if isinstance(item, pcbnew.PCB_TEXT)}
    assert {"oparroy CI board", "v1", "S/N"} <= labels
    (panel,) = [
        item
        for item in silk
        if isinstance(item, pcbnew.PCB_SHAPE)
        and item.GetShape() == pcbnew.SHAPE_T_RECT
        and item.IsSolidFill()
    ]
    box = panel.GetBoundingBox()
    assert not any(
        box.Intersects(fp.GetBoundingBox(False, False))  # noqa: FBT003
        for fp in pcb.GetFootprints()
    )
    assert not any(
        box.Intersects(t.GetBoundingBox())
        for t in pcb.GetTracks()
        if isinstance(t, pcbnew.PCB_VIA)
    )
