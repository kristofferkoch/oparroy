"""Estimate where signal returns can transfer between GND and 3V3."""

from __future__ import annotations

import math
from collections import defaultdict

import pcbnew

_OUTER = (pcbnew.F_Cu, pcbnew.B_Cu)
type _Point = tuple[float, float]


def _transitions(board: pcbnew.BOARD, nets: set[str]) -> list[tuple[str, _Point]]:
    tracks: dict[tuple[str, int], list[pcbnew.PCB_TRACK]] = defaultdict(list)
    vias = []
    for item in board.GetTracks():
        net = item.GetNetname()
        if not net or net not in nets:
            continue
        if isinstance(item, pcbnew.PCB_VIA):
            vias.append(item)
        elif item.GetLayer() in _OUTER:
            tracks[net, item.GetLayer()].append(item)

    # Test the annulus against same-net copper on each side, including
    # mid-segment contacts. BuildConnectivity can reassign shorted tracks.
    transitions = []
    for via in vias:
        net = via.GetNetname()
        position = via.GetPosition()
        if all(
            via.IsOnLayer(layer)
            and any(
                track.HitTest(position, via.GetWidth(layer) // 2)
                for track in tracks[net, layer]
            )
            for layer in _OUTER
        ):
            transitions.append((net, pcbnew.ToMM(position)))
    return sorted(transitions)


def transfer_distances(
    board: pcbnew.BOARD, nets: set[str], capacitors: set[str]
) -> list[dict[str, object]]:
    """Find the nearest eligible bypass for each F.Cu to B.Cu transition.

    The caller identifies bypasses by reference. Verify their pad nets and
    minimize the distance to the farther pad center. This geometry estimates
    proximity only. Plane connections and impedance require separate checks.
    """
    candidates = {}
    for footprint in board.GetFootprints():
        ref = footprint.GetReference()
        if ref not in capacitors:
            continue
        pads = list(footprint.Pads())
        if sorted(pad.GetNetname() for pad in pads) == ["3V3", "GND"]:
            candidates[ref] = [pcbnew.ToMM(pad.GetPosition()) for pad in pads]

    results: list[dict[str, object]] = []
    for net, position in _transitions(board, nets):
        distance, bypass = min(
            (
                (max(math.dist(position, pad) for pad in pads), ref)
                for ref, pads in candidates.items()
            ),
            default=(None, None),
        )
        results.append(
            {
                "net": net,
                "position_mm": list(position),
                "distance_mm": distance,
                "bypass": bypass,
            }
        )
    return results
