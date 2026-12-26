"""X035 plane-pair impedance for opposite return currents at two transitions."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.fft import dctn

type Point = tuple[float, float]
type Matrix = np.ndarray
FREQUENCIES_MHZ = (70, 350)
ESL_NH = (0.5, 1.0, 2.0)
WIDTH_MM, HEIGHT_MM = 240, 180
CORE_MM = 1.06
EPSILON_R = 4.5
ESR_OHM = 0.04
_PASSIVITY_TOLERANCE = 1e-8
_PORT_MM = 0.35


@dataclass(frozen=True)
class Bypass:
    """Lumped shared-rail capacitor port with mounting parasitics."""

    center: Point
    farads: float


def _images(axis: Matrix, cells: int) -> tuple[Matrix, Matrix]:
    # Reflect the point source at each open boundary.
    return abs(axis[:, None] - axis), cells - abs(cells - axis[:, None] - axis)


def _plane(points: list[Point], mhz: int, pitch: float) -> Matrix:
    """Solve the open rectangular plane by a type-I cosine transform."""
    omega = 2 * math.pi * mhz * 1e6
    gap = CORE_MM * 1e-3
    mu = 4e-7 * math.pi
    # Copper skin impedance on two faces, FR4 loss tangent 0.02.
    sheet = 1j * omega * mu * gap + 2 * (1 + 1j) * math.sqrt(omega * mu * 1.72e-8 / 2)
    shunt = omega * 8.854e-12 * EPSILON_R / gap * (0.02 + 1j)
    width, height = WIDTH_MM / 1000, HEIGHT_MM / 1000
    nx, ny = round(WIDTH_MM / pitch), round(HEIGHT_MM / pitch)
    k2 = (np.arange(nx + 1)[:, None] * math.pi / width) ** 2 + (
        np.arange(ny + 1) * math.pi / height
    ) ** 2
    # Gaussian drive and observation ports regularize the self-impedance.
    spectrum = (
        sheet
        * np.exp(-k2 * (_PORT_MM * 1e-3) ** 2)
        / (k2 + sheet * shunt)
        / (width * height)
    )
    kernel = dctn(spectrum, type=1, overwrite_x=True)
    x, y = np.rint(np.asarray(points) / pitch).astype(int).T
    return (
        sum(
            (kernel[a, b] for a in _images(x, nx) for b in _images(y, ny)),
            start=np.zeros((len(points), len(points)), dtype=complex),
        )
        / 4
    )


def _load(
    plane: Matrix, count: int, caps: list[Bypass], mhz: int, esl: float
) -> Matrix:
    """Eliminate the capacitor ports with their series RLC terminations."""
    direct = plane[:count, :count]
    if not caps:
        return direct
    s = 2j * math.pi * mhz * 1e6
    loads = np.array([ESR_OHM + s * esl * 1e-9 + 1 / (s * c.farads) for c in caps])
    return direct - plane[:count, count:] @ np.linalg.solve(
        plane[count:, count:] + np.diag(loads), plane[count:, :count]
    )


def impedances(
    ports: list[Point],
    caps: list[Bypass],
    pairs: list[tuple[int, int]],
    *,
    pitch: float = 0.1,
    frequencies: tuple[int, ...] = FREQUENCIES_MHZ,
) -> list[list[float]]:
    """Magnitudes in ohms for each pair, frequency major then mounting ESL."""
    if not pairs:
        return []
    points = ports + [c.center for c in caps]
    if any(not (0 <= x <= WIDTH_MM and 0 <= y <= HEIGHT_MM) for x, y in points):
        raise ValueError("port outside X035 plane model")
    first, second = np.asarray(pairs).T
    result = []
    for mhz in frequencies:
        plane = _plane(points, mhz, pitch)
        for esl in ESL_NH:
            matrix = _load(plane, len(ports), caps, mhz, esl)
            diff = (
                matrix[first, first]
                + matrix[second, second]
                - matrix[first, second]
                - matrix[second, first]
            )
            if not np.isfinite(diff).all() or np.any(diff.real < -_PASSIVITY_TOLERANCE):
                raise ValueError("invalid plane-pair impedance")
            result.append(abs(diff))
    return [[float(sample) for sample in row] for row in zip(*result, strict=True)]
