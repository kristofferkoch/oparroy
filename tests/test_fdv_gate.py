"""Check the gate screen without redistributing vendor SPICE files."""

from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import fdv_gate as gate  # noqa: E402


def test_model_digest(tmp_path: Path) -> None:
    path = tmp_path / "hc.zip"
    path.write_bytes(b"unverified")
    with pytest.raises(ValueError, match="unexpected model digest"):
        gate.models(path, path)


def test_snap() -> None:
    point = (100_000, 100_000, pcbnew.F_Cu)
    near = (150_000, 100_000, pcbnew.F_Cu)
    assert gate.anchor(point, {near, (160_000, 100_000, pcbnew.F_Cu)}) == near
    for ends in (
        {(100_000, 100_000, pcbnew.B_Cu)},
        {(172_000, 100_000, pcbnew.F_Cu)},
        {near, (50_000, 100_000, pcbnew.F_Cu)},
    ):
        with pytest.raises(ValueError, match="endpoint"):
            gate.anchor(point, ends)


def test_falling_swing() -> None:
    assert gate.swing([0, 1e-9, 2e-9], [4, 3, 2]) == pytest.approx((2, 1.2))


def test_fixture_stimulus() -> None:
    """Exercise a real ladder and observe a resistor-sensitive gate minimum."""
    a, b, c = [(x, 0, pcbnew.F_Cu) for x in (0, 140_000_000, 142_000_000)]
    route = gate.paths.measure(
        "U1.4", {"U1.4": a, "Q1.1": b, "R1.1": c}, [(a, b), (b, c)], []
    )
    sample = gate.Gate("test", "Q1.1", "R1.1", route)
    pins = dict.fromkeys((4, 8, 16), (0.1, 2e-09, 5e-13))
    libs = {
        "test": ".subckt NINV3 data en q vdd gnd\nE1 cmd 0 data 0 1\nR1 cmd q 20\n.ends"
    }

    def minimum(r: int) -> float:
        row = gate.simulate(sample, gate.Case("test", 3.3, 25, 1, 10, r), libs, pins)
        return float(str(row["minimum"]))

    assert minimum(0) < -0.3 < minimum(47)  # noqa: PLR2004
