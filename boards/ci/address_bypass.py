"""Check the X035 address buffer bypasses on the saved copper, including plane paths."""

from __future__ import annotations

import math
from collections import defaultdict
from heapq import heappop, heappush
from itertools import pairwise

import pcbnew

from boards.ci.copper import _plane

type Point = tuple[int, int]
type Graph = dict[Point, list[tuple[float, Point]]]
_MM = pcbnew.FromMM
_MAX_ESCAPE_MM = 2.0
_MAX_GROUND_MM = 7.1
_MAX_FEED_MM = 1.6


def _xy(pos: pcbnew.VECTOR2I) -> Point:
    return pos.x, pos.y


def _graph(board: pcbnew.BOARD, net: str, layer: int) -> tuple[Graph, set[Point]]:
    """Only credit explicit front copper at least 0.15 mm wide."""
    vias = set()
    graph = defaultdict(list)
    for t in board.GetTracks():
        if t.GetNetname() != net or not t.IsOnLayer(pcbnew.F_Cu):
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            if t.IsOnLayer(layer):
                vias.add(_xy(t.GetPosition()))
        elif t.GetWidth() >= _MM(0.15):
            a, b = _xy(t.GetStart()), _xy(t.GetEnd())
            graph[a].append((t.GetLength(), b))
            graph[b].append((t.GetLength(), a))
    return graph, vias


def _inside(graph: Graph, pad: pcbnew.PAD, net: str) -> set[Point]:
    if pad.GetNetname() != net or not pad.IsOnLayer(pcbnew.F_Cu):
        raise ValueError("wrong bypass net or layer")
    land = pad.GetEffectiveShape(pcbnew.F_Cu)
    return {p for p in graph if land.Collide(pcbnew.VECTOR2I(*p), 0)}


def _path(graph: Graph, start: set[Point], end: set[Point]) -> tuple[float, Point]:
    """Measure from endpoints inside the actual pad, excluding in-pad spreading."""
    open_nodes = sorted((0.0, p) for p in start)
    seen = set()
    while open_nodes:
        dist, point = heappop(open_nodes)
        if point in end:
            return pcbnew.ToMM(dist), point
        if point not in seen:
            seen.add(point)
            for length, nxt in graph[point]:
                heappush(open_nodes, (dist + length, nxt))
    raise ValueError("missing address bypass connection")


def _corridor(
    board: pcbnew.BOARD, fill: pcbnew.SHAPE_POLY_SET, layer: int, points: list[Point]
) -> float:
    """Require a continuous 0.4 mm strip on the saved plane along the whole path."""
    trace = pcbnew.PCB_TRACK(board)
    trace.SetLayer(layer)
    trace.SetWidth(_MM(0.4))
    distance = 0.0
    for a, b in pairwise(points):
        trace.SetStart(pcbnew.VECTOR2I(*a))
        trace.SetEnd(pcbnew.VECTOR2I(*b))
        shape = pcbnew.SHAPE_POLY_SET()
        trace.TransformShapeToPolygon(shape, layer, 0, _MM(0.001), pcbnew.ERROR_OUTSIDE)
        if not shape.OutlineCount():
            raise ValueError("empty bypass corridor")
        shape.BooleanSubtract(fill)
        if shape.OutlineCount():
            raise ValueError("address bypass crosses plane gap")
        distance += math.dist(a, b)
    return pcbnew.ToMM(distance)


def review(board: pcbnew.BOARD, refs: dict[str, str]) -> dict[str, float]:
    """Measure two local loops. Retain the centerline review separately."""
    lengths = {}
    for net, layer, driver, cap in (
        ("GND", pcbnew.In1_Cu, "2", "2"),
        ("3V3", pcbnew.In2_Cu, "5", "1"),
    ):
        graph, vias = _graph(board, net, layer)
        fill = _plane(board, layer, net)
        if fill.OutlineCount() != 1:
            raise ValueError("fragmented address plane")
        contacts = {p for p in vias if fill.Contains(pcbnew.VECTOR2I(*p))}
        for i in range(2):
            pads = []
            ends = []
            for key, pin in ((f"Zd_buf{i}", driver), (f"Zd_bypass{i}", cap)):
                ref = refs[key]
                pad = board.FindFootprintByReference(ref).FindPadByNumber(pin)
                pads.append(_inside(graph, pad, net))
                length, via = _path(graph, pads[-1], contacts)
                if length > _MAX_ESCAPE_MM:
                    raise ValueError(f"long escape at {ref}.{pin}")
                lengths[f"{ref}.{pin}"] = length
                ends.append(via)
            if net == "GND":
                if i == 0:
                    # Step around the 3V3 antipad field beneath the north buffer.
                    ends.insert(1, (_MM(120.71), _MM(103.55)))
                distance = _corridor(board, fill, layer, ends)
                if distance > _MAX_GROUND_MM:
                    raise ValueError("long ground path")
                lengths[f"ground_plane_{i}"] = distance
            else:
                distance = (
                    _path(graph, pads[0], pads[1])[0]
                    if i
                    else _corridor(board, fill, layer, ends)
                )
                if distance > _MAX_FEED_MM:
                    raise ValueError("long supply path")
                lengths["supply_front_1" if i else "supply_plane_0"] = distance
    return lengths
