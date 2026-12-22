from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "nix" / "check-venv-interpreter.sh"


def _check(cwd: Path, expected: Path) -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash")
    assert bash is not None
    return subprocess.run(  # noqa: S603 — runs the repository's checked-in guard
        [bash, str(SCRIPT), str(expected)],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _venv(root: Path, interpreter: Path) -> None:
    bin_dir = root / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    (root / ".venv" / "pyvenv.cfg").write_text("home = test\n", encoding="utf-8")
    (bin_dir / "python").symlink_to(interpreter)


def test_absent_venv_is_accepted(tmp_path: Path) -> None:
    result = _check(tmp_path, Path(sys.executable))

    assert result.returncode == 0, result.stderr


def test_matching_venv_is_accepted(tmp_path: Path) -> None:
    interpreter = Path(sys.executable).resolve()
    _venv(tmp_path, interpreter)

    result = _check(tmp_path, interpreter)

    assert result.returncode == 0, result.stderr


def test_mismatched_venv_is_rejected(tmp_path: Path) -> None:
    expected = Path(sys.executable).resolve()
    actual = Path("/bin/sh").resolve()
    _venv(tmp_path, actual)

    result = _check(tmp_path, expected)

    assert result.returncode == 1
    assert "different Python interpreters" in result.stderr
    assert f".venv: {actual}" in result.stderr
    assert f"shell: {expected}" in result.stderr
    assert "rm -rf .venv" in result.stderr
    assert "nix develop -c uv sync --frozen" in result.stderr


def test_dangling_venv_interpreter_is_rejected(tmp_path: Path) -> None:
    expected = Path(sys.executable).resolve()
    stale = tmp_path / "old-nix-store" / "bin" / "python"
    stale.parent.mkdir(parents=True)
    _venv(tmp_path, stale)

    result = _check(tmp_path, expected)

    assert result.returncode == 1
    assert "different Python interpreters" in result.stderr
    assert f".venv: {stale}" in result.stderr


def test_missing_venv_interpreter_is_rejected(tmp_path: Path) -> None:
    expected = Path(sys.executable).resolve()
    venv = tmp_path / ".venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text("home = test\n", encoding="utf-8")

    result = _check(tmp_path, expected)

    assert result.returncode == 1
    assert ".venv: missing" in result.stderr
