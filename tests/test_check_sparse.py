"""Check the Redball input declarations used by scripts/check-sparse."""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check-sparse"

# One sentinel per gate: a pattern that must always be in that gate's
# sparse set for the gate to work at all.
SENTINELS = {
    "laws": ["flake.nix", "src/**", "tests/**", "design/**"],
    "pytest": ["flake.nix", "src/**", "tests/**"],
    "firmware": ["flake.nix", "firmware/**", "scripts/**"],
    "sim": ["flake.nix", "circuits/lib/**", "scripts/sim-run"],
    "rv32ec": ["flake.nix", "firmware/**", "meson/**"],
    "reproducibility": ["flake.nix", "firmware/**", "meson/**"],
}


@pytest.mark.parametrize("gate", sorted(SENTINELS))
def test_sparse_patterns_extract(gate: str) -> None:
    result = subprocess.run(  # noqa: S603 — runs the repo's own script
        [str(SCRIPT), "--list", gate],
        capture_output=True,
        text=True,
        check=True,
    )
    patterns = result.stdout.splitlines()
    assert patterns, f"{gate}: no patterns extracted from redball.toml"
    for line in patterns:
        assert line.strip() == line, f"{gate}: mangled pattern {line!r}"
        assert line, f"{gate}: empty pattern"
        assert not line.startswith("#"), f"{gate}: comment leaked into patterns"
    for sentinel in SENTINELS[gate]:
        assert sentinel in patterns, f"{gate}: {sentinel} missing from {patterns}"


def test_unknown_gate_fails() -> None:
    result = subprocess.run(  # noqa: S603 — runs the repo's own script
        [str(SCRIPT), "--list", "missing-gate"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "unknown gate" in result.stderr


def test_benches_have_distinct_stages() -> None:
    """Each Meson deck expands once, including repeated watchdog case names."""
    pipeline = tomllib.loads((REPO / "redball.toml").read_text())
    decks = set(REPO.glob("circuits/*/tb_*.cir"))
    # The status LED deck needs a DUT emitted by test_status_leds.py.
    decks.remove(REPO / "circuits/status-leds/tb_status_leds.cir")
    expanded = {}
    for name, stage in pipeline.items():
        if name.startswith("sim-"):
            matches = list(REPO.glob(stage["foreach"]))
            assert matches, name
            for deck in matches:
                key = (name, deck.name)
                assert key not in expanded
                assert f"circuits/{deck.parent.name}/**" in stage["source"]
                expanded[key] = deck
    assert len(expanded) == len(decks)
    assert set(expanded.values()) == decks
