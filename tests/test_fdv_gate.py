"""Check the gate screen without redistributing vendor SPICE files."""

from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import fdv_gate as gate  # noqa: E402
from boards.ci import sink_gate  # noqa: E402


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


def test_shared_ground() -> None:
    """Two loaded outputs discharge through one ground pin."""
    a, b, c = [(x, 0, pcbnew.F_Cu) for x in (0, 5_000_000, 7_000_000)]

    def branch(pin: str) -> gate.Gate:
        route = gate.paths.measure(
            pin, {pin: a, "Q1.1": b, "R1.1": c}, [(a, b), (b, c)], []
        )
        return gate.Gate(pin, "Q1.1", "R1.1", route)

    x, y, z = map(branch, ("U1.4", "U2.4", "U1.5"))
    assert sink_gate.groups([x, y, z]) == [[x], [y], [z], [x, z]]
    pins = dict.fromkeys((4, 5, 8, 16), (0.1, 2e-9, 5e-13))
    lib = ".subckt NINV3 data en q vdd gnd\nE1 cmd gnd data 0 1\nR1 cmd q 40\n.ends"
    case = gate.Case("test", 3.3, 25, 6, 630, 3)
    one, both = [sink_gate.simulate(bank, case, lib, pins) for bank in ([x], [x, z])]
    assert float(one["above35_ns"]) > 0
    assert float(both["GND_mA"]) == pytest.approx(2 * float(one["GND_mA"]), rel=0.05)
    enabled = sink_gate.simulate(
        [x], case, lib.replace("data 0 1", "data en 1"), pins, enable=True
    )
    assert float(enabled["final_min_V"]) == pytest.approx(3.3, abs=0.01)
    assert float(one["final_max_V"]) == pytest.approx(0, abs=0.01)

    # Keep the unselected driver and its gate on the shared package.
    light = gate.Case("test", 3.3, 25, 6, 39, 0)
    rows = [
        sink_gate.simulate([x, z], light, lib, pins, mask=mask, small_sink=True)
        for mask in range(4)
    ]
    idle, first, second, all_high = rows
    assert idle["last_above_0.7_ns"] == ""
    assert first["quiet_net"] == z.net
    assert second["quiet_net"] == x.net
    assert 0 <= float(first["quiet_peak_V"]) < 0.7  # noqa: PLR2004
    assert float(first["initial_max_V"]) > 3  # noqa: PLR2004
    assert all_high["quiet_peak_V"] == ""
    assert float(all_high["last_above_0.7_ns"]) > 0


def test_return_inductance() -> None:
    """Apply the hypothetical penalty once per barrel and never to a trace."""
    a = (0, 0, pcbnew.F_Cu)
    b = (1_000_000, 0, pcbnew.F_Cu)
    c = (1_000_000, 0, pcbnew.B_Cu)
    route = gate.paths.Route(
        "U1.1", {}, [], gate.paths.Tree({"U1.1": a}, [(a, b), (b, c)])
    )

    def values(nh: float) -> list[float]:
        lines, _ = sink_gate.si.ladder(route, extra_via_nh=nh)
        return [
            float(line.split()[-1].removesuffix("p"))
            for line in lines
            if line.startswith("L")
        ]

    trace, via = values(0)
    assert values(2) == pytest.approx([trace, via + 2000])
