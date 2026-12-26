"""Check scan timing signs and simulated receiver waveforms."""

from __future__ import annotations

import shutil
from itertools import product

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import scan_si  # noqa: E402
from boards.ci.scan_paths import Distance, Route, measure  # noqa: E402
from boards.ci.scan_si import Edge, Pulse, Scenario, Signals  # noqa: E402


def _pulse(first: int, last: int) -> Pulse:
    return {"rise": Edge(first, last, 0, 3.3, 0, (first + last) / 2)}


def test_measure_recrossing_and_settling() -> None:
    wave = scan_si.edge(list(range(7)), [0, 0.5, 1.2, 2.5, 1.5, 2.4, 3.7])
    assert wave == Edge(1, 5, 2, 3.7, 0, 2 + 0.45 / 1.3)


@pytest.mark.parametrize("wave", [[0, 1.1, 2], [2, 3, 3], [0, float("nan"), 3]])
def test_reject_incomplete_edge(wave: list[float]) -> None:
    with pytest.raises(ValueError, match=r"edge|samples"):
        scan_si.edge([0, 1, 2], wave)


def test_skew_moves_setup_and_hold_in_opposite_directions() -> None:
    net = "PLANE/chain_a"
    routes = {net: Route("A.9", {"B.14": Distance()}, [])}
    signals: Signals = {
        "srclk": {"A.11": _pulse(1, 3), "B.11": _pulse(2, 4)},
        net: {"B.14": {**_pulse(2, 6), "fall": Edge(1, 5, 0, 3.3, 0, 3)}},
    }
    assert scan_si.shift_budgets(routes, signals, 250)[net] == scan_si.Budget(
        "A.11",
        "B.11",
        243,
        2,
        scan_si.HoldTerms(1, 1, 1, -3, 2, "fall", "source_start", has_recrossing=False),
    )
    # A hypothetical 5 ns delay-minus-hold clears the original budget.
    # Another 10 ns on the capture clock breaks hold even at the slower rate.
    signals["srclk"]["B.11"] = _pulse(12, 14)
    for period in (250, 1000):
        budget = scan_si.shift_budgets(routes, signals, period)[net]
        assert budget.min_delay_minus_hold_ns > 5  # noqa: PLR2004
        assert budget.max_delay_plus_setup_ns == period + 3


def test_supervisor_phases_and_commit() -> None:
    routes = {
        "sdo": Route("CPU.30", {"A.14": Distance()}, []),
        "sdi": Route("B.9", {"CPU.31": Distance()}, []),
    }
    signals: Signals = {
        "srclk": {"A.11": _pulse(1, 3), "B.2": _pulse(2, 4)},
        "commit": {"A.12": _pulse(2, 5), "B.1": _pulse(4, 8)},
        "sdo": {"A.14": _pulse(1, 5)},
        "sdi": {"CPU.31": _pulse(2, 6)},
    }
    assert scan_si.shift_budgets(routes, signals, 250) == {
        "sdo": scan_si.Budget(
            "CPU.30",
            "A.11",
            121,
            -123,
            scan_si.HoldTerms(
                -123, 0, 1, -3, 2, "rise", "source_start", has_recrossing=False
            ),
        ),
        "sdi": scan_si.Budget(
            "B.2",
            "CPU.31",
            190,
            -54,
            scan_si.HoldTerms(
                -53, 1, 0, -4, 2, "rise", "source_start", has_recrossing=False
            ),
        ),
    }
    assert scan_si.commit_budgets(signals, 250)["B.1"] == {
        "last_shift_to_commit_ns": 250,
        "commit_to_next_shift_ns": 244,
        "earliest_control": "A.12",
        "min_control_delay_minus_hold_ns": 6,
    }
    del signals["commit"]["A.12"]
    with pytest.raises(ValueError, match="unexpected COMMIT"):
        scan_si.commit_budgets(signals, 250)


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
def test_source_damping_on_branched_route() -> None:
    front, back = pcbnew.F_Cu, pcbnew.B_Cu
    a = (0, 0, front)
    b = (pcbnew.FromMM(300), 0, front)
    c = (b[0], 0, back)
    stub = (pcbnew.FromMM(290), 0, front)
    end = (stub[0], pcbnew.FromMM(10), front)
    route = measure("A", {"A": a, "B": c}, [(a, b), (stub, end)], [(b, c)])
    assert route.tree is not None
    assert len(route.tree.edges) == 4  # noqa: PLR2004 — split track, stub and via
    fast = scan_si.simulate(route, Scenario(20, 1, 4, 0))["B"]
    damped = scan_si.simulate(route, Scenario(20, 1, 4, 45))["B"]
    for direction in ("rise", "fall"):
        assert fast[direction].peak_v > damped[direction].peak_v + 1
        assert damped[direction].first_ns > 1.5  # noqa: PLR2004
        assert not damped[direction].reversals


def test_via_pi_section_and_missing_geometry() -> None:
    a = (0, 0, pcbnew.F_Cu)
    b = (0, 0, pcbnew.B_Cu)
    route = measure("A", {"A": a, "B": b}, [], [(a, b)])
    case = Scenario(20, 1, 4, 0)
    lines, _ = scan_si._network(route, case)  # noqa: SLF001
    # 1.6 mm at 6 ps/mm and 65 ohm plus a 0.5 pF barrel load.
    shunts = [
        float(line.split()[-1][:-1]) for line in lines if line.startswith(("Ca", "Cb"))
    ]
    assert sum(shunts) == pytest.approx(9.6 / 65 + 0.5)
    route.tree = None
    with pytest.raises(ValueError, match="no measured tree"):
        scan_si._network(route, case)  # noqa: SLF001


def test_independent_corners_preserve_uniform_sweep() -> None:
    points = list(scan_si.corners())
    expected = 4 * 4 * 2**3 * 3
    assert len(points) == len(set(points)) == expected
    uniform = {
        (p.supervisor.ohm, p.supervisor.ramp_ns, p.rp2040_pf, p.series_ohm)
        for p in points
        if p.supervisor == p.register and p.rp2040_pf == p.hc595_pf == p.hc165_pf
    }
    assert uniform == set(product((20, 50), (1, 5), (4, 8), (0, 33, 68)))
    # A weak clock driving heavy control loads can coincide with fast data
    # into a lighter observe input and a heavy supervisor SDI input.
    assert (
        scan_si.Corner(scan_si.Driver(50, 5), scan_si.Driver(20, 1), 8, 8, 4, 33)
        in points
    )


def test_independent_source_and_sink_roles() -> None:
    point = scan_si.Corner(scan_si.Driver(50, 5), scan_si.Driver(20, 1), 6, 8, 4, 33)
    # Distinct loads expose an accidental family swap on any of these nets.
    cases = [
        ("sdo", "CPU.30", ("A.14",), Scenario(50, 5, (8,), 0)),
        ("PLANE/chain_a", "A.9", ("B.10",), Scenario(20, 1, (4,), 0)),
        ("PLANE/chain_b", "C.9", ("A.14",), Scenario(20, 1, (8,), 0)),
        ("sdi", "B.9", ("CPU.31",), Scenario(20, 1, (6,), 0)),
        ("srclk", "CPU.29", ("A.11", "B.2"), Scenario(50, 5, (8, 4), 33)),
        ("commit", "CPU.32", ("B.1", "A.12"), Scenario(50, 5, (4, 8), 33)),
    ]
    for net, source, pins, expected in cases:
        route = Route(source, {p: Distance() for p in pins}, [])
        assert point.scenario(net, route) == expected
    invalid = Route("CPU.29", {"B.1": Distance()}, [])
    with pytest.raises(ValueError, match="unexpected receiver"):
        point.scenario("srclk", invalid)
    with pytest.raises(ValueError, match="unsupported"):
        point.scenario("oe_n", invalid)


def test_mixed_loads_follow_receiver_nodes() -> None:
    front = pcbnew.F_Cu
    a = (0, 0, front)
    b = (pcbnew.FromMM(10), 0, front)
    c = (pcbnew.FromMM(20), 0, front)
    route = measure("CPU.29", {"CPU.29": a, "B.2": c, "A.11": b}, [(a, b), (b, c)], [])
    point = scan_si.Corner(scan_si.Driver(50, 5), scan_si.Driver(20, 1), 6, 8, 4, 33)
    case = point.scenario("srclk", route)
    lines, _ = scan_si._network(route, case)  # noqa: SLF001
    assert lines[0] == "Rsrc src p0 83"
    assert {tuple(line.split()[1:]) for line in lines if line.startswith("Cin")} == {
        ("p1", "0", "8p"),
        ("p2", "0", "4p"),
    }


def test_hold_terms_preserve_signed_skew_and_reference() -> None:
    net = "PLANE/chain_obs1"
    routes = {net: Route("A.9", {"B.10": Distance()}, [])}
    signals: Signals = {
        "srclk": {
            "A.2": {"rise": Edge(8, 17, 0, 3.3, 0, 12.75)},
            "B.2": {"rise": Edge(7, 18, 0, 3.3, 0, 12.5)},
        },
        net: {
            "B.10": {
                "rise": Edge(-5.5, -4, 0, 3.3, 0, -5, "q7_50pf_midpoint"),
                "fall": Edge(-3, -2, 1, 3.3, 0, -2.5, "q7_50pf_midpoint"),
            }
        },
    }
    budget = scan_si.shift_budgets(routes, signals, 250)[net]
    assert budget.hold_terms == scan_si.HoldTerms(
        -0.25, 4.75, 5.5, 5, 0.5, "rise", "q7_50pf_midpoint", has_recrossing=True
    )
    assert budget.min_delay_minus_hold_ns == pytest.approx(15.5)


def test_midpoint_requires_upward_crossing() -> None:
    with pytest.raises(ValueError, match="midpoint"):
        scan_si.midpoint([0, 1], [3.3, 0])


def test_mirrored_schmitt_fall() -> None:
    times = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    wave = [0.0, 1.5, 2.4, 2.95, 2.7, 3.3]
    assert scan_si.edge(times, wave).reversals == 0
    wide = scan_si.edge(times, wave, upper=0.85)
    assert wide.reversals == 1
    assert wide.settled_ns == times[-1]
