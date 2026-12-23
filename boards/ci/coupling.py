"""Screen long, closely spaced parallel tracks on the routed CI board.

The budgets are geometric review thresholds. They do not predict induced
voltage. Compare scan trunks, ADC SPI and QSPI against every neighbouring
net. Ignore vias, arcs, near-parallel runs and coupling between layers.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import combinations

import pcbnew

_CLOCKS = {"srclk", "commit", "T6/F8_sclk", "SUP/qspi_sclk"}
_WATCH = _CLOCKS | {
    "oe_n",
    "sdi",
    "sdo",
    "T6/F8_cs",
    "T6/F8_sdata",
    *(f"SUP/qspi_{pin}" for pin in ("ss", "sd0", "sd1", "sd2", "sd3")),
}
_MIN_OVERLAP = pcbnew.FromMM(25)
_CLOCK_GAP_UM = 300
_GAP_UM = 200
type _Axis = tuple[int, int, int]
type _Span = tuple[int, int]


@dataclass(frozen=True)
class _Run:
    net: str
    width: int
    offset: int
    start: int
    end: int


def _merge(spans: list[_Span]) -> Iterator[_Span]:
    # A branch, track reversal or arbitrary segment split must not reset
    # the length measured along a continuous trunk.
    spans.sort()
    start, end = spans[0]
    for low, high in spans[1:]:
        if low > end:
            yield start, end
            start, end = low, high
        else:
            end = max(end, high)
    yield start, end


def _runs(board: pcbnew.BOARD) -> dict[_Axis, list[_Run]]:
    lines: dict[tuple[_Axis, str, int, int], list[_Span]] = defaultdict(list)
    for track in board.GetTracks():
        if isinstance(track, (pcbnew.PCB_VIA, pcbnew.PCB_ARC)):
            continue
        a, b = sorted((pt.x, pt.y) for pt in (track.GetStart(), track.GetEnd()))
        if a == b:
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        scale = math.gcd(dx, dy)
        x, y = dx // scale, dy // scale
        # Dot and cross products give longitudinal and transverse
        # coordinates scaled by hypot(x,y). Keep exact integer line keys.
        axis = (track.GetLayer(), x, y)
        offset = x * a[1] - y * a[0]
        lines[axis, track.GetNetname(), track.GetWidth(), offset].append(
            (x * a[0] + y * a[1], x * b[0] + y * b[1])
        )
    runs: dict[_Axis, list[_Run]] = defaultdict(list)
    for (axis, net, width, offset), spans in lines.items():
        runs[axis].extend(_Run(net, width, offset, a, b) for a, b in _merge(spans))
    return runs


def coupling_issues(board: pcbnew.BOARD) -> list[str]:
    """Report at least 25 mm of overlap below the edge gap, rounded to µm."""
    issues = []
    for (layer, x, y), runs in _runs(board).items():
        norm = math.hypot(x, y)
        long_runs = sorted(
            (r for r in runs if r.end - r.start >= _MIN_OVERLAP * norm),
            key=lambda r: r.net,
        )
        for a, b in combinations(long_runs, 2):
            if a.net == b.net or (a.net not in _WATCH and b.net not in _WATCH):
                continue
            start = max(a.start, b.start)
            length = (min(a.end, b.end) - start) / norm
            gap = abs(a.offset - b.offset) / norm - (a.width + b.width) / 2
            limit = _CLOCK_GAP_UM if a.net in _CLOCKS and b.net in _CLOCKS else _GAP_UM
            if length >= _MIN_OVERLAP and round(gap / 1000) < limit:
                px = (x * start - y * a.offset) / (x * x + y * y)
                py = (y * start + x * a.offset) / (x * x + y * y)
                issues.append(
                    f"{board.GetLayerName(layer)} {a.net} near "
                    f"({px / 1e6:.3f}, {py / 1e6:.3f}) mm "
                    f"parallel to {b.net} for {length / 1e6:.3f} mm, "
                    f"edge gap {gap / 1e6:.4f} mm below {limit} µm"
                )
    return sorted(issues)
