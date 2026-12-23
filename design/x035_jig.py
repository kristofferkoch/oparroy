"""Screen four pogo tips against keyed X035 lands. See docs/x035-jig.md."""

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import combinations

_ROLES = frozenset({"clock", "data", "ground", "target_ref"})


@dataclass(frozen=True)
class Land:
    """Guaranteed exposed rectangle in keyed board coordinates, in µm."""

    x: int
    y: int
    half_width: int
    half_height: int

    def __post_init__(self) -> None:
        _check_units(self.x, self.y, self.half_width, self.half_height)
        if min(self.half_width, self.half_height) <= 0:
            raise ValueError("empty guaranteed landing area")


@dataclass(frozen=True)
class Probe:
    """Projected tip centre, outer contact radius and total XY error bound in µm."""

    x: int
    y: int
    radius: int
    error: int

    def __post_init__(self) -> None:
        _check_units(self.x, self.y, self.radius, self.error)
        if self.radius <= 0 or self.error < 0:
            raise ValueError("need positive contact radius and nonnegative error")


def _check_units(*values: int) -> None:
    if any(not isinstance(v, int) or isinstance(v, bool) for v in values):
        raise TypeError("dimensions must use integer micrometres")


def margin_um(land: Land, tip: Probe) -> int:
    """Return the signed worst-case gap to the closest landing edge."""
    return min(
        land.half_width - abs(tip.x - land.x),
        land.half_height - abs(tip.y - land.y),
    ) - (tip.radius + tip.error)


def registration(
    lands: Mapping[str, Land], tips: Mapping[str, Probe]
) -> dict[str, int]:
    """Require distinct lands and positive margins without any best-fit alignment."""
    if lands.keys() != _ROLES or tips.keys() != _ROLES:
        raise ValueError("both drawings need clock, data, ground and target_ref")
    for a, b in combinations(lands.values(), 2):
        if (
            abs(a.x - b.x) <= a.half_width + b.half_width
            and abs(a.y - b.y) <= a.half_height + b.half_height
        ):
            raise ValueError("landing rectangles touch or overlap")
    gaps = {name: margin_um(land, tips[name]) for name, land in lands.items()}
    for name, gap in gaps.items():
        if gap <= 0:
            raise ValueError(f"{name} landing margin {gap} µm")
    return gaps
