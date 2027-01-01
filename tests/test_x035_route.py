"""Read back fixed copper, challenge bypass evidence and replay the signal routes."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import bypass, emc, scan_paths, x035_copper, x035_route  # noqa: E402
from boards.ci.copper import copper_issues, stitching_issues  # noqa: E402
from boards.ci.measurement import measurement_issues  # noqa: E402
from boards.ci.score import via_land_conflicts  # noqa: E402
from boards.ci.x035_jig import check_jig_paths, jig_clearance  # noqa: E402
from design import x035_band, x035_full  # noqa: E402


@pytest.mark.heavy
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
    # RemoveNative avoids Remove's thisown=1 capsule drain:
    # https://github.com/swig/swig/issues/3600
    board.RemoveNative(trace)
    broken = tmp_path / "broken.kicad_pcb"
    assert pcbnew.SaveBoard(str(broken), board, aSkipSettings=True)
    issues = bypass.review(broken)["issues"]
    assert isinstance(issues, list)
    assert any(f"{stage}.16 lacks a track" in issue for issue in issues)

    _check_snapshot(path, broken, refs)
    cli = shutil.which("kicad-cli")
    if cli is None:
        pytest.skip("kicad-cli not provisioned")
    drc = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603 — pinned KiCad CLI, generated board
        [cli, "pcb", "drc", "--format", "json", "-o", str(drc), str(path)],
        check=True,
    )
    result = json.loads(drc.read_text())
    assert not result["violations"]
    assert not result["unconnected_items"]
    _check_standalone_models(path, cli)


def _check_snapshot(path: Path, broken: Path, refs: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="fixed geometry changed"):
        x035_copper.complete(broken, outer_ground=False)
    truncated = path.with_suffix(".txt")
    truncated.write_bytes(x035_copper.ROUTES.read_bytes()[:-100])
    with pytest.raises(ValueError, match="snapshot changed"):
        x035_copper.complete(path, truncated, outer_ground=False)
    x035_copper.complete(path, outer_ground=False)
    summary = json.loads(path.with_suffix(".cleanup.json").read_text())
    assert summary["after"]["vias"] < summary["before"]["vias"]
    assert summary["after"]["length_mm"] < summary["before"]["length_mm"]
    assert not emc.X035_SCAN_NETS.intersection(summary["edits_by_net"])
    board = pcbnew.LoadBoard(str(path))
    assert not copper_issues(board)
    assert not measurement_issues(board, refs)
    assert not via_land_conflicts(board)
    routes = scan_paths.scan_routes(board, {ref: key for key, ref in refs.items()})
    assert routes["PLANE/chain_obs1"].driver == f"{refs['PLANE/OBS1/U1']}.9"
    assert routes["sdi"].driver == f"{refs['PLANE/OBS0/U1']}.9"
    assert len(scan_paths.adjacent_clocks(routes)) == len(x035_band.ORDER) - 1

    # Guard the centre-fed trees against reverting to the supervisor fork.
    # Both original trees spread receivers over more than 160 mm of path.
    for net in ("srclk", "commit"):
        tree = routes[net]
        assert len(tree.paths) == len(x035_band.ORDER)
        assert all(j["degree"] != 1 for j in tree.junctions)
        lengths = [distance.length_mm for distance in tree.paths.values()]
        assert max(lengths) - min(lengths) < 120  # noqa: PLR2004 — mm

    _check_jig(board, refs)
    _check_returns(board, refs)
    _check_oscillator(board, refs)


def _check_oscillator(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    mapping = {ref: path for path, ref in refs.items()}

    def nearby() -> set[str]:
        hits = bypass.oscillator_screen(board, mapping)["intrusions"]
        assert isinstance(hits, list)
        return {hit["net"] for hit in hits if hit["near_pad_group_or_trace"]}

    assert not nearby()
    screen = bypass.oscillator_screen(board, mapping)
    assert not screen["nearby_pads"]
    # Bring the unconnected GPIO12 land into the crystal group without
    # moving a single track. The track-only screen must stay quiet.
    chip = board.FindFootprintByReference(refs["SUP/U1"])
    land = chip.FindPadByNumber("15")
    old = land.GetPosition()
    land.SetPosition(board.FindFootprintByReference(refs["SUP/X1"]).GetPosition())
    assert not nearby()
    screen = bypass.oscillator_screen(board, mapping)
    assert screen["nearby_pads"] == [f"{refs['SUP/U1']}.15"]
    land.SetPosition(old)
    via = pcbnew.PCB_VIA(board)
    via.SetNet(board.FindNet("swio"))
    via.SetWidth(pcbnew.FromMM(0.45))
    via.SetPosition(board.FindFootprintByReference(refs["SUP/X1"]).GetPosition())
    board.Add(via)
    assert nearby() == {"swio"}


def _check_returns(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    capacitors = tuple(refs[path] for path in x035_full.RETURN_SITES)
    assert not stitching_issues(board, capacitors)
    report = emc.screen_x035(board)
    assert not report["incomplete"]
    assert not report["plane_crossings"]
    critical = {"srclk", "commit"} | emc.ADC_NETS | emc.SUPERVISOR_NETS
    transfers = [t for t in report["transfers"] if t["net"] in critical]
    assert {"srclk", "commit", "T6/F8_cs"} <= {t["net"] for t in transfers}
    # Keep the 5 mm target from docs/ci-layout.md#x035-return-paths.
    _check_transfers(report)
    # Remove the shared T1/T2 return without changing the copper.
    board.FindFootprintByReference(refs["ViaC31"]).SetDNP(True)  # noqa: FBT003
    challenged = emc.screen_x035(board)
    missed = {t["net"] for t in challenged["transfers"] if t["too_far"]}
    assert {"PLANE/chain_t1", "T1/swio", "T2/swio"} <= missed
    with pytest.raises(AssertionError, match="distant transfers"):
        _check_transfers(challenged)


def _check_transfers(report: emc.ReturnReport) -> None:
    far = [t for t in report["transfers"] if t["too_far"]]
    assert not far, f"distant transfers: {far}"


def _check_standalone_models(path: Path, cli: str) -> None:
    """Load the routed board alone. KiCad can silently omit missing bodies."""
    folder = path.parent / "standalone"
    folder.mkdir()
    copy = folder / "copy.kicad_pcb"
    shutil.copyfile(path, copy)
    output = path.parent / "assembly.step"
    subprocess.run(  # noqa: S603 — pinned KiCad CLI, isolated copy
        [cli, "pcb", "export", "step", "--no-board-body", "-o", str(output), str(copy)],
        cwd=folder,
        env={**os.environ, "KICAD10_3DMODEL_DIR": str(folder)},
        check=True,
    )
    step = output.read_bytes()
    for part in (
        b"HC-TYPE-C-16P-01A",
        b"TS-1187A-B-A-B",
        b"PKLCS1212E4001-R1",
        b"RK09K1130A6S",
        b"SSOP-28_3.9x9.9mm_P0.635mm",
    ):
        assert b"PRODUCT('" + part + b"'" in step

    # Only direct children of the root count. A connector's contacts and
    # shell are separate solids in a single component assembly.
    links = re.findall(
        rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\([^;]*?,\s*(#\d+),\s*(#\d+),", step
    )
    parents = [parent for parent, _ in links]
    (root,) = set(parents) - {child for _, child in links}
    board = pcbnew.LoadBoard(str(copy))
    bare = {"TestPoint:TestPoint_Pad_1.5x1.5mm", "MountingHole:MountingHole_3.2mm_M3"}
    expected = sum(fp.GetFPIDAsString() not in bare for fp in board.GetFootprints())
    assert parents.count(root) == expected


def _check_jig(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    assert jig_clearance(board, refs) >= 1.25  # noqa: PLR2004 — mm barrel radius
    check_jig_paths(board, refs)
    with pytest.raises(ValueError, match="T0/TP1 must land on TP4"):
        jig_clearance(board, refs | {"T0/TP1": "TP1"})
    with pytest.raises(ValueError, match="TPwatch0 misses"):
        check_jig_paths(board, refs | {"PLANE/AUX2/U1": refs["PLANE/AUX1/U1"]})
