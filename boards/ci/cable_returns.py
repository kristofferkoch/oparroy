"""Pair X035 cable transitions through connected B.Cu sections."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import TYPE_CHECKING, cast

import pcbnew

from boards.ci import plane_impedance as model

if TYPE_CHECKING:
    from boards.ci.emc import ReturnReport

_LAYERS = 4
_EDGE_TOLERANCE_MM = 0.1
_VALUES = {"100n": 1e-7, "1u": 1e-6, "22u": 22e-6}


def _bypasses(board: pcbnew.BOARD) -> list[model.Bypass]:
    caps = []
    for fp in board.GetFootprints():
        value = _VALUES.get(fp.GetValue())
        if not value or fp.IsDNP() or not fp.GetReference().startswith("C"):
            continue
        pads = list(fp.Pads())
        if sorted(p.GetNetname() for p in pads) != ["3V3", "GND"]:
            continue
        a, b = (pcbnew.ToMM(p.GetPosition()) for p in pads)
        center = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        caps.append(model.Bypass(center, value))
    return sorted(caps, key=lambda c: c.center)


def _sections(
    board: pcbnew.BOARD, nets: set[str]
) -> list[tuple[str, list[pcbnew.SHAPE]]]:
    tracks = defaultdict(list)
    for track in board.GetTracks():
        if (
            track.GetNetname() in nets
            and track.GetLayer() == pcbnew.B_Cu
            and not isinstance(track, pcbnew.PCB_VIA)
        ):
            tracks[track.GetNetname()].append(track.GetEffectiveShape())
    sections = []
    for net, shapes in tracks.items():
        while shapes:
            section = [shapes.pop()]
            for shape in section:
                for other in shapes.copy():
                    if shape.Collide(other, 0):
                        section.append(other)
                        shapes.remove(other)
            sections.append((net, section))
    return sections


def _pairs(
    board: pcbnew.BOARD, report: ReturnReport, ports: list[model.Point]
) -> list[tuple[int, int]]:
    blocked = set(report["incomplete"]) | {
        str(t["net"]) for t in report["plane_crossings"] + report["stitched_bridges"]
    }
    nets = set(report["nets"]) - blocked
    sections = _sections(board, nets)
    lookup = {(v["net"], ports[i]): i for i, v in enumerate(report["transfers"])}
    members = defaultdict(list)
    for via in board.GetTracks():
        if not isinstance(via, pcbnew.PCB_VIA) or via.GetNetname() not in nets:
            continue
        key = via.GetNetname(), pcbnew.ToMM(via.GetPosition())
        if key not in lookup:
            continue
        hits = [
            i
            for i, (net, shapes) in enumerate(sections)
            if net == key[0]
            and any(
                s.Collide(via.GetPosition(), via.GetWidth(pcbnew.B_Cu) // 2)
                for s in shapes
            )
        ]
        if len(hits) == 1:
            members[hits[0]].append(lookup[key])
    return sorted(
        pair
        for group in members.values()
        for pair in combinations(sorted(set(group)), 2)
    )


def evaluate(
    board: pcbnew.BOARD,
    report: ReturnReport,
    limit: float | None,
    *,
    sweep: bool = False,
) -> None:
    """Keep raw flags. Only an explicit impedance budget changes the gate."""
    box = board.GetBoardEdgesBoundingBox()
    edges = (box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom())
    expected = (0, 0, model.WIDTH_MM, model.HEIGHT_MM)
    if board.GetCopperLayerCount() != _LAYERS or any(
        abs(pcbnew.ToMM(a) - b) > _EDGE_TOLERANCE_MM
        for a, b in zip(edges, expected, strict=True)
    ):
        raise ValueError("expected four-layer X035 outline at origin")
    transfers = report["transfers"]
    ports = []
    for transfer in transfers:
        x, y = cast("list[float]", transfer["position_mm"])
        ports.append((x, y))
    pairs = _pairs(board, report, ports)
    caps = _bypasses(board)
    frequencies = tuple(range(10, 701, 10)) if sweep else model.FREQUENCIES_MHZ
    values = model.impedances(ports, caps, pairs, frequencies=frequencies)
    rows = []
    covered = set()
    failed = 0
    for (a, b), samples in zip(pairs, values, strict=True):
        covered.update((a, b))
        peak = max(samples)
        over = limit is not None and peak > limit
        failed += int(over)
        rows.append(
            {
                "net": transfers[a]["net"],
                "transfer_indices": [a, b],
                "ohm": samples,
                "peak_ohm": peak,
                "over_limit": over if limit is not None else None,
            }
        )
    unscored = sorted(set(range(len(ports))) - covered)
    report["plane_model"] = {
        "frequencies_mhz": frequencies,
        "esl_nh": model.ESL_NH,
        "esr_ohm": model.ESR_OHM,
        "core_mm": model.CORE_MM,
        "epsilon_r": model.EPSILON_R,
        "bypasses": len(caps),
        "pairs": rows,
        "unscored_indices": unscored,
        "limit_ohm": limit,
        "distance_flags": sum(bool(t["too_far"]) for t in transfers),
    }
    if limit is not None:
        report["violations"] = len(report["plane_crossings"]) + failed + len(unscored)
