"""Exercise CI worker limits against synthetic Linux memory counters."""

from pathlib import Path

import pytest

from scripts.pytest_workers import (
    MIB,
    RESERVE_MIB,
    WORKER_MIB,
    available_mib,
    worker_cap,
)


@pytest.mark.parametrize(
    ("headroom", "expected"), [(0, 0), (4096, 4096), (20000, 8192)]
)
def test_tightest_memory_budget(tmp_path: Path, headroom: int, expected: int) -> None:
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    (proc / "meminfo").write_text("MemTotal: 16777216 kB\nMemAvailable: 8388608 kB\n")
    (proc / "self/cgroup").write_text("0::/jobs/pytest\n")
    root = tmp_path / "cgroup"
    parent = root / "jobs"
    child = parent / "pytest"
    child.mkdir(parents=True)
    (child / "memory.max").write_text("max\n")
    (parent / "memory.max").write_text(str((headroom + 1024) * MIB))
    (parent / "memory.current").write_text(str(1024 * MIB))
    assert available_mib(proc, root) == expected


def test_worker_cap_rounds_down_after_reserve() -> None:
    two_workers = RESERVE_MIB + 2 * WORKER_MIB
    assert worker_cap(0) == 1
    assert worker_cap(two_workers - 1) == 1
    assert worker_cap(two_workers) == 2  # noqa: PLR2004
