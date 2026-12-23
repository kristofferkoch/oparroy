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
_FIXED = "bf8597978aa34399da2f46b0d230bae46708cb607fa8f65df3c25577d474ca1c"
_SIGNALS = "0f8610a5fb348c307203abe36a51030f0ead8ef15ae5c9b3a8e4703d27db3a07"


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
    if geometry(path) != _FIXED:
        raise ValueError("X035 fixed geometry changed, review the routing snapshot")
    data = routes.read_bytes()
    if hashlib.sha256(data).hexdigest() != _SIGNALS:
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
