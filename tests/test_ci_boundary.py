"""Boundary stimulus and watchdog defeat across power transitions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from design.ci_board import SUPERVISOR_TAP_NETS, capture
from design.ci_boundary import BoundaryState, check_sequence

if TYPE_CHECKING:
    from oparroy.dsl import KiCadLibraries

_IDLE = BoundaryState()
_READY = BoundaryState(rail_qualified=True)
_CUT = BoundaryState(t0_pwr=True)
_DRIVE = BoundaryState(rail_qualified=True, driven=frozenset({"tap_rx"}))
_DEFEAT = BoundaryState(rail_qualified=True, wd_defeat=True)


def test_boundary_names_match_capture(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    plane = board.instances["PLANE"].connections
    assert plane["t0_pwr"] is board.nets["T0/PWR"]
    assert plane["wd_defeat"] is board.nets["T0/WD_DEFEAT"]
    assert set(SUPERVISOR_TAP_NETS) == {"tap_rx", "tap_tx", "tap_comp", "tap_rx_b"}
    assert board.instances["SUP"].connections["tap_rx"] is board.nets["T0/opa_p"]


@pytest.mark.parametrize("active", [_DRIVE, _DEFEAT])
def test_cut_and_restart(active: BoundaryState) -> None:
    check_sequence([_READY, active, _READY, _CUT, _CUT, _IDLE, _READY, active])
    with pytest.raises(ValueError, match="release"):
        check_sequence([_READY, active, _CUT])
    with pytest.raises(ValueError, match="qualify"):
        check_sequence([_READY, _CUT, _IDLE, active])
    with pytest.raises(ValueError, match="qualify"):
        check_sequence([active])


@pytest.mark.parametrize("tap", ["tap_tx", "tap_comp", "tap_rx_b", "unknown"])
def test_observation_only(tap: str) -> None:
    with pytest.raises(ValueError, match="only tap_rx"):
        check_sequence(
            [_READY, BoundaryState(rail_qualified=True, driven=frozenset({tap}))]
        )


def test_reject_conflicting_requests() -> None:
    with pytest.raises(ValueError, match="invalidates"):
        check_sequence([_CUT, _READY])
    with pytest.raises(ValueError, match="pulls off"):
        check_sequence([BoundaryState(pulls=frozenset({"tap_rx"}))])
    with pytest.raises(ValueError, match="invalidates"):
        check_sequence([_READY, BoundaryState(t0_pwr=True, rail_qualified=True)])
    with pytest.raises(ValueError, match="qualify"):
        check_sequence([_READY, BoundaryState(t0_pwr=True, wd_defeat=True)])
    with pytest.raises(ValueError, match="qualify"):
        check_sequence([_CUT, BoundaryState(t0_pwr=True, driven=frozenset({"tap_rx"}))])
