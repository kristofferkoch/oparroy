"""Add outer GND pours and sparse ground stitching to a routed CI candidate."""

from __future__ import annotations

import argparse
import uuid
from collections.abc import Iterator
from pathlib import Path

import pcbnew

_MM = pcbnew.FromMM
_PITCH = 12
_INSET = 2
_KEEPOUT = _MM(0.8)


def _id(name: str) -> pcbnew.KIID:
    key = f"https://oparroy.koch.no/ci/stitch/{name}"
    return pcbnew.KIID(str(uuid.uuid5(uuid.NAMESPACE_URL, key)))


def _locations(board: pcbnew.BOARD) -> Iterator[pcbnew.VECTOR2I]:
    # A conservative box test rejects even same-net pads, existing holes
    # and traces on either face. Leave room for a 3V3 antipad below B.Cu.
    obstacles = [
        item.GetBoundingBox()
        for item in (*board.GetTracks(), *board.GetPads(), *board.Zones())
        if not isinstance(item, pcbnew.ZONE)
        or item.GetIsRuleArea()
        or item.IsOnLayer(pcbnew.F_Cu)
    ]
    for box in obstacles:
        box.Inflate(_KEEPOUT)
    plane = next(
        zone for zone in board.Zones() if zone.GetZoneName() == "ground-return"
    )
    bounds = plane.GetBoundingBox()
    left, top = pcbnew.ToMM(bounds.GetOrigin())
    right, bottom = pcbnew.ToMM(bounds.GetEnd())
    xs = [
        *range(round(left) + _INSET, int(right) - _INSET, _PITCH),
        round(right) - _INSET,
    ]
    ys = [
        *range(round(top) + _INSET, int(bottom) - _INSET, _PITCH),
        round(bottom) - _INSET,
    ]
    for x in xs:
        for y in ys:
            point = pcbnew.VECTOR2I_MM(x, y)
            if not any(box.Contains(point) for box in obstacles):
                yield point


def stitch(board: pcbnew.BOARD) -> int:
    """Keep the existing regulator tab above GND and remove unconnected islands."""
    zones = {zone.GetZoneName(): zone for zone in board.Zones()}
    if any(name.startswith("outer-ground-") for name in zones):
        raise ValueError("outer ground already present")
    positions = list(_locations(board))
    zones["regulator-thermal-tab"].SetAssignedPriority(1)
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetZoneName("outer-ground-" + board.GetLayerName(layer))
        zone.SetUuid(_id(zone.GetZoneName()))
        zone.SetNet(board.FindNet("GND"))
        zone.SetLocalClearance(_MM(0.45))
        zone.SetMinThickness(_MM(0.2))
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        box = zones["ground-return"].GetBoundingBox()
        for x, y in (
            (box.GetLeft(), box.GetTop()),
            (box.GetRight(), box.GetTop()),
            (box.GetRight(), box.GetBottom()),
            (box.GetLeft(), box.GetBottom()),
        ):
            zone.AppendCorner(pcbnew.VECTOR2I(x, y), -1)
        board.Add(zone)
    for point in positions:
        via = pcbnew.PCB_VIA(board)
        via.SetUuid(_id(f"{point.x}/{point.y}"))
        via.SetPosition(point)
        via.SetWidth(_MM(0.6))
        via.SetDrill(_MM(0.3))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetNet(board.FindNet("GND"))
        board.Add(via)
    return len(positions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    candidate = pcbnew.LoadBoard(str(args.source))
    stitch(candidate)
    if not pcbnew.SaveBoard(str(args.output), candidate, aSkipSettings=True):
        parser.error("could not save candidate")
