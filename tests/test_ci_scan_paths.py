"""Recover unique planar pin paths, reject ambiguity, and rank adjacent clocks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import scan_paths  # noqa: E402
from boards.ci.scan_paths import (  # noqa: E402
    Distance,
    Node,
    Route,
    adjacent_clocks,
    measure,
)

F, B = pcbnew.F_Cu, pcbnew.B_Cu


def _at(x: int, y: int, face: int = F) -> Node:
    return pcbnew.FromMM(x), pcbnew.FromMM(y), face


def test_branch_mid_segment_via_and_pad_rounding() -> None:
    start, tap, branch, via = _at(0, 0), _at(1, 0), _at(2, 0), _at(3, 0)
    via_back, end = _at(3, 0, B), _at(3, 4, B)
    # The vertical line terminates as an open stub. The via leads to OUT.
    stub = _at(2, 2)
    paths = measure(
        "IN",
        {"IN": (1, 0, F), "TAP": tap, "OUT": end},
        [(via, start), (stub, branch), (end, via_back)],
        [(via, via_back)],
    )
    assert paths.paths == {"TAP": Distance(1), "OUT": Distance(3, 4, 1)}
    assert paths.paths["OUT"].length_mm == 3 + 4
    assert paths.junctions == [
        {"xy_nm": list(branch[:2]), "face": "F.Cu", "degree": 3, "length_mm": 2},
        {"xy_nm": list(stub[:2]), "face": "F.Cu", "degree": 1, "length_mm": 4},
    ]


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        ([(_at(1, 0, B), _at(2, 0, B))], "disconnected"),
        ([(_at(0, 0), _at(2, 1)), (_at(2, 1), _at(2, 0))], "loop"),
        ([(_at(1, 0), _at(2, 0))], "overlapping"),
        ([(_at(1, 1), _at(1, -1))], "crossing"),
        ([(_at(1, 0), _at(1, 0))], "zero-length"),
        ([((1, 0, F), _at(1, 1))], "ambiguous"),
    ],
)
def test_rejects_unmeasurable_tree(extra: list[tuple[Node, Node]], error: str) -> None:
    run = (_at(0, 0), _at(2, 0))
    with pytest.raises(ValueError, match=error):
        measure("IN", {"IN": run[0], "OUT": run[1]}, [run, *extra], [])


def test_disconnected_pad() -> None:
    with pytest.raises(ValueError, match="disconnected"):
        measure(
            "IN", {"IN": _at(0, 0), "OUT": _at(1, 0, B)}, [(_at(0, 0), _at(1, 0))], []
        )


@pytest.mark.parametrize("detour", [0, 20])
def test_lengthen_middle_clock_reverses_worst_adjacent_pair(detour: int) -> None:
    # Each tap takes a separate branch of the clock from the same source.
    source = _at(0, 0)
    clk = measure(
        "CPU.CLK",
        {
            "CPU.CLK": source,
            "A.C": _at(-10, 0),
            "B.C": _at(0, 5 + detour),
            "C.C": _at(13, 0),
        },
        [(source, _at(-10, 0)), (source, _at(0, 5 + detour)), (source, _at(13, 0))],
        [],
    )
    rows = adjacent_clocks(
        {
            "srclk": clk,
            "PLANE/chain_a": Route("A.Q", {"B.D": Distance(2)}, []),
            "PLANE/chain_b": Route("B.Q", {"C.D": Distance(3)}, []),
        }
    )
    assert [
        (r["launch_clock_pin"], r["capture_clock_pin"], r["capture_minus_launch_mm"])
        for r in rows
    ] == (
        [("A.C", "B.C", 15), ("B.C", "C.C", -12)]
        if detour
        else [("B.C", "C.C", 8), ("A.C", "B.C", -5)]
    )


@pytest.mark.heavy
@pytest.mark.usefixtures("kicad_libs")
def test_reads_real_sdi_pin_roles_and_track_from_board(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Isolate SDI on the checked-in board; replace only its route with
    # a straight synthetic segment between the two actual package pads.
    monkeypatch.setattr(scan_paths, "SCAN_NETS", {"sdi"})
    directory = Path(__file__).resolve().parents[1] / "boards" / "ci"
    board = pcbnew.LoadBoard(str(directory / "oparroy-ci.kicad_pcb"))
    mapping = json.loads((directory / "placement-map.json").read_text())
    for item in list(board.GetTracks()):
        if item.GetNetname() == "sdi":
            # RemoveNative avoids Remove's thisown=1 capsule drain:
            # https://github.com/swig/swig/issues/3600
            board.RemoveNative(item)
    pads = [p for p in board.GetPads() if p.GetNetname() == "sdi"]
    start, end = (p.GetPosition() for p in pads)
    track = pcbnew.PCB_TRACK(board)
    track.SetNet(board.FindNet("sdi"))
    track.SetStart(start)
    track.SetEnd(end)
    track.SetLayer(pcbnew.F_Cu)
    board.Add(track)
    route = scan_paths.scan_routes(board, mapping)["sdi"]
    assert route.driver == "U12.9"
    assert set(route.paths) == {"U28.31"}
    assert route.paths["U28.31"].front_mm == pytest.approx(
        pcbnew.ToMM(track.GetLength())
    )
    pads[0].SetNet(board.FindNet("sdo"))
    with pytest.raises(ValueError, match="sdi: unexpected or missing pads"):
        scan_paths.scan_routes(board, mapping)


@pytest.mark.parametrize("shape", ["arc", "inner", "via"])
def test_unsupported_track_geometry(shape: str) -> None:
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    if shape == "via":
        track = pcbnew.PCB_VIA(board)
        track.SetViaType(pcbnew.VIATYPE_BLIND)
        track.SetLayerPair(pcbnew.F_Cu, pcbnew.In1_Cu)
    elif shape == "arc":
        track = pcbnew.PCB_ARC(board)
    else:
        track = pcbnew.PCB_TRACK(board)
        track.SetLayer(pcbnew.In1_Cu)
    with pytest.raises(ValueError, match="unsupported"):
        scan_paths._copper([track])  # noqa: SLF001 — exercise KiCad dispatch


def test_signal_zone_invalidates_centerline_model() -> None:
    board = pcbnew.BOARD()
    net = pcbnew.NETINFO_ITEM(board, "srclk")
    board.Add(net)
    zone = pcbnew.ZONE(board)
    zone.SetNet(net)
    board.Add(zone)
    with pytest.raises(ValueError, match="srclk: unsupported signal zone"):
        scan_paths.scan_routes(board, {})


@pytest.mark.parametrize("duplicate", [False, True])
def test_ambiguous_pad_geometry(duplicate: bool) -> None:  # noqa: FBT001
    board = pcbnew.BOARD()
    net = pcbnew.NETINFO_ITEM(board, "sdi")
    board.Add(net)
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference("U1")
    board.Add(fp)
    for _ in range(2 if duplicate else 1):
        pad = pcbnew.PAD(fp)
        pad.SetNumber("1")
        pad.SetNet(net)
        if duplicate:
            layer_set = pcbnew.LSET()
            layer_set.AddLayer(pcbnew.F_Cu)
            pad.SetLayerSet(layer_set)
        fp.Add(pad)
    error = "duplicate pad" if duplicate else "unsupported pad layers"
    with pytest.raises(ValueError, match=error):
        scan_paths.scan_routes(board, {})
