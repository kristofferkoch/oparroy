import subprocess
import sys
from pathlib import Path

import pytest

_HOOK = Path(__file__).resolve().parents[1] / "scripts/pre-commit/no-pcbnew-remove"


def _check(*paths: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - run the repository hook on test fixtures
        [sys.executable, _HOOK, *paths], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("source", ["board.Remove(item)", "detach = strap.Remove"])
def test_rejects_remove(tmp_path: Path, source: str) -> None:
    safe = tmp_path / "safe.py"
    safe.write_text("board.RemoveNative(item)\n")
    unsafe = tmp_path / "unsafe.py"
    unsafe.write_text(f"# borrowed item\n{source}\n")
    result = _check(safe, unsafe)
    assert result.returncode == 1
    assert f"{unsafe}:2:" in result.stderr
    assert "RemoveNative" in result.stderr
    assert "swig/swig/issues/3600" in result.stderr


def test_allows_other_methods_and_prose(tmp_path: Path) -> None:
    safe = tmp_path / "safe.py"
    safe.write_text(
        '"""Avoid board.Remove(item)."""\n'
        "# board.Remove(item)\n"
        "board.RemoveNative(item)\n"
        "group.RemoveItem(item)\n"
        "items.remove(item)\n"
    )
    result = _check(safe)
    assert result.returncode == 0, result.stderr
