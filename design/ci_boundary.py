"""Check boundary power and tap sequencing in a proposed supervisor trace."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


@dataclass(frozen=True, kw_only=True)
class BoundaryState:
    """Snapshot after one event. Both polarities of active drive count.

    Use the scan port names. The PWR bit cuts the rail when high.
    Include GPIO output enables and pulls even if the pin reads low.
    A qualified rail requires separate evidence beyond the 165 status bit.
    """

    t0_pwr: bool = False
    wd_defeat: bool = False
    driven: frozenset[str] = frozenset()
    pulls: frozenset[str] = frozenset()
    rail_qualified: bool = False


def check_sequence(trace: Iterable[BoundaryState]) -> None:
    """Check from a zero scan word with taps released and power unconfirmed."""
    previous = BoundaryState()
    for step, state in enumerate(trace):
        if state.pulls or state.driven - {"tap_rx"}:
            raise ValueError(
                f"step {step}: taps require pulls off and only tap_rx may drive"
            )
        if (state.t0_pwr or previous.t0_pwr) and state.rail_qualified:
            raise ValueError(f"step {step}: a cut invalidates rail qualification")
        if state.t0_pwr and (previous.driven or previous.wd_defeat):
            raise ValueError(f"step {step}: release stimulus and defeat before cutting")
        if (state.driven or state.wd_defeat) and not (
            previous.rail_qualified and state.rail_qualified
        ):
            raise ValueError(f"step {step}: qualify the powered rail before injection")
        previous = state
