"""Bound xdist's CPU-based worker count by Linux memory headroom."""
# ruff: noqa: INP001 - standalone CI script

import sys
from pathlib import Path

MIB = 1024**2
RESERVE_MIB = 2048
WORKER_MIB = 6144


def available_mib(proc: Path, root: Path) -> int:
    """Take the tightest host or cgroup v2 budget, including parent groups."""
    info = (proc / "meminfo").read_text().splitlines()
    available = next(line for line in info if line.startswith("MemAvailable:"))
    budget = int(available.split()[1]) * 1024
    for line in (proc / "self/cgroup").read_text().splitlines():
        if not line.startswith("0::/"):
            continue
        relative = Path(line.removeprefix("0::").lstrip("/"))
        if ".." in relative.parts:
            return 0
        for path in (relative, *relative.parents):
            group = root / path
            limit = group / "memory.max"
            if limit.exists() and (value := limit.read_text().strip()) != "max":
                used = int((group / "memory.current").read_text())
                budget = min(budget, int(value) - used)
    return max(0, budget // MIB)


def worker_cap(available: int) -> int:
    """Leave space for the controller and other jobs, always running one worker."""
    return max(1, (available - RESERVE_MIB) // WORKER_MIB)


if __name__ == "__main__":
    try:
        memory = available_mib(Path("/proc"), Path("/sys/fs/cgroup"))
    except (OSError, ValueError, IndexError, StopIteration) as error:
        sys.stderr.write(f"Cannot determine pytest memory budget ({error!r})\n")
        memory = 0
    cap = worker_cap(memory)
    sys.stderr.write(
        f"pytest: {memory} MiB available, {RESERVE_MIB} MiB reserved, "
        f"{WORKER_MIB} MiB/worker, worker cap {cap}\n"
    )
    sys.stdout.write(f"{cap}\n")
