"""Real KiCad/Freerouting round trips on a two-pad board.

The nix dev shell supplies pcbnew and Freerouting. The failure cases inject a
router executable so they exercise process and SES error handling without
relying on a particular autorouter's internal failure modes.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PCBNEW = importlib.util.find_spec("pcbnew")
FREEROUTING = shutil.which("freerouting")

pytestmark = pytest.mark.skipif(
    PCBNEW is None or FREEROUTING is None,
    reason="pcbnew and freerouting are provisioned by the nix dev shell",
)

_ROOT = Path(__file__).parent.parent
_SCRIPT = _ROOT / "boards" / "ci" / "freeroute.py"
_FIXTURE = _ROOT / "tests" / "fixtures" / "freerouting-fixture.kicad_pcb"
_UNROUTED_SES = _ROOT / "tests" / "fixtures" / "freerouting-unrouted.ses"


def _route(
    tmp_path: Path,
    *,
    passes: int = 4,
    router: Path | None = None,
    output: Path | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    source = tmp_path / _FIXTURE.name
    shutil.copyfile(_FIXTURE, source)
    candidate = output or tmp_path / "candidate.kicad_pcb"
    command = [
        sys.executable,
        str(_SCRIPT),
        str(source),
        "--output",
        str(candidate),
        "--passes",
        str(passes),
    ]
    if router is not None:
        command.extend(("--router", str(router)))
    result = subprocess.run(  # noqa: S603 — runs the checked-in route command
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    return result, source, candidate


def _executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.mark.heavy
def test_freerouting_round_trip(tmp_path: Path) -> None:
    import pcbnew  # noqa: PLC0415 — dev-shell only, see module docstring

    result, source, candidate = _route(tmp_path)

    assert result.returncode == 0, result.stderr
    assert "unconnected pad pairs: 0" in result.stdout
    assert source.read_bytes() == _FIXTURE.read_bytes()
    assert candidate.is_file()
    board = pcbnew.LoadBoard(str(candidate))
    board.GetConnectivity().RecalculateRatsnest()
    assert board.GetConnectivity().GetUnconnectedCount(False) == 0  # noqa: FBT003
    assert len(list(board.GetTracks())) > 0


def test_unrouted_session_reports_unconnected_pads(tmp_path: Path) -> None:
    router = _executable(
        tmp_path / "unrouted-router",
        "#!/usr/bin/env python3\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "assert '--gui.enabled=false' in sys.argv\n"
        "assert '--router.fanout.max_passes=1' in sys.argv\n"
        "assert '--router.optimizer.enabled=false' in sys.argv\n"
        "assert '--router.autorouter.max_passes=4' in sys.argv\n"
        "assert os.environ['JAVA_TOOL_OPTIONS'] == '-Djava.awt.headless=true'\n"
        "assert os.environ['DISPLAY'] == ''\n"
        "assert os.environ['WAYLAND_DISPLAY'] == ''\n"
        "output = sys.argv[sys.argv.index('-do') + 1]\n"
        f"shutil.copyfile({str(_UNROUTED_SES)!r}, output)\n",
    )

    result, source, candidate = _route(tmp_path, router=router)

    assert result.returncode == 1
    assert "unconnected pad pairs: 1" in result.stdout
    assert "candidate has 1 unconnected pad pair" in result.stderr
    assert candidate.is_file()
    assert source.read_bytes() == _FIXTURE.read_bytes()


def test_router_failure_is_reported_without_candidate(tmp_path: Path) -> None:
    router = _executable(
        tmp_path / "failing-router",
        "#!/bin/sh\necho 'deliberate router failure' >&2\nexit 23\n",
    )

    result, source, candidate = _route(tmp_path, router=router)

    assert result.returncode == 1
    assert "router exited 23" in result.stderr
    assert "deliberate router failure" in result.stderr
    assert not candidate.exists()
    assert source.read_bytes() == _FIXTURE.read_bytes()


def test_refuses_to_overwrite_input(tmp_path: Path) -> None:
    source = tmp_path / _FIXTURE.name
    shutil.copyfile(_FIXTURE, source)
    before = source.read_bytes()

    result, _, _ = _route(tmp_path, output=source)

    assert result.returncode == 1
    assert "output must differ from input" in result.stderr
    assert source.read_bytes() == before


@pytest.mark.heavy
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="KiCad CLI required")
def test_score_keeps_incomplete_board_and_recounts_after_fill(tmp_path: Path) -> None:
    import json  # noqa: PLC0415

    import pcbnew  # noqa: PLC0415 — dev-shell only

    from boards.ci.score import plane_checks  # noqa: PLC0415
    from design.ci_layout import ci_rules  # noqa: PLC0415

    source = _SCRIPT.with_name("oparroy-ci.kicad_pcb")
    before = source.read_bytes()
    folder = tmp_path / "score"
    command = [
        sys.executable,
        "-m",
        "boards.ci.score",
        str(folder),
        "--candidate",
        str(source),
    ]
    result = subprocess.run(  # noqa: S603 — checked-in score command
        command, cwd=_ROOT, check=False, capture_output=True, text=True
    )
    assert result.returncode == 1, result.stderr
    assert source.read_bytes() == before
    score = json.loads((folder / "score.json").read_text())
    assert score["router"] is None
    assert "${KIPRJMOD}/Oparroy.pretty" in (folder / "fp-lib-table").read_text()
    assert list((folder / "Oparroy.pretty").glob("*.kicad_mod"))
    assert (folder / "models/HC-TYPE-C-16P-01A.stpZ").is_file()
    board = pcbnew.LoadBoard(str(folder / source.name))
    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    assert score["unconnected_pairs"] == connectivity.GetUnconnectedCount(False)  # noqa: FBT003
    assert score["unconnected_pairs"] > score["drc_unconnected_items"]
    assert score["missing_source_tracks_or_vias"] == 0
    bypass = score["decoupling"]["SUP/C_dvdd50 local bypass"]
    assert bypass["pin"] == "50"
    assert 0 < bypass["distance_mm"] <= bypass["supply"]["length_mm"] + 1e-5
    assert bypass["supply"]["squares"] > 0
    assert score["layout_issues"] == []
    assert score["filled_zones"] > 0
    areas, issues = plane_checks(
        board, ci_rules(json.loads((folder / "placement-map.json").read_text()))
    )
    assert score["filled_area_mm2"] == areas
    assert score["plane_issues"] == issues
    assert score["return_paths"]["violations"] == 0
    assert "srclk" in score["return_paths"]["nets"]
    # The fixed latch escape still needs to reach every scan stage.
    assert set(score["return_paths"]["incomplete"]) == {"commit"} | {
        net for net in score["return_paths"]["nets"] if not score["copper_mm"][net]
    }
    assert score["vias"] > 0
    assert score["usb_skew_mm"]["USB connector pair"] == pytest.approx(
        abs(score["copper_mm"]["USB_DP"] - score["copper_mm"]["USB_DM"]), abs=1e-6
    )
    assert sum(score["violations"].values()) == len(
        json.loads((folder / "drc.json").read_text())["violations"]
    )
    for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
        assert "<svg" in (folder / f"{layer}.svg").read_text()

    again = subprocess.run(  # noqa: S603 — checked-in score command
        command, cwd=_ROOT, check=False, capture_output=True, text=True
    )
    assert again.returncode != 0
    assert json.loads((folder / "score.json").read_text()) == score


@pytest.mark.heavy
def test_fixed_route_survives_empty_session(tmp_path: Path) -> None:
    from boards.ci.freeroute import ConservativeRouting, route  # noqa: PLC0415
    from oparroy.dsl import parse_board  # noqa: PLC0415

    # Remove the fixture's placement so the session adds no tracks or parts.
    session = tmp_path / "empty.ses"
    template = _UNROUTED_SES.read_text()
    session.write_text(
        template[: template.index("(component")]
        + ")\n"
        + template[template.index("(was_is") :]
    )
    router = _executable(
        tmp_path / "empty-router",
        "#!/usr/bin/env python3\n"
        "import os, pathlib, shutil, sys\n"
        "assert '--router.autorouter.max_items=64' in sys.argv\n"
        "assert '--router.automatic_neckdown=false' in sys.argv\n"
        "assert '--router.strict_drc=true' in sys.argv\n"
        "assert '--router.autorouter.start_necked=false' in sys.argv\n"
        "assert '--router.autorouter.via_in_pad=false' in sys.argv\n"
        "assert '--router.autorouter.via_touching_pad=false' in sys.argv\n"
        "print('router finished')\n"
        "dsn = pathlib.Path(sys.argv[sys.argv.index('-de') + 1]).read_text()\n"
        "assert '(type fix)' in dsn and '(type route)' not in dsn\n"
        "assert all('450:200' not in s for s in dsn.splitlines() if '(use_via ' in s)\n"
        "assert any('450:200' in s and '(type fix)' in s for s in dsn.splitlines())\n"
        f"shutil.copyfile({str(session)!r}, sys.argv[sys.argv.index('-do') + 1])\n",
    )
    source = _SCRIPT.with_name("oparroy-ci.kicad_pcb")
    candidate = tmp_path / source.name
    policy = ConservativeRouting()
    assert (
        route(
            source,
            candidate,
            router=str(router),
            passes=1,
            timeout=30,
            lock_existing=True,
            max_items=64,
            conservative=policy,
            log=tmp_path / "router.log",
        )
        > 0
    )
    assert [edit["scope"] for edit in policy.edits] == [
        "structure",
        "LocalPower",
        "Tap",
    ]
    assert "router finished" in (tmp_path / "router.log").read_text()
    before = parse_board(source.read_text())
    after = parse_board(candidate.read_text())
    assert before.segments
    assert before.vias
    assert after.segments == before.segments
    assert after.vias == before.vias
    assert '(group "critical-routes"' in candidate.read_text()


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        ("(type fix)", "(type route)", "fixed CI wiring"),
        ('(padstack "Via[0-3]_450:200_um"', "(padstack unknown", "padstack"),
        ("(class Tap ", "(class Unknown ", "unexpected CI via rule"),
        ('(use_via "Via[0-3]_450:200_um")', "", "missing CI via rules"),
    ],
)
def test_conservative_mode_rejects_changed_dsn(
    tmp_path: Path, before: str, after: str, reason: str
) -> None:
    import pcbnew  # noqa: PLC0415

    from boards.ci.freeroute import ConservativeRouting, RouteError  # noqa: PLC0415

    board = pcbnew.LoadBoard(str(_SCRIPT.with_name("oparroy-ci.kicad_pcb")))
    for track in board.GetTracks():
        track.SetLocked(True)  # noqa: FBT003 — KiCad binding
    dsn = tmp_path / "ci.dsn"
    assert pcbnew.ExportSpecctraDSN(board, str(dsn))
    original = dsn.read_text()
    assert before in original
    changed = original.replace(before, after, 1)
    dsn.write_text(changed)
    policy = ConservativeRouting()
    with pytest.raises(RouteError, match=reason):
        policy.apply(dsn)
    assert dsn.read_text() == changed
    assert policy.edits == []


def test_outer_only_planes_and_session(tmp_path: Path) -> None:
    import pcbnew  # noqa: PLC0415

    from boards.ci.freeroute import (  # noqa: PLC0415
        ConservativeRouting,
        RouteError,
        _check_layers,
        router_options,
    )

    board = pcbnew.LoadBoard(str(_SCRIPT.with_name("oparroy-ci.kicad_pcb")))
    for track in board.GetTracks():
        track.SetLocked(True)  # noqa: FBT003
    dsn = tmp_path / "planes.dsn"
    assert pcbnew.ExportSpecctraDSN(board, str(dsn))
    original = dsn.read_text()
    policy = ConservativeRouting(outer_only=True)
    policy.apply(dsn)
    updated = dsn.read_text()
    for layer in ("In1.Cu", "In2.Cu"):
        assert f"(layer {layer}\n      (type power)" in updated
    assert "(plane 3V3 (polygon F.Cu " not in updated
    assert updated.split("  (wiring\n")[1] == original.split("  (wiring\n")[1]
    options = router_options(1, outer_only=True)
    assert "--router.fanout.enabled=false" in options
    assert "--router.autorouter.via_in_pad=false" in options
    _check_layers(board, policy)
    track = next(t for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA))
    track.SetLayer(pcbnew.In1_Cu)
    with pytest.raises(RouteError, match="inner-layer tracks"):
        _check_layers(board, policy)
    for before, reason in (
        ("(plane GND ", "In1.Cu"),
        ("(plane 3V3 (polygon F.Cu ", "tab pour"),
    ):
        changed = original.replace(before, "(plane UNKNOWN ")
        dsn.write_text(changed)
        with pytest.raises(RouteError, match=reason):
            ConservativeRouting(outer_only=True).apply(dsn)
        assert dsn.read_text() == changed


def test_score_rejects_via_in_smd_land() -> None:
    import pcbnew  # noqa: PLC0415 — dev-shell only

    from boards.ci.score import via_land_conflicts  # noqa: PLC0415

    board = pcbnew.LoadBoard(str(_SCRIPT.with_name("oparroy-ci.kicad_pcb")))
    pad = next(p for p in board.GetPads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD)
    via = pcbnew.PCB_VIA(board)
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetNetCode(pad.GetNetCode())
    via.SetPosition(pcbnew.VECTOR2I(-1000000, -1000000))
    board.Add(via)
    before = via_land_conflicts(board)
    via.SetPosition(pad.GetPosition())
    assert len(via_land_conflicts(board)) > len(before)


def test_plane_checks_use_filled_copper_between_usb_endpoints() -> None:
    """Keep zone outlines fixed while removing copper only from the fills."""
    import json  # noqa: PLC0415

    import pcbnew  # noqa: PLC0415 — dev-shell only

    from boards.ci.score import plane_checks  # noqa: PLC0415
    from design.ci_layout import ci_rules  # noqa: PLC0415

    board = pcbnew.LoadBoard(str(_SCRIPT.with_name("oparroy-ci.kicad_pcb")))
    rules = ci_rules(json.loads(_SCRIPT.with_name("placement-map.json").read_text()))
    ground = next(
        z for z in board.Zones() if z.GetNetname() == "GND" and not z.GetIsRuleArea()
    )
    for zone in board.Zones():
        if not zone.GetIsRuleArea():
            zone.SetFilledPolysList(zone.GetLayer(), zone.Outline())
    areas, issues = plane_checks(board, rules)
    assert issues == []
    assert areas["uninterrupted ground return"] >= rules.copper_zones[0].min_area_mm2

    # A narrow slot through the middle of one run leaves its ends covered.
    run = max(
        (t for t in board.GetTracks() if t.GetNetname() == "USB_DP"),
        key=lambda t: t.GetLength(),
    )
    a, b = run.GetStart(), run.GetEnd()
    x, y = (a.x + b.x) // 2, (a.y + b.y) // 2
    slot = pcbnew.SHAPE_POLY_SET()
    slot.NewOutline()
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        slot.Append(x + dx * pcbnew.FromMM(0.1), y + dy * pcbnew.FromMM(0.1))
    fill = pcbnew.SHAPE_POLY_SET()
    fill.BooleanSubtract(ground.Outline(), slot)
    assert fill.Contains(a)
    assert fill.Contains(b)
    ground.SetFilledPolysList(pcbnew.In1_Cu, fill)
    _, issues = plane_checks(board, rules)
    assert any(issue.startswith("USB_DP from") for issue in issues)

    ground.SetFilledPolysList(pcbnew.In1_Cu, slot)
    _, issues = plane_checks(board, rules)
    assert any(issue.startswith("uninterrupted ground return:") for issue in issues)
