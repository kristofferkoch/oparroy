"""Exercise the bench entry point without a cluster session or USB access."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "with-firmware"


@pytest.mark.parametrize(
    ("branch", "state", "damage", "accepted"),
    [
        ("main", "pass", "", True),
        ("pr", "pass", "", False),
        ("main", "fail", "", False),
        ("main", "pass", "corrupt", False),
        ("main", "pass", "missing", False),
    ],
)
def test_bench_handoff(
    tmp_path: Path, branch: str, state: str, damage: str, *, accepted: bool
) -> None:
    redball = tmp_path / "redball"
    redball.write_text(
        """#!/bin/sh
set -eu
case "$1" in
    status)
        echo '{"run":{"id":"run-7","repo":"kristofferkoch/oparroy"'
        echo ',"branch":"'"$BRANCH"'","state":"'"$STATE"'"}}'
        ;;
    artifacts)
        test "$4" = flash-bundle
        mkdir "$6/flash"
        cd "$6/flash"
        for name in node x035-smoke x035-loopback; do echo "$name" > "$name.bin"; done
        sha256sum node.bin x035-smoke.bin x035-loopback.bin > SHA256SUMS
        case "$DAMAGE" in
            corrupt) echo bad > x035-loopback.bin ;;
            missing) rm node.bin ;;
        esac
        ;;
    *) exit 1 ;;
esac
"""
    )
    redball.chmod(0o700)
    result = subprocess.run(  # noqa: S603 — repository script against a local fake CLI
        [str(SCRIPT), "run-7", "x035-loopback", "cat"],
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "BRANCH": branch,
            "STATE": state,
            "DAMAGE": damage,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) is accepted, result.stderr
    assert ("x035-loopback" in result.stdout) is accepted
