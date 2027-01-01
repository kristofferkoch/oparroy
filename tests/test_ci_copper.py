"""Challenge TVS routing and throat clearance on KiCad's filled copper."""

from __future__ import annotations

import gc
import runpy
import sys
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.copper import copper_issues, outer_lobes, stitching_issues  # noqa: E402

pytestmark = pytest.mark.heavy

_SOURCE = Path(__file__).parents[1] / "boards/ci/oparroy-ci.kicad_pcb"
_MM = pcbnew.FromMM


@pytest.fixture(scope="module")
def filled(tmp_path_factory: pytest.TempPathFactory) -> Path:
    board = pcbnew.LoadBoard(str(_SOURCE))
    assert pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    assert not copper_issues(board)
    output = tmp_path_factory.mktemp("planes") / _SOURCE.name
    assert pcbnew.SaveBoard(str(output), board, aSkipSettings=True)
    return output


def test_tap_before_clamp(filled: Path) -> None:
    board = pcbnew.LoadBoard(str(filled))
    # A T-junction mid-trace leaves the original J1 → D2 trace intact.
    branch = pcbnew.PCB_TRACK(board)
    branch.SetLayer(pcbnew.F_Cu)
    branch.SetNet(board.FindNet("SEG0_B"))
    branch.SetWidth(_MM(0.2))
    branch.SetStart(pcbnew.VECTOR2I(_MM(14.7556), _MM(81.5342)))
    branch.SetEnd(pcbnew.VECTOR2I(_MM(15.8122), _MM(82.5908)))
    board.Add(branch)
    assert any("J1 → D2" in issue for issue in copper_issues(board))


def test_missing_post_clamp_route(filled: Path) -> None:
    board = pcbnew.LoadBoard(str(filled))
    for track in board.GetTracks():
        if track.GetNetname() == "CABLE_B" and track.GetStart().y > _MM(35):
            track.SetLayer(pcbnew.B_Cu)
    assert any("R99" in issue for issue in copper_issues(board))


def test_nearby_via_does_not_prove_tvs_ground(filled: Path) -> None:
    board = pcbnew.LoadBoard(str(filled))
    pad = board.FindFootprintByReference("D3").FindPadByNumber("2")
    for track in board.GetTracks():
        if track.GetNetname() == "GND" and track.HitTest(pad.GetPosition()):
            track.SetLayer(pcbnew.B_Cu)
    assert any("D3 needs a direct" in issue for issue in copper_issues(board))


def _bridge(width: float) -> pcbnew.SHAPE_POLY_SET:
    # Two 5 mm squares joined by a narrow bridge within a single polygon.
    fill = pcbnew.SHAPE_POLY_SET()
    fill.NewOutline()
    lo, hi = 3.5 - width / 2, 3.5 + width / 2
    for x, y in (
        (1, 1),
        (6, 1),
        (6, lo),
        (8, lo),
        (8, 1),
        (13, 1),
        (13, 6),
        (8, 6),
        (8, hi),
        (6, hi),
        (6, 6),
        (1, 6),
    ):
        fill.Append(_MM(x), _MM(y))
    return fill


def test_inner_plane_neck(filled: Path) -> None:
    board = pcbnew.LoadBoard(str(filled))
    zone = next(z for z in board.Zones() if z.GetZoneName() == "board-3v3")
    zone.SetFilledPolysList(pcbnew.In2_Cu, _bridge(0.6))
    assert not copper_issues(board)
    zone.SetFilledPolysList(pcbnew.In2_Cu, _bridge(0.4))
    assert any("In2.Cu 3V3" in issue for issue in copper_issues(board))


def test_outer_neck_requires_local_stitches(filled: Path) -> None:
    board = pcbnew.LoadBoard(str(filled))
    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.B_Cu)
    zone.SetNet(board.FindNet("GND"))
    board.Add(zone)
    zone.SetFilledPolysList(pcbnew.B_Cu, _bridge(0.2))
    for index, x in enumerate((3, 10)):
        via = pcbnew.PCB_VIA(board)
        via.SetNet(board.FindNet("GND"))
        via.SetPosition(pcbnew.VECTOR2I_MM(x, 3))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        board.Add(via)
        if index == 0:
            [(layer, lobe)] = outer_lobes(board)
            assert layer == pcbnew.B_Cu
            assert lobe.Contains(pcbnew.VECTOR2I_MM(10, 3))
            assert any("B.Cu GND" in issue for issue in copper_issues(board))
    assert not outer_lobes(board)
    assert not copper_issues(board)


def _detach_track(board: pcbnew.BOARD, track: pcbnew.PCB_TRACK) -> None:
    # RemoveNative avoids Remove's thisown=1 capsule drain:
    # https://github.com/swig/swig/issues/3600
    board.RemoveNative(track)


@pytest.mark.parametrize("net", ["3V3", "GND"])
def test_stitching_capacitor_needs_both_escapes(filled: Path, net: str) -> None:
    board = pcbnew.LoadBoard(str(filled))
    refs = ("C99",)
    assert not stitching_issues(board, refs)
    cap = board.FindFootprintByReference("C99")
    pad = next(pad for pad in cap.Pads() if pad.GetNetname() == net)
    track = next(
        item
        for item in board.GetTracks()
        if item.GetNetname() == net and item.GetStart() == pad.GetPosition()
    )
    _detach_track(board, track)
    assert stitching_issues(board, refs) == [
        f"C99.{pad.GetNumber()} needs a direct ≤1.5 mm escape to {net}"
    ]


def test_remove_borrowed_items_preserves_swig_capsule(tmp_path: Path) -> None:
    # KiCad's Remove sets thisown=1 on borrowed wrappers without INCREFing the
    # SWIG type capsule; dealloc then DECREFs it and tears down SWIG mid-run.
    # https://github.com/swig/swig/issues/3600
    # Assert the refcount after every cycle before any further SWIG call so a
    # regression fails cleanly instead of segfaulting on LoadBoard or exit GC.
    board = pcbnew.LoadBoard(str(_SOURCE))
    capsule = sys.modules["swig_runtime_data5"].__dict__["type_pointer_capsule"]
    del board
    gc.collect()
    baseline = sys.getrefcount(capsule)
    for cycle in range(8):
        board = pcbnew.LoadBoard(str(_SOURCE))
        track = next(t for t in board.GetTracks() if t.GetNetname() == "GND")
        _detach_track(board, track)
        del track, board
        gc.collect()
        delta = sys.getrefcount(capsule) - baseline
        assert delta == 0, f"track cycle {cycle}: capsule refcount delta {delta}"

    strip = runpy.run_path(str(_SOURCE.with_name("grid-layout.py")))[
        "_strip_critical_routes"
    ]
    for cycle in range(2):
        stripped = tmp_path / f"stripped-{cycle}.kicad_pcb"
        assert strip(_SOURCE, stripped)
        gc.collect()
        delta = sys.getrefcount(capsule) - baseline
        assert delta == 0, f"strip cycle {cycle}: capsule refcount delta {delta}"

    loaded = pcbnew.LoadBoard(str(_SOURCE))
    assert isinstance(loaded, pcbnew.BOARD)
    assert list(loaded.GetTracks())
    assert list(loaded.Zones())
