"""Numerical regression for the X035 rectangular plane pair."""

import pytest

from boards.ci.plane_impedance import Bypass, impedances


def test_opposite_currents() -> None:
    # Include a short excursion, a reversed pair and exact cancellation.
    long, short, reverse, same = impedances(
        [(20, 20), (60, 20), (22, 20)],
        [Bypass((21, 21), 1e-7)],
        [(0, 1), (0, 2), (1, 0), (0, 0)],
    )
    assert long == pytest.approx(
        [1.37653, 1.80654, 0.280315, 3.914893, 4.075394, 4.259166], abs=1e-5
    )
    assert reverse == pytest.approx(long)
    assert same == pytest.approx([0] * 6)
    assert max(short) < min(long[3:])


def test_outside_plane() -> None:
    with pytest.raises(ValueError, match="outside"):
        impedances([(0, 0), (241, 0)], [], [(0, 1)])
