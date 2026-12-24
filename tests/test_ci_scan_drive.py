"""Check the pad approximation and IBIS boundary without private files."""

from itertools import pairwise
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import scan_drive as sim  # noqa: E402
from boards.ci.scan_paths import measure  # noqa: E402


def test_model_rejects_wrong_file(tmp_path: Path) -> None:
    p = tmp_path / "hc165.ibs"
    p.write_text("[Component]      74HC165_D\n")
    with pytest.raises(ValueError, match=r"hc165\.ibs"):
        sim.read_model(p)


@pytest.mark.parametrize("drive", [2, 4, 8, 12])
def test_tail_choice_only_changes_extrapolation(drive: int) -> None:
    def pairs(*, flat: bool) -> list[tuple[float, float]]:
        data = [
            float(v.removesuffix("m"))
            for v in sim.pad_table(drive, flat=flat).split(",")
        ]
        return list(zip(data[::2], data[1::2], strict=True))

    flat, linear = pairs(flat=True), pairs(flat=False)
    assert flat[1:-1] == linear[1:-1]
    assert (0, 0) in flat
    assert flat[0][1] == flat[1][1] > linear[0][1]
    assert flat[-1][1] == flat[-2][1] < linear[-1][1]
    assert all(x < u and y < v for (x, y), (u, v) in pairwise(linear))


def test_pin_and_input_selection() -> None:
    # Synthetic values distinguish the package and die, also the two rails.
    model = (
        "[Component]      74HC165_D\r\n"
        "1 PL IN 0.1 1e-9 1e-13\n2 CP IN 0.2 2e-9 2e-13\n"
        "[Model]          HC165_IN_33\nC_comp 3pF 2pF 4pF\n"
        "[GND_clamp]\n-1 -1\n0 0\n[POWER_clamp]\n-1 2\n0 0\n"
    )
    parts = sim.receiver(model, "2", "x", "pad")
    assert "Rpkgx pad leadx 0.2" in parts
    assert "Lpkgx leadx inx 2e-9" in parts
    assert "Cpkgx pad 0 2e-13" in parts
    assert "Cdiex inx 0 3e-12" in parts
    assert "Bgx inx 0 I=pwl(v(inx),-1,-1,0,0)" in parts
    assert "Bpx inx vdd I=pwl(v(vdd,inx),-1,2,0,0)" in parts


def test_drive_and_ramp_are_independent() -> None:
    a, b = (0, 0, pcbnew.F_Cu), (10_000_000, 0, pcbnew.F_Cu)
    route = measure("CPU.29", {"CPU.29": a, "U1.11": b}, [(a, b)], [])

    def settle(ma: int, ns: int) -> float:
        return sim.pulse("", route, 8, sim.Source(ma, ns, flat=True))["U1.11"][
            "rise"
        ].settled_ns

    assert settle(2, 1) > settle(12, 1)
    assert settle(12, 20) > settle(12, 1)


def test_q7_interpolates_both_midpoints_but_keeps_outer_bounds() -> None:
    edge = sim.q7_edge(
        [0, 1, 2, 3, 4, 5],
        [0, 0, 0, 1.1, 3.3, 3.3],
        [0, 1.1, 2.2, 3.3, 3.3, 3.3],
    )
    assert edge.reference == "q7_50pf_midpoint"
    assert edge.midpoint_ns == pytest.approx(1.5 - 3.25)
    assert (edge.first_ns, edge.settled_ns) == (-4, 0)
