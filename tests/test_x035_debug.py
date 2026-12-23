"""Exercise both directions, both paths and every tile on the fixture."""

from dataclasses import replace
from itertools import permutations

import pytest

from design.x035_debug import Phase, check_trace


def connected(i: int) -> Phase:
    """Encode a measured connection independently of the checker."""
    return Phase(i, enable=True, clock_paths=2**i, data_paths=2**i, probe_clock=True)


@pytest.mark.parametrize("i", range(8))
def test_turnaround(i: int) -> None:
    idle = Phase(i)
    gap = connected(i)
    write = replace(gap, probe_data=True, tile_data=255 - 2**i)
    read = replace(gap, tile_data=255)
    check_trace([idle, write, gap, read, gap, write, idle])
    for first, second in ((write, read), (read, write)):
        with pytest.raises(ValueError, match="phase 2: missing data turnaround"):
            check_trace([idle, first, second])
    with pytest.raises(ValueError, match="data contention"):
        check_trace([idle, replace(read, probe_data=True)])


def test_all_address_transitions() -> None:
    for i, j in permutations(range(8), 2):
        start = [Phase(i), connected(i)]
        check_trace([*start, Phase(i), Phase(j), connected(j)])
        for middle in ([], [Phase(i)], [Phase(j)]):
            with pytest.raises(ValueError, match="without a break"):
                check_trace([*start, *middle, connected(j)])
        for paths in (2**j, 2**j + 2**i, 0):
            for wrong in (
                replace(connected(i), clock_paths=paths),
                replace(connected(i), data_paths=paths),
            ):
                with pytest.raises(ValueError, match="wrong clock or data"):
                    check_trace([Phase(i), wrong])


@pytest.mark.parametrize("i", range(8))
def test_fault_and_rearm(i: int) -> None:
    start = [Phase(i), connected(i)]
    for fault in (Phase(i, power_good=255 - 2**i), Phase(i, reset=True)):
        cut = replace(fault, enable=True)
        check_trace([*start, cut, Phase(i), connected(i)])
        for unsafe in (
            replace(cut, clock_paths=2**i),
            replace(cut, data_paths=2**i),
            replace(cut, probe_clock=True),
            replace(cut, probe_data=True),
        ):
            with pytest.raises(ValueError, match=r"wrong clock or data|probe drives"):
                check_trace([*start, unsafe])
        for stale in (cut, fault):
            with pytest.raises(ValueError, match="disarmed phase"):
                check_trace([*start, stale, connected(i)])
    for power in range(256):
        if power & (2**i):
            check_trace([*start, replace(connected(i), power_good=power)])
        else:
            check_trace([*start, Phase(i, enable=True, power_good=power)])
            with pytest.raises(ValueError, match="wrong clock or data"):
                check_trace([*start, replace(connected(i), power_good=power)])


def test_trace_boundary() -> None:
    with pytest.raises(ValueError, match="empty trace"):
        check_trace([])
    with pytest.raises(ValueError, match="initial isolation"):
        check_trace([connected(0)])
    for address in (-1, 8):
        with pytest.raises(ValueError, match="invalid address"):
            Phase(address)
    for mask in (-1, 256):
        with pytest.raises(ValueError, match="invalid tile mask"):
            Phase(0, tile_data=mask)
