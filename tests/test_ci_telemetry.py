"""Unit tests for scripts/ci telemetry, groups, and JUnit report metrics."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
CI_SCRIPT = REPO / "scripts" / "ci"
PASS_RC = 0

UV_STUB = """#!/bin/sh
set -eu
cmd=${1:-}
if [ "$cmd" = sync ]; then
    exit 0
fi
if [ "$cmd" != run ]; then
    exit 2
fi
shift
if [ "${1:-}" = --frozen ]; then
    shift
fi
tool=${1:-}
shift
if [ "$tool" = python ] && [ "${1:-}" = -c ]; then
    printf 'footprint\\n' >> "$STUB_STATE/calls"
    exit "${FAKE_FOOTPRINT_RC:-0}"
fi
if [ "$tool" = pytest ]; then
    printf '%s\\n' "$*" > "$STUB_STATE/pytest-args"
    mkdir -p build
    case "${STUB_XML_MODE:-valid}" in
        valid)
            cat > build/pytest-results.xml <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<testsuites tests="25" failures="1" errors="1" skipped="3">
  <testsuite name="a" tests="20" failures="1" errors="0" skipped="2"/>
  <testsuite name="b" tests="5" failures="0" errors="1" skipped="1"/>
</testsuites>
XML
            ;;
        single)
            cat > build/pytest-results.xml <<'XML'
<testsuite name="s" tests="7" failures="1" errors="0" skipped="2"/>
XML
            ;;
        raw)
            printf '%s' "$STUB_RAW_XML" > build/pytest-results.xml
            ;;
        missing)
            rm -f build/pytest-results.xml
            ;;
        corrupt)
            printf '<testsuites><testsuite tests="' > build/pytest-results.xml
            ;;
    esac
    exit "${STUB_PYTEST_RC:-0}"
fi
if [ "$tool" = python ] && [ "${1:-}" = scripts/pytest_workers.py ]; then
    echo 3
    exit 0
fi
if [ "$tool" = python ] && [ "${1:-}" = - ]; then
    exec python3 "$@"
fi
exit 2
"""

TOOL_LOGGER = """#!/bin/sh
set -eu
printf '%s %s\\n' "$(basename "$0")" "$*" >> "$STUB_STATE/calls"
tool=$(basename "$0")
if [ "$tool" = cmake ] && [ "${FAKE_FAIL_STEP:-}" = cmake ]; then
    if [ "${1:-}" = --build ]; then exit 7; fi
fi
if [ "$tool" = ninja ] && [ "${FAKE_FAIL_STEP:-}" = klee ]; then
    case "$*" in *klee-proofs*) exit 9 ;; esac
fi
if [ "$tool" = meson ] && [ "${FAKE_FAIL_STEP:-}" = meson_test ]; then
    if [ "${1:-}" = test ]; then exit 5; fi
fi
exit 0
"""


def _script_helpers() -> str:
    text = CI_SCRIPT.read_text()
    return text.split('case "$1" in', maxsplit=1)[0]


def _run_sh(
    script: str, env: dict[str, str], cwd: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 — fixed /bin/sh running test script
        ["/bin/sh", "-c", script],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _make_fake_redball(bin_dir: Path, log_file: Path) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    rb = bin_dir / "redball"
    rb.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' "$*" >> "$REDBALL_LOG"\n'
        'exit "${FAKE_REDBALL_RC:-0}"\n'
    )
    rb.chmod(0o755)
    log_file.touch()


def test_group_run_closes_group_on_success(tmp_path: Path) -> None:
    script = _script_helpers() + '\ngroup_run "my title" echo hello\n'
    result = _run_sh(script, dict(os.environ), tmp_path)
    assert result.returncode == PASS_RC
    lines = result.stdout.splitlines()
    assert lines == ["::group::my title", "hello", "::endgroup::"]


def test_group_run_closes_group_on_failure_and_returns_rc(tmp_path: Path) -> None:
    expected_rc = 7
    script = (
        _script_helpers()
        + '\ngroup_run "failing step" sh -c "echo inner; exit 7"\necho after\n'
    )
    result = _run_sh(script, dict(os.environ), tmp_path)
    assert result.returncode == expected_rc
    # `set -e` must not abort before ::endgroup:: or mask the inner rc.
    assert result.stdout.splitlines() == [
        "::group::failing step",
        "inner",
        "::endgroup::",
    ]


def test_group_run_stops_failing_function_chain(tmp_path: Path) -> None:
    script = _script_helpers() + "\nf() { false && echo unreachable; }\ngroup_run f f\n"
    result = _run_sh(script, dict(os.environ), tmp_path)
    assert result.returncode != PASS_RC
    assert result.stdout.splitlines() == ["::group::f", "::endgroup::"]


def test_rb_metric_without_redball_is_silent_noop(tmp_path: Path) -> None:
    script = _script_helpers() + "\nrb_metric pytest_tests 12\n"
    result = _run_sh(script, {"PATH": str(tmp_path / "empty-bin")}, tmp_path)
    assert result.returncode == PASS_RC
    assert result.stderr == ""
    assert result.stdout == ""


def test_rb_metric_swallows_failing_redball_and_passes_argv(tmp_path: Path) -> None:
    log_file = tmp_path / "redball.log"
    _make_fake_redball(tmp_path / "bin", log_file)
    script = _script_helpers() + "\nrb_metric pytest_failures 3\n"
    env = {
        "PATH": str(tmp_path / "bin"),
        "REDBALL_LOG": str(log_file),
        "FAKE_REDBALL_RC": "23",
        "REDBALL_RUN_ID": "test-run",
    }
    result = _run_sh(script, env, tmp_path)
    assert result.returncode == PASS_RC
    assert log_file.read_text().splitlines() == ["metric pytest_failures 3"]


def _coreutils_dir() -> str:
    mkdir = shutil.which("mkdir")
    assert mkdir is not None
    return str(Path(mkdir).parent)


def _pytest_env(
    tmp_path: Path, *, with_redball: bool = True
) -> tuple[dict[str, str], Path, Path]:
    uv_bin = tmp_path / "uv-bin"
    uv_bin.mkdir(parents=True, exist_ok=True)
    uv = uv_bin / "uv"
    uv.write_text(UV_STUB)
    uv.chmod(0o755)
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    rb_log = tmp_path / "redball.log"
    path = f"{uv_bin}:{Path(sys.executable).parent}:{_coreutils_dir()}"
    if with_redball:
        rb_dir = tmp_path / "rb-bin"
        _make_fake_redball(rb_dir, rb_log)
        path = f"{rb_dir}:{path}"
    assert (
        shutil.which("redball", path=path) is not None
        if with_redball
        else shutil.which("redball", path=path) is None
    )
    env = {
        "PATH": path,
        "HOME": str(tmp_path),
        "STUB_STATE": str(state),
        "REDBALL_LOG": str(rb_log),
    }
    return env, work, rb_log


@pytest.mark.parametrize("stage", ["pytest", "pytest-heavy"])
@pytest.mark.parametrize("in_redball", [False, True])
def test_ci_pytest_emits_junit_flag_metrics_and_propagates_pass(
    tmp_path: Path, stage: str, *, in_redball: bool
) -> None:
    env, work, rb_log = _pytest_env(tmp_path)
    stage_env = (
        {"REDBALL_RUN_ID": "PR-1-1", "REDBALL_STAGE_NAME": stage} if in_redball else {}
    )
    result = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), stage],
        cwd=work,
        env={**env, **stage_env},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == PASS_RC, result.stderr
    args = (tmp_path / "state" / "pytest-args").read_text().strip()
    selection = "heavy" if stage == "pytest-heavy" else "not heavy"
    assert f"-m {selection} " in args
    assert "--junitxml=build/pytest-results.xml" in args.split()
    assert "--maxprocesses=3" in args.split()
    assert (work / "build" / "pytest-results.xml").is_file()
    assert rb_log.read_text().splitlines() == [
        "metric pytest_tests 25",
        "metric pytest_failures 1",
        "metric pytest_errors 1",
        "metric pytest_skipped 3",
    ]
    assert f"::group::{stage}" in result.stdout
    assert "::endgroup::" in result.stdout


def test_ci_pytest_emits_metrics_from_single_suite_on_failure(tmp_path: Path) -> None:
    expected_rc = 1
    env, work, rb_log = _pytest_env(tmp_path)
    result = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), "pytest"],
        cwd=work,
        env={**env, "STUB_XML_MODE": "single", "STUB_PYTEST_RC": str(expected_rc)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == expected_rc
    assert rb_log.read_text().splitlines() == [
        "metric pytest_tests 7",
        "metric pytest_failures 1",
        "metric pytest_errors 0",
        "metric pytest_skipped 2",
    ]
    lines = result.stdout.splitlines()
    assert lines[-2:] == ["::group::pytest", "::endgroup::"]


@pytest.mark.parametrize(
    ("mode", "extra_env", "pytest_rc"),
    [
        ("missing", {}, "2"),
        ("corrupt", {}, "1"),
        ("raw", {"STUB_RAW_XML": '<testsuite tests="nan" />'}, "1"),
    ],
)
def test_ci_pytest_never_fabricates_metrics_without_parsed_xml(
    tmp_path: Path, mode: str, extra_env: dict[str, str], pytest_rc: str
) -> None:
    env, work, rb_log = _pytest_env(tmp_path)
    result = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), "pytest"],
        cwd=work,
        env={**env, "STUB_XML_MODE": mode, **extra_env, "STUB_PYTEST_RC": pytest_rc},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == int(pytest_rc)
    logged = rb_log.read_text() if rb_log.exists() else ""
    assert "metric pytest_" not in logged


def test_ci_pytest_tolerates_missing_and_failing_redball(tmp_path: Path) -> None:
    env_no_rb, work_no_rb, _ = _pytest_env(tmp_path / "norun", with_redball=False)
    r1 = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), "pytest"],
        cwd=work_no_rb,
        env=env_no_rb,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r1.returncode == PASS_RC, r1.stderr

    env_bad_rb, work_bad_rb, rb_log = _pytest_env(tmp_path / "badbin")
    r2 = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), "pytest"],
        cwd=work_bad_rb,
        env={**env_bad_rb, "FAKE_REDBALL_RC": "9"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert r2.returncode == PASS_RC, r2.stderr
    assert rb_log.read_text().splitlines() == [
        "metric pytest_tests 25",
        "metric pytest_failures 1",
        "metric pytest_errors 1",
        "metric pytest_skipped 3",
    ]


def test_ci_pytest_fails_when_footprint_check_fails(tmp_path: Path) -> None:
    expected_rc = 3
    env, work, rb_log = _pytest_env(tmp_path)
    result = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), "pytest"],
        cwd=work,
        env={**env, "FAKE_FOOTPRINT_RC": str(expected_rc)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == expected_rc
    assert not (tmp_path / "state" / "pytest-args").exists()
    assert "metric pytest_" not in (rb_log.read_text() if rb_log.exists() else "")


def _firmware_env(tmp_path: Path) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "tools"
    state = tmp_path / "state"
    work = tmp_path / "work"
    for d in (bin_dir, state, work):
        d.mkdir()
    supervisor = work / "build" / "supervisor"
    supervisor.mkdir(parents=True)
    for target in ("supervisor", "supervisor-tps22919"):
        for ext in ("bin", "hex", "uf2"):
            (supervisor / f"{target}.{ext}").write_text(f"{target}.{ext}")
    for name in ("cmake", "meson", "ninja"):
        p = bin_dir / name
        p.write_text(TOOL_LOGGER)
        p.chmod(0o755)
    return (
        {"PATH": f"{bin_dir}:{_coreutils_dir()}", "STUB_STATE": str(state)},
        work,
    )


def test_firmware_groups_all_close_on_success(tmp_path: Path) -> None:
    env, work = _firmware_env(tmp_path)
    result = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), "firmware"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == PASS_RC, result.stderr
    lines = result.stdout.splitlines()
    assert lines == [
        "::group::host build and meson test",
        "::endgroup::",
        "::group::klee-proofs and fuzz",
        "::endgroup::",
    ]


@pytest.mark.parametrize(
    ("fail_step", "expected_rc", "expected_groups"),
    [
        ("cmake", 7, 1),
        ("meson_test", 5, 1),
        ("klee", 9, 2),
    ],
)
def test_firmware_group_closes_and_stops_on_failure(
    tmp_path: Path, fail_step: str, expected_rc: int, expected_groups: int
) -> None:
    env, work = _firmware_env(tmp_path)
    gate = "supervisor" if fail_step == "cmake" else "firmware"
    result = subprocess.run(  # noqa: S603 — runs repo scripts/ci directly
        ["/bin/sh", str(CI_SCRIPT), gate],
        cwd=work,
        env={**env, "FAKE_FAIL_STEP": fail_step},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == expected_rc
    lines = result.stdout.splitlines()
    assert (
        len([line for line in lines if line.startswith("::group::")]) == expected_groups
    )
    assert len([line for line in lines if line == "::endgroup::"]) == expected_groups


def test_redball_toml_declares_pytest_report_output() -> None:
    config = tomllib.loads((REPO / "redball.toml").read_text())
    assert config["pytest"]["outputs"]["pytest-report"] == "build/pytest-results.xml"


def test_sim_measurement_tile_pilot_is_pass_fail_reproducible_only() -> None:
    config = tomllib.loads((REPO / "redball.toml").read_text())
    pilot = config["sim-measurement-tile"]
    assert pilot["reproducible"] is True
    assert pilot["labels"] == "nix"
    assert "outputs" not in pilot
    # Other sim families are not opted into cross-node verification.
    for name, stage in config.items():
        if name.startswith("sim-") and name != "sim-measurement-tile":
            assert not stage.get("reproducible", False)


@pytest.mark.parametrize("target", ["supervisor", "supervisor-tps22919"])
@pytest.mark.parametrize("ext", ["bin", "hex", "uf2"])
def test_empty_supervisor_image_fails(tmp_path: Path, target: str, ext: str) -> None:
    env, work = _firmware_env(tmp_path)
    (work / "build" / "supervisor" / f"{target}.{ext}").write_bytes(b"")
    result = subprocess.run(  # noqa: S603 — local build stubs
        [str(CI_SCRIPT), "supervisor"], cwd=work, env=env, check=False
    )
    assert result.returncode != 0


@pytest.mark.parametrize("damage", ["", "mismatch", "empty"])
def test_riscv_producer_checks_images(tmp_path: Path, damage: str) -> None:
    env, work = _firmware_env(tmp_path)
    cmp_tool = shutil.which("cmp")
    assert cmp_tool is not None
    (tmp_path / "tools" / "cmp").symlink_to(cmp_tool)
    objcopy = tmp_path / "tools" / "riscv64-none-elf-objcopy"
    objcopy.write_text('#!/bin/sh\ncp "$3" "$4"\n')
    objcopy.chmod(0o755)
    targets = ("node", "x035-smoke", "x035-loopback")
    for target in targets:
        cross, subdir = ("rv32ec", "node") if target == "node" else ("x035", "x035")
        out = work / "build" / cross / "firmware" / subdir
        out.mkdir(parents=True, exist_ok=True)
        data = "" if damage == "empty" and target == "node" else target
        (out / f"{target}.elf").write_text(data)
        if damage == "mismatch" and target == "x035-loopback":
            data = "wrong"
        (out / f"{target}.bin").write_text(data)
    result = subprocess.run(  # noqa: S603 — local build stubs
        [str(CI_SCRIPT), "rv32ec"], cwd=work, env=env, check=False
    )
    manifest = work / "flash" / "SHA256SUMS"
    if damage:
        assert result.returncode != 0
        assert not manifest.exists()
    else:
        assert result.returncode == 0
        assert [line.split()[1] for line in manifest.read_text().splitlines()] == [
            f"{target}.bin" for target in targets
        ]
        for target in targets:
            assert (work / "flash" / f"{target}.bin").read_text() == target
