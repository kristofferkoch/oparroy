"""Challenge scan threshold and receiver damping assumptions."""

import shutil
from dataclasses import replace

import pytest

pytest.importorskip("pcbnew")
from boards.ci import scan_margin as margin
from boards.ci.scan_paths import Distance, Route, Tree


def test_return_inside_band() -> None:
    # A dip between the sampled thresholds still counts in the analog screen.
    samples = [0.0, 1.2, 1.1, 2.5, 3.3]
    row = margin.metrics([0, 1, 2, 3, 4], ["U1.6"], [samples], (1.0, 2.0), None)
    assert row["flagged"] == []
    assert row["back_v"] == pytest.approx(0.1)
    assert row["pin"] == "U1.6"
    samples[2] = 0.8
    assert margin.metrics([0, 1, 2, 3, 4], ["U1.6"], [samples], (1.0, 2.0), None)[
        "flagged"
    ] == ["U1.6"]
    with pytest.raises(ValueError, match="incomplete"):
        margin.metrics([0, 1], ["U1.6"], [[0, 1.8]], (1.0, 2.0), None)


def test_asymmetric_falling_band() -> None:
    values = [[0.0, 0.9, 0.7, 2.8, 3.2]]
    t = [0.0, 1.0, 2.0, 3.0, 4.0]
    band = (0.96, 2.4)
    assert not margin.metrics(t, ["U1.6"], values, band, None)["flagged"]
    assert margin.metrics(t, ["U1.6"], values, band, 3.2)["flagged"] == ["U1.6"]


def test_branch_substitution() -> None:
    tree = Tree({}, [], (("R0", 33), ("R1", 68), ("R2", 68), ("R3", 68), ("R4", 68)))
    route = Route("U1.6", {}, [], tree)
    for net, i, ohm in (("srclk", 1, 150), ("commit", 4, 120)):
        candidate = margin.configure(route, net, 33, ohm)
        assert candidate.tree
        assert candidate.tree.series[i] == (f"R{i}", ohm)
        assert (
            candidate.tree.series[:i] + candidate.tree.series[i + 1 :]
            == tree.series[:i] + tree.series[i + 1 :]
        )
        with pytest.raises(ValueError, match="expected a fitted"):
            margin.configure(candidate, net, 33, ohm)


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
def test_load_side_of_resistor() -> None:
    a, b = (0, 0, 0), (1000000, 0, 0)
    route = Route(
        "U1.8",
        {"U2.13": Distance(front_mm=1)},
        [],
        Tree({"U1.8": a, "U2.13": b}, [(a, b)]),
    )
    case = margin.Trial("rclr_n", 0, 0, 20, 1, 10)
    direct = margin.simulate(route, case)
    isolated = margin.simulate(route, replace(case, receiver_ohm=150))
    assert direct["copper_pf"] == pytest.approx(6 / 65)
    assert float(str(isolated["settled_ns"])) > float(str(direct["settled_ns"])) + 1


def test_receiver_comparison_is_paired() -> None:
    cases = margin.trials()
    isolated = [c for c in cases if c.receiver_ohm]
    assert len(cases) == len(set(cases))
    assert len(isolated) == 150  # noqa: PLR2004
    for case in isolated:
        assert replace(case, receiver_ohm=0) in cases


def test_slice_detects_dwell_that_band_average_hides() -> None:
    times = [0.0, 1.0, 2.0, 4.0, 5.0]
    levels = [0.0, 1.0, 1.31, 1.32, 3.2]
    result = margin.metrics(times, ["U1.6"], [levels], (0.96, 2.4), 3.2)
    assert float(str(result["band_ns_per_v"])) < 10  # noqa: PLR2004
    assert float(str(result["select_slice_ns_per_v"])) > 10  # noqa: PLR2004
