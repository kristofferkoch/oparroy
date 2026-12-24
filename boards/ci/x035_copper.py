"""Replay the selected X035 signal routes after rebuilding the fixed copper."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

import pcbnew

from boards.ci.cleanup import cleanup
from boards.ci.replay import add_copper
from boards.ci.stitch import stitch
from oparroy.dsl import parse_board

ROUTES = Path(__file__).with_name("candidates") / "x035-route.txt"
_FIXED = "cc3e21ed1dd41fbf31bdcbb90a7d3bbd52c4f669637316e0d7552105ae7225b6"
_SIGNALS = "d6d301aa69d95f60af342d65e1643b2c697ebf1397ccc7ec4a062d2b860b2ee6"


def geometry(path: Path) -> str:
    """Hash pad nets and fixed geometry independently of KiCad UUIDs."""
    board = parse_board(path.read_text())
    lines = [str(board.copper_layers), str(board.thickness_mm)]
    for group in (
        board.footprints,
        board.segments,
        board.arcs,
        board.vias,
        board.edges,
        board.zones,
    ):
        lines.extend(sorted(map(repr, group)))
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _counts(board: pcbnew.BOARD) -> dict[str, int | float]:
    tracks = list(board.GetTracks())
    traces = [t for t in tracks if not isinstance(t, pcbnew.PCB_VIA)]
    return {
        "vias": len(tracks) - len(traces),
        "segments": len(traces),
        "length_mm": round(sum(t.GetLength() for t in traces) / 1e6, 6),
    }


def complete(path: Path, routes: Path = ROUTES, *, outer_ground: bool = True) -> None:
    """Apply the saved copper only to its original placement and refill all planes."""
    replay(path, routes, _FIXED, _SIGNALS, outer_ground=outer_ground)


def replay(
    path: Path, routes: Path, fixed_hash: str, signal_hash: str, *, outer_ground: bool
) -> None:
    """Bind each signal snapshot to its reviewed pad map and fixed copper."""
    if geometry(path) != fixed_hash:
        raise ValueError("X035 fixed geometry changed, review the routing snapshot")
    data = routes.read_bytes()
    if hashlib.sha256(data).hexdigest() != signal_hash:
        raise ValueError("X035 signal snapshot changed or incomplete")
    board = pcbnew.LoadBoard(str(path))
    signals = _apply(board, data)
    before = _counts(board)
    edits = cleanup(board, signals)
    report = {"before": before, "after": _counts(board), "edits_by_net": edits}
    board.BuildConnectivity()
    if outer_ground:
        stitch(board)
    if not pcbnew.ZONE_FILLER(board).Fill(board.Zones()):
        raise ValueError("X035 zone fill failed")
    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    if connectivity.GetUnconnectedCount(False):  # noqa: FBT003 — include hidden nets
        raise ValueError("X035 replay left open connections")
    if not pcbnew.SaveBoard(str(path), board):
        raise OSError(path)
    path.with_suffix(".cleanup.json").write_text(json.dumps(report, indent=2) + "\n")


def _apply(board: pcbnew.BOARD, data: bytes) -> set[str]:
    signals = set()
    net = None
    for index, line in enumerate(data.decode().splitlines()):
        if line.startswith("@ "):
            net = board.FindNet(line[2:])
            if not net:
                raise ValueError(f"missing signal {line[2:]}")
        elif net is not None:
            uid = uuid.uuid5(uuid.NAMESPACE_URL, f"oparroy/x035/{index}/{line}")
            add_copper(board, net, f"{line} {uid}")
            signals.add(str(uid))
    return signals
