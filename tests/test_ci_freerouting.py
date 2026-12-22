"""Real KiCad/Freerouting round trips on a two-pad board.

The nix dev shell supplies pcbnew and Freerouting. The failure cases inject a
router executable so they exercise process and SES error handling without
relying on a particular autorouter's internal failure modes.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PCBNEW = importlib.util.find_spec("pcbnew")
FREEROUTING = shutil.which("freerouting")

pytestmark = pytest.mark.skipif(
    PCBNEW is None or FREEROUTING is None,
    reason="pcbnew and freerouting are provisioned by the nix dev shell",
)

_ROOT = Path(__file__).parent.parent
_SCRIPT = _ROOT / "boards" / "ci" / "freeroute.py"
_FIXTURE = _ROOT / "tests" / "fixtures" / "freerouting-fixture.kicad_pcb"
_UNROUTED_SES = _ROOT / "tests" / "fixtures" / "freerouting-unrouted.ses"


def _route(
    tmp_path: Path,
    *,
    passes: int = 4,
    router: Path | None = None,
    output: Path | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    source = tmp_path / _FIXTURE.name
    shutil.copyfile(_FIXTURE, source)
    candidate = output or tmp_path / "candidate.kicad_pcb"
    command = [
        sys.executable,
        str(_SCRIPT),
        str(source),
        "--output",
        str(candidate),
        "--passes",
        str(passes),
    ]
    if router is not None:
        command.extend(("--router", str(router)))
    result = subprocess.run(  # noqa: S603 — runs the checked-in route command
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    return result, source, candidate


def _executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_freerouting_round_trip(tmp_path: Path) -> None:
    import pcbnew  # noqa: PLC0415 — dev-shell only, see module docstring

    result, source, candidate = _route(tmp_path)

    assert result.returncode == 0, result.stderr
    assert "unconnected pad pairs: 0" in result.stdout
    assert source.read_bytes() == _FIXTURE.read_bytes()
    assert candidate.is_file()
    board = pcbnew.LoadBoard(str(candidate))
    board.GetConnectivity().RecalculateRatsnest()
    assert board.GetConnectivity().GetUnconnectedCount(False) == 0  # noqa: FBT003
    assert len(list(board.GetTracks())) > 0


def test_unrouted_session_reports_unconnected_pads(tmp_path: Path) -> None:
    router = _executable(
        tmp_path / "unrouted-router",
        "#!/usr/bin/env python3\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "assert '--gui.enabled=false' in sys.argv\n"
        "assert os.environ['JAVA_TOOL_OPTIONS'] == '-Djava.awt.headless=true'\n"
        "assert os.environ['DISPLAY'] == ''\n"
        "assert os.environ['WAYLAND_DISPLAY'] == ''\n"
        "output = sys.argv[sys.argv.index('-do') + 1]\n"
        f"shutil.copyfile({str(_UNROUTED_SES)!r}, output)\n",
    )

    result, source, candidate = _route(tmp_path, router=router)

    assert result.returncode == 1
    assert "unconnected pad pairs: 1" in result.stdout
    assert "candidate has 1 unconnected pad pair" in result.stderr
    assert candidate.is_file()
    assert source.read_bytes() == _FIXTURE.read_bytes()


def test_router_failure_is_reported_without_candidate(tmp_path: Path) -> None:
    router = _executable(
        tmp_path / "failing-router",
        "#!/bin/sh\necho 'deliberate router failure' >&2\nexit 23\n",
    )

    result, source, candidate = _route(tmp_path, router=router)

    assert result.returncode == 1
    assert "router exited 23" in result.stderr
    assert "deliberate router failure" in result.stderr
    assert not candidate.exists()
    assert source.read_bytes() == _FIXTURE.read_bytes()


def test_refuses_to_overwrite_input(tmp_path: Path) -> None:
    source = tmp_path / _FIXTURE.name
    shutil.copyfile(_FIXTURE, source)
    before = source.read_bytes()

    result, _, _ = _route(tmp_path, output=source)

    assert result.returncode == 1
    assert "output must differ from input" in result.stderr
    assert source.read_bytes() == before
