"""Check reset timing controls, COMMIT guarding and stale programming requests."""
# ruff: noqa: PLR2004 - explicit model limits

from itertools import product

import pytest

from design.x035_clear_sim import crosscheck, logic, release_margin_ns, stale, sweep


@pytest.mark.parametrize("delayed", [False, True])
def test_isolate_before_address(*, delayed: bool) -> None:
    result = sweep(delayed=delayed)
    assert crosscheck(delayed=delayed) == pytest.approx(result.min_margin_ns, abs=0.05)
    if delayed:
        assert (result.cases, result.overlaps) == (9216, 0)
        assert 290 < result.min_margin_ns < 291
        assert result.max_enable_ns_per_v < 10
    else:
        assert (result.cases, result.overlaps) == (576, 367)
        assert result.min_margin_ns < -92
        assert result.max_enable_ns_per_v > 10
    # The 90 pF stress case needs separate select slew qualification.
    assert result.max_address_ns_per_v > 10


def test_idle_restored_before_release() -> None:
    assert 292 < release_margin_ns(10000) < 293
    with pytest.raises(ValueError, match="miss storage clear"):
        release_margin_ns(500)


def test_interlock() -> None:
    for request, raw, released in product((False, True), repeat=3):
        assert logic(permit=False, released=released, request=request, raw=raw) == (
            False,
            False,
        )
        clock, grant = logic(permit=True, released=released, request=request, raw=raw)
        assert clock == (request or raw)
        assert grant == (request and released)


def test_stale_request_regrants() -> None:
    # This circuit has no memory of authorization. Drop request before rearming.
    assert [
        logic(permit=True, released=r, request=True, raw=True) for r in (False, True)
    ] == [
        (True, False),
        (True, True),
    ]


@pytest.mark.parametrize(("guard", "flush"), list(product((False, True), repeat=2)))
def test_stale_commit(*, guard: bool, flush: bool) -> None:
    assert stale(guard=guard, flush=flush) == (
        0 if guard else 240,
        0,
        0 if flush else 240,
    )
