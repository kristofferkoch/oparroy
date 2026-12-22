"""Rebuild the CI routing review candidate on the exact fixed-copper source."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import pcbnew

from boards.ci.stitch import stitch

_SOURCE = Path(__file__).with_name("oparroy-ci.kicad_pcb")
_ROUTE = _SOURCE.parent / "candidates/scan-route.txt"
_SOURCE_SHA = "88c06216ac13f8b8af8d3f5587914dc0b5f1f4499f7b968c0905b3ab74544f9d"
_ROUTE_SHA = "251ba3479563c9e29bcb103b075733ae2ea2c795223ca157591c8c2fc625f5ea"


def _add(board: pcbnew.BOARD, net: pcbnew.NETINFO_ITEM, line: str) -> None:
    fields = line.split()
    locked = fields[-1] == "locked"
    if locked:
        fields.pop()
    uid = fields.pop()
    kind = fields.pop(0)
    if kind == "V":
        size, drill, x, y = map(int, fields)
        item = pcbnew.PCB_VIA(board)
        item.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        item.SetPosition(pcbnew.VECTOR2I(x, y))
        item.SetWidth(size)
        item.SetDrill(drill)
    else:
        width, x, y, end_x, end_y = map(int, fields)
        item = pcbnew.PCB_TRACK(board)
        item.SetLayer({"F": pcbnew.F_Cu, "B": pcbnew.B_Cu}[kind])
        item.SetWidth(width)
        item.SetStart(pcbnew.VECTOR2I(x, y))
        item.SetEnd(pcbnew.VECTOR2I(end_x, end_y))
    item.SetNet(net)
    item.SetLocked(locked)
    item.SetUuid(pcbnew.KIID(uid))
    board.Add(item)


def replay(source: Path = _SOURCE, route: Path = _ROUTE) -> pcbnew.BOARD:
    """Restore extra tracks and vias in nm, then regenerate outer ground."""
    if hashlib.sha256(source.read_bytes()).hexdigest() != _SOURCE_SHA:
        raise ValueError("CI placement or fixed board changed, review routing first")
    data = route.read_bytes() + _ROUTE.with_name("other-route.txt").read_bytes()
    if hashlib.sha256(data).hexdigest() != _ROUTE_SHA:
        raise ValueError("routing snapshot changed or incomplete")
    board = pcbnew.LoadBoard(str(source))
    net = None
    for line in data.decode().splitlines():
        if line.startswith("@ "):
            net = board.FindNet(line[2:])
            if net is None:
                raise ValueError(f"missing net {line[2:]}")
        elif net is not None:
            _add(board, net, line)
        else:
            raise ValueError("missing routing net header")
    stitch(board)
    return board


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    if not pcbnew.SaveBoard(str(args.output), replay(), aSkipSettings=True):
        parser.error("could not save candidate")
