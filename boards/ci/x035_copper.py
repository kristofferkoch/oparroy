"""Replay the selected X035 signal routes after rebuilding the fixed copper."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pcbnew

from boards.ci.replay import add_copper
from boards.ci.stitch import stitch
from oparroy.dsl import parse_board

ROUTES = Path(__file__).with_name("candidates") / "x035-route.txt"
_FIXED = "5814d868acc6ee09db1a019f77bfa29c99d7f89902c2ee438b62ea3987247e01"
_SIGNALS = "f9c2b425460712494c5a2d714a864d7b3427315707669844ddd8f2975e4d2d01"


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


def complete(path: Path, routes: Path = ROUTES, *, outer_ground: bool = True) -> None:
    """Apply the saved copper only to its original placement and refill all planes."""
    if geometry(path) != _FIXED:
        raise ValueError("X035 fixed geometry changed, review the routing snapshot")
    data = routes.read_bytes()
    if hashlib.sha256(data).hexdigest() != _SIGNALS:
        raise ValueError("X035 signal snapshot changed or incomplete")
    board = pcbnew.LoadBoard(str(path))
    _apply(board, data)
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


def _apply(board: pcbnew.BOARD, data: bytes) -> None:
    net = None
    for index, line in enumerate(data.decode().splitlines()):
        if line.startswith("@ "):
            net = board.FindNet(line[2:])
            if not net:
                raise ValueError(f"missing signal {line[2:]}")
        elif net is not None:
            uid = uuid.uuid5(uuid.NAMESPACE_URL, f"oparroy/x035/{index}/{line}")
            add_copper(board, net, f"{line} {uid}")
