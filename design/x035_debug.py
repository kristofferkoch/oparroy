"""Trace contract for a proposed two-wire, eight-tile debug selector.

Each phase records settled connectivity, independently of the requested
address. Include intermediate switch states and every change of driver.
See docs/x035-debug.md for the limits of the discrete model.
"""

from collections.abc import Iterable
from dataclasses import dataclass

TILES = 8
ALL = (1 << TILES) - 1


@dataclass(frozen=True)
class Phase:
    """Record requests and observations. Bit i denotes tile i in each mask."""

    address: int
    enable: bool = False
    reset: bool = False
    power_good: int = ALL
    clock_paths: int = 0
    data_paths: int = 0
    probe_clock: bool = False
    probe_data: bool = False
    tile_data: int = 0

    def __post_init__(self) -> None:
        """Reject traces with unknown addresses or out-of-bank mask bits."""
        if not 0 <= self.address < TILES:
            raise ValueError("invalid address")
        masks = self.power_good, self.clock_paths, self.data_paths, self.tile_data
        if any(not 0 <= mask <= ALL for mask in masks):
            raise ValueError("invalid tile mask")

    @property
    def ready(self) -> bool:
        """Report power eligibility outside fixture reset."""
        return not self.reset and bool(self.power_good & (1 << self.address))


def _violation(before: Phase | None, phase: Phase) -> str | None:
    active = phase.enable and phase.ready
    expected = 1 << phase.address if active else 0
    if phase.clock_paths != expected or phase.data_paths != expected:
        return "wrong clock or data paths"
    if not active and (phase.probe_clock or phase.probe_data):
        return "probe drives while isolated"
    if before is None:
        return "missing initial isolation" if active else None
    if phase.address != before.address and (before.enable or phase.enable):
        return "address change without a break"
    if active and not before.data_paths and (before.enable or not before.ready):
        return "make without a powered, disarmed phase"

    return _data_violation(before, phase)


def _data_violation(before: Phase, phase: Phase) -> str | None:
    # Only a connected tile can drive the common data line. A bad image on
    # any disconnected tile may continue driving throughout the exchange.
    target = phase.tile_data & phase.data_paths
    if phase.probe_data and target:
        return "data contention"
    if (before.probe_data and target) or (
        before.tile_data & before.data_paths and phase.probe_data
    ):
        return "missing data turnaround"
    return None


def check_trace(phases: Iterable[Phase]) -> None:
    """Reject the first unsafe phase, including a missing initial observation."""
    before = None
    for index, phase in enumerate(phases):
        if reason := _violation(before, phase):
            raise ValueError(f"phase {index}: {reason}")
        before = phase
    if before is None:
        raise ValueError("empty trace")
