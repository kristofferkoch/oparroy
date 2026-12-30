"""Unit tests for scripts/check-reproducible using stub meson/cmake tools."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check-reproducible"

MESON_STUB = """#!/bin/sh
set -eu
if [ "$1" = setup ]; then
    dir=$2
    mkdir -p "$dir"
    printf '%s\\n' "$dir" >> "$STUB_STATE/meson-dirs"
    exit 0
fi
if [ "$1" = compile ]; then
    dir=
    while [ $# -gt 0 ]; do
        if [ "$1" = -C ]; then dir=$2; shift 2; else shift; fi
    done
    [ -n "$dir" ]
    case "$dir" in *-b) run=b ;; *) run=a ;; esac
    if [ "${STUB_MESON_EMPTY:-0}" = 1 ]; then exit 0; fi
    printf 'archive\\n' > "$dir/libdemo.a"
    printf 'bc\\n' > "$dir/proof.bc"
    printf 'bin\\n' > "$dir/fw.bin"
    printf 'uf2\\n' > "$dir/image.uf2"
    if [ "${STUB_MESON_NONDET_UF2:-0}" = 1 ] && [ "$run" = b ]; then
        printf 'different-uf2\\n' > "$dir/image.uf2"
    fi
    if [ "${STUB_MESON_NONDET_BIN:-0}" = 1 ] && [ "$run" = b ]; then
        printf 'different-bin\\n' > "$dir/fw.bin"
    fi
    exit 0
fi
exit 2
"""

CMAKE_STUB = """#!/bin/sh
set -eu
if [ "${1:-}" = -S ]; then
    dir=
    while [ $# -gt 0 ]; do
        if [ "$1" = -B ]; then dir=$2; shift 2; else shift; fi
    done
    [ -n "$dir" ]
    mkdir -p "$dir"
    printf '%s\\n' "$dir" >> "$STUB_STATE/cmake-dirs"
    exit 0
fi
if [ "${1:-}" = --build ]; then
    dir=$2
    if [ "${STUB_CMAKE_BUILD_FAIL:-0}" = 1 ]; then
        echo "stub cmake build failure" >&2
        exit 42
    fi
    case "$dir" in *supervisor-b) run=b ;; *) run=a ;; esac
    printf 'ELF debug %s\\n' "$dir" > "$dir/supervisor.elf"
    printf 'OBJ debug %s\\n' "$dir" > "$dir/main.o"
    cat "$dir/supervisor.elf" >> "$STUB_STATE/elf-blobs"
    cat "$dir/main.o" >> "$STUB_STATE/obj-blobs"
    if [ "${STUB_CMAKE_OMIT_UF2:-0}" != 1 ]; then
        printf 'uf2-image\\n' > "$dir/supervisor.uf2"
    fi
    printf 'bin-image\\n' > "$dir/supervisor.bin"
    printf ':00000001FF\\n' > "$dir/supervisor.hex"
    printf 'Memory Configuration\\n' > "$dir/supervisor.elf.map"
    if [ "${STUB_CMAKE_NONDET_UF2:-0}" = 1 ] && [ "$run" = b ]; then
        printf 'uf2-other\\n' > "$dir/supervisor.uf2"
    fi
    exit 0
fi
exit 2
"""


@pytest.fixture
def stub_env(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    bin_dir = tmp_path / "bin"
    state = tmp_path / "state"
    tmp_dir = tmp_path / "tmp"
    for d in (bin_dir, state, tmp_dir):
        d.mkdir()
    for name, body in (("meson", MESON_STUB), ("cmake", CMAKE_STUB)):
        path = bin_dir / name
        path.write_text(body)
        path.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "TMPDIR": str(tmp_dir),
        "STUB_STATE": str(state),
    }
    return state, env


def run_script(
    env: dict[str, str], **overrides: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 — runs repo script against stub tools
        ["/bin/sh", str(SCRIPT)],
        env={**env, **overrides},
        capture_output=True,
        text=True,
        check=False,
    )


def test_passes_with_path_dependent_elf_and_hashes_uf2(
    stub_env: tuple[Path, dict[str, str]],
) -> None:
    state, env = stub_env
    result = run_script(env)
    assert result.returncode == 0, result.stderr
    for name in ("host", "x035", "rv32ec"):
        assert f"reproducible: {name} (" in result.stdout
    assert "reproducible: supervisor (3 artifacts)" in result.stdout

    meson_dirs = (state / "meson-dirs").read_text().splitlines()
    assert {Path(p).name for p in meson_dirs} == {
        "host-a",
        "host-b",
        "x035-a",
        "x035-b",
        "rv32ec-a",
        "rv32ec-b",
    }

    cmake_dirs = (state / "cmake-dirs").read_text().splitlines()
    a, b = cmake_dirs
    assert a != b
    # The stub ELFs/objects embed the distinct build paths, so they really
    # differ; the supervisor check passes on bin/hex/uf2 hashes alone.
    elf_lines = (state / "elf-blobs").read_text().splitlines()
    obj_lines = (state / "obj-blobs").read_text().splitlines()
    assert len(set(elf_lines)) == len(cmake_dirs)
    assert len(set(obj_lines)) == len(cmake_dirs)


def test_meson_uf2_mismatch_fails(
    stub_env: tuple[Path, dict[str, str]],
) -> None:
    _, env = stub_env
    result = run_script(env, STUB_MESON_NONDET_UF2="1")
    assert result.returncode != 0
    assert "NOT reproducible: host" in result.stderr
    assert "reproducible: supervisor (" in result.stdout


def test_supervisor_uf2_mismatch_fails(
    stub_env: tuple[Path, dict[str, str]],
) -> None:
    _, env = stub_env
    result = run_script(env, STUB_CMAKE_NONDET_UF2="1")
    assert result.returncode != 0
    assert "NOT reproducible: supervisor" in result.stderr
    assert "reproducible: supervisor" not in result.stdout


def test_missing_uf2_fails_non_vacuous_guard(
    stub_env: tuple[Path, dict[str, str]],
) -> None:
    _, env = stub_env
    result = run_script(env, STUB_CMAKE_OMIT_UF2="1")
    assert result.returncode != 0
    assert "produced no .uf2" in result.stderr
    assert "reproducible: supervisor" not in result.stdout


def test_empty_meson_artifacts_fail_non_vacuous_guard(
    stub_env: tuple[Path, dict[str, str]],
) -> None:
    _, env = stub_env
    result = run_script(env, STUB_MESON_EMPTY="1")
    assert result.returncode != 0
    assert "produced no artifacts" in result.stderr


def test_cmake_build_failure_fails_gate(
    stub_env: tuple[Path, dict[str, str]],
) -> None:
    _, env = stub_env
    result = run_script(env, STUB_CMAKE_BUILD_FAIL="1")
    assert result.returncode != 0
    assert "reproducible: supervisor" not in result.stdout
