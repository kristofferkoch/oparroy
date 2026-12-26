"""Solve the protected X035 board's steady thermal response to one watt at U30."""

from __future__ import annotations

import math
from dataclasses import dataclass
from importlib import import_module
from typing import TYPE_CHECKING

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve

if TYPE_CHECKING:
    import pcbnew

type Point = tuple[float, float]
type Grid = np.ndarray
_SCALE = 20
_CU = 385
_WIDTH, _HEIGHT = 240, 180
_LAYERS = 4
_BALANCE = 1e-6


@dataclass(frozen=True)
class Cooling:
    """Surface loss per face, barrel plating, FR4 conductivity and local grid pitch."""

    h_w_m2k: int = 10
    plating_um: int = 20
    fr4_w_mk: float = 0.30
    pixels: int = 2
    tab_only: bool = False


@dataclass
class Geometry:
    """Copper masks in layer order, via drills and regulator pad rectangles."""

    masks: list[Grid]
    vias: list[tuple[float, float, float]]
    pads: list[tuple[Point, Point]]


def _mask(board: pcbnew.BOARD, layer: int) -> Grid:
    import pcbnew  # noqa: PLC0415

    cairo = import_module("cairo")  # Optional uv thermal group.
    poly = pcbnew.SHAPE_POLY_SET()
    board.ConvertBrdLayerToPolygonalContours(layer, poly)
    surface = cairo.ImageSurface(cairo.FORMAT_A8, _WIDTH * _SCALE, _HEIGHT * _SCALE)
    ctx = cairo.Context(surface)
    ctx.scale(_SCALE / 1e6, _SCALE / 1e6)
    ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    for i in range(poly.OutlineCount()):
        for chain in [poly.COutline(i)] + [
            poly.CHole(i, j) for j in range(poly.HoleCount(i))
        ]:
            for k in range(chain.PointCount()):
                pt = chain.CPoint(k)
                ctx.line_to(pt.x, pt.y)
            ctx.close_path()
        ctx.fill()
    surface.flush()
    return (
        np.asarray(surface.get_data())
        .reshape((_HEIGHT * _SCALE, _WIDTH * _SCALE))
        .copy()
    )


def extract(board: pcbnew.BOARD, regulator: pcbnew.FOOTPRINT) -> Geometry:
    """Rasterize saved copper and check the nominal four-layer SOT-223 geometry."""
    import pcbnew  # noqa: PLC0415

    box = board.GetBoardEdgesBoundingBox()
    if board.GetCopperLayerCount() != _LAYERS or any(
        abs(a - pcbnew.FromMM(b)) > pcbnew.FromMM(0.1)
        for a, b in zip(
            (box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom()),
            (0, 0, _WIDTH, _HEIGHT),
            strict=True,
        )
    ):
        raise ValueError("expected X035 four-layer outline at origin")
    for layer, net in ((pcbnew.In1_Cu, "GND"), (pcbnew.In2_Cu, "3V3")):
        if not any(
            z.IsOnLayer(layer)
            and z.GetNetname() == net
            and z.GetFilledPolysList(layer).Area()
            for z in board.Zones()
        ):
            raise ValueError("missing saved plane fill")
    pads = sorted(regulator.Pads(), key=lambda p: (p.GetNumber(), p.GetSize().y))
    if (
        regulator.GetLayer() != pcbnew.F_Cu
        or [(p.GetNumber(), p.GetNetname(), pcbnew.ToMM(p.GetSize())) for p in pads]
        != [
            ("1", "GND", (2.0, 1.5)),
            ("2", "3V3", (2.0, 1.5)),
            ("2", "3V3", (2.0, 3.8)),
            ("3", "FUSED_5V", (2.0, 1.5)),
        ]
        or any(p.GetOrientationDegrees() % 180 for p in pads)
    ):
        raise ValueError("review U30 pad heat split")
    vias = []
    for v in board.GetTracks():
        if isinstance(v, pcbnew.PCB_VIA):
            if v.GetViaType() != pcbnew.VIATYPE_THROUGH:
                raise ValueError("thermal model requires through vias")
            u, w = pcbnew.ToMM(v.GetPosition())
            vias.append((u, w, pcbnew.ToMM(v.GetDrillValue())))
    return Geometry(
        [
            _mask(board, layer)
            for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)
        ],
        vias,
        [(pcbnew.ToMM(p.GetPosition()), pcbnew.ToMM(p.GetSize())) for p in pads],
    )


def _axis(length: int, center: float, fine: int) -> Grid:
    origin = round(center * _SCALE)
    edges = [origin]
    for sign in (-1, 1):
        pos = origin
        while 0 < pos < length * _SCALE:
            distance = abs(pos / _SCALE - center)
            step = next(
                step
                for limit, step in (
                    (7, fine),
                    (13, max(5, fine * 2)),
                    (25, 12),
                    (45, 24),
                    (math.inf, 52),
                )
                if distance < limit
            )
            pos = min(length * _SCALE, max(0, pos + sign * step))
            edges.append(pos)
    return np.array(sorted(edges))


def _lateral(mask: Grid, y: Grid, x: Grid, stack: tuple[int, int], fr: float) -> Grid:
    # Parallel across width, harmonic along the heat flow within each cell.
    base, thick = stack
    fill = np.add.reduceat(mask, y[:-1], axis=0) / np.diff(y)[:, None]
    k = 1e-6 * (base * fr + thick * (fr + (_CU - fr) * fill))
    z = 0.5 * np.add.reduceat(1 / k, x[:-1], axis=1) / np.diff(y)[:, None]
    return 1 / (z[:, :-1] + z[:, 1:])


def _coverage(edges: Grid, center: float, size: float) -> Grid:
    return np.maximum(
        0,
        np.minimum(edges[1:] / _SCALE, center + size / 2)
        - np.maximum(edges[:-1] / _SCALE, center - size / 2),
    )


@dataclass
class Response:
    """Temperatures per watt at U30, also used for reciprocal heating."""

    x: Grid
    y: Grid
    rise: Grid
    board_k_w: float

    def at(self, point: Point) -> float:
        """Interpolate as a constant within a control volume."""
        x, y = point
        return float(
            self.rise[
                0,
                np.searchsorted(self.y, y, side="right") - 1,
                np.searchsorted(self.x, x, side="right") - 1,
            ]
        )


def solve(geo: Geometry, cooling: Cooling) -> Response:
    """Apply one watt, with convection and radiation on both board faces."""
    if cooling.pixels < 1 or cooling.h_w_m2k <= 0:
        raise ValueError("positive mesh pitch and cooling required")
    x0, y0 = geo.pads[2][0]
    x = _axis(_WIDTH, x0, cooling.pixels)
    y = _axis(_HEIGHT, y0, cooling.pixels)
    nx, ny = len(x) - 1, len(y) - 1
    area = np.diff(x)[None, :] * np.diff(y)[:, None] * (0.001 / _SCALE) ** 2
    nodes = np.arange(4 * nx * ny).reshape(4, ny, nx)
    src, dst, weights = [], [], []

    def connect(i: Grid, j: Grid, g: Grid) -> None:
        src.append(i.ravel())
        dst.append(j.ravel())
        weights.append(g.ravel())

    for idx, (mask, thick, base) in enumerate(
        zip(geo.masks, [35, 15, 15, 35], [105, 635, 635, 105], strict=True)
    ):
        r = mask.astype(np.float32) / 255
        layer = nodes[idx]
        connect(
            layer[:, :-1],
            layer[:, 1:],
            _lateral(r, y, x, (base, thick), cooling.fr4_w_mk),
        )
        connect(
            layer[:-1],
            layer[1:],
            _lateral(r.T, x, y, (base, thick), cooling.fr4_w_mk).T,
        )
    barrel = np.zeros_like(area)
    plating = cooling.plating_um
    for u, v, d in geo.vias:
        for angle in np.arange(12) * np.pi / 6:
            row = (
                np.searchsorted(
                    y, (v + (0.5 * d + 0.01) * math.sin(angle)) * _SCALE, side="right"
                )
                - 1
            )
            col = (
                np.searchsorted(
                    x, (u + (0.5 * d + 0.01) * math.cos(angle)) * _SCALE, side="right"
                )
                - 1
            )
            barrel[row, col] += math.pi * (d + plating * 0.001) * plating * 1e-9 / 12
    for idx, gap in enumerate([0.21, 1.06, 0.21]):
        connect(
            nodes[idx],
            nodes[idx + 1],
            (cooling.fr4_w_mk * area + _CU * barrel) / (gap * 0.001),
        )
    matrix = coo_matrix(
        (-np.concatenate(weights), (np.concatenate(src), np.concatenate(dst))),
        shape=(nodes.size, nodes.size),
    ).tocsr()
    matrix += matrix.T
    sink = np.zeros_like(nodes, float)
    sink[[0, -1]] = cooling.h_w_m2k * area
    matrix += diags(sink.ravel() - np.asarray(matrix.sum(axis=1)).ravel())
    q = np.zeros(nodes.size)
    split = [0, 0, 1, 0] if cooling.tab_only else [0.04, 0.07, 0.85, 0.04]
    for ((u, v), (width, height)), frac in zip(geo.pads, split, strict=True):
        coverage = _coverage(y, v, height)[:, None] * _coverage(x, u, width)[None, :]
        q[nodes[0]] += frac * coverage / coverage.sum()
    temp = spsolve(matrix, q, permc_spec="MMD_AT_PLUS_A")
    if not np.isfinite(temp).all() or abs(temp @ sink.ravel() - 1) > _BALANCE:
        raise ValueError("thermal solve failed energy balance")
    return Response(x / _SCALE, y / _SCALE, temp.reshape(nodes.shape), float(temp @ q))
