"""Check the pad approximation and IBIS boundary without private files."""

from itertools import pairwise
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import scan_drive as sim  # noqa: E402
from boards.ci import scan_dvi as dvi  # noqa: E402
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


def test_series_resistor_slows_the_loaded_pad() -> None:
    a, b = (0, 0, pcbnew.F_Cu), (10_000_000, 0, pcbnew.F_Cu)
    route = measure("CPU.29", {"CPU.29": a, "U1.11": b}, [(a, b)], [])

    def arrival(ma: int, ohm: int) -> float:
        pulse = sim.pulse("", route, 8, sim.Source(ma, 5, flat=False, ohm=ohm))
        return pulse["U1.11"]["rise"].midpoint_ns

    assert arrival(12, 0) < arrival(12, 33) < arrival(12, 68) < arrival(2, 68)
    with pytest.raises(ValueError, match="negative source resistance"):
        arrival(4, -1)


def test_sweep_terminates_only_srclk(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = (0, 0, pcbnew.F_Cu), (10_000_000, 0, pcbnew.F_Cu)
    nets = ("srclk", "commit", "sdo", "sdi", "PLANE/chain_obs1", "PLANE/chain_aux0")
    routes = {n: measure(n, {n: a, "U1.11": b}, [(a, b)], []) for n in nets}
    monkeypatch.setattr(sim, "q7", lambda *_: {})
    monkeypatch.setattr(sim.si, "timing", lambda *_: {})
    calls = []

    def fake_pulse(
        _text: str, route: sim.Route, _pf: int, src: sim.Source
    ) -> dict[str, sim.si.Pulse]:
        calls.append((route.driver, src.ohm))
        return {"U1.11": {"rise": sim.si.Edge(0, 1, 0, 3.3, 0, src.ohm)}}

    monkeypatch.setattr(sim, "pulse", fake_pulse)
    cases = sim.sweep("", routes, 1, (22, 22, 47))
    assert {c["clock_series_ohm"] for c in cases} == {0, 22, 47}
    assert {r for net, r in calls if net == "srclk"} == {0, 22, 47}
    assert {r for net, r in calls if net in ("commit", "sdo")} == {0}
    assert {r for net, r in calls if net == "PLANE/chain_aux0"} == {20, 50}
    assert len(cases) == 3 * 2 * 7 * 2 * 4 * 4
    for case in cases:
        waves = case["signals"]
        assert isinstance(waves, dict)
        assert waves["srclk"]["U1.11"]["rise"].midpoint_ns == case["clock_series_ohm"]
        assert waves["commit"]["U1.11"]["rise"].midpoint_ns == 0
    with pytest.raises(ValueError, match="negative source resistance"):
        sim.sweep("", routes, 1, (-1,))


def test_idle_high_uses_low_pulse(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = (0, 0, pcbnew.F_Cu), (10_000_000, 0, pcbnew.F_Cu)
    route = measure("CPU.32", {"CPU.32": a, "U1.12": b}, [(a, b)], [])

    def waveform(deck: list[str], *_args: object) -> list[list[float]]:
        assert any("pulse(3.3 0 " in line for line in deck)
        return [
            [t * 1e-9 for t in (2, 3, 4, 5, 127, 130, 133, 136)],
            [3.3, 2.3, 1, 0, 0, 1, 2.3, 3.3],
        ]

    monkeypatch.setattr(sim.si, "transient", waveform)
    edges = sim.pulse("", route, 8, sim.Source(4, 5, flat=True), idle_high=True)[
        "U1.12"
    ]
    assert edges["fall"].midpoint_ns == pytest.approx(1.5)
    assert edges["rise"].midpoint_ns == pytest.approx(4.5)


def test_pair_uses_latest_load_release_and_earliest_latch() -> None:
    def pulse(first: int, last: int, returns: int = 0) -> sim.si.Pulse:
        return {
            "rise": sim.si.Edge(first, last, 0, 3.3, 0, (first + last) / 2),
            "fall": sim.si.Edge(1, 7, returns, 3.3, 0, 4),
        }

    clock = {"A.11": pulse(3, 5), "B.2": pulse(4, 9), "C.2": pulse(2, 10, 1)}
    latch = {"A.12": pulse(5, 9), "B.1": pulse(4, 15, 2), "C.1": pulse(3, 8)}
    assert sim.pair_metrics(clock, latch, 250) == {
        "clock_returns": 1,
        "clock_excursion_v": 0,
        "commit_excursion_v": 0,
        "commit_returns": 2,
        "last_shift_to_commit_ns": 243,
        "commit_to_next_shift_ns": 239,
        "min_control_delay_minus_hold_ns": 10,
        "commit_low_ns": 121,
    }


def test_pair_grid_crosses_both_pad_choices(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = (0, 0, pcbnew.F_Cu), (10_000_000, 0, pcbnew.F_Cu)
    nets = ("srclk", "commit", "sdo", "sdi", "PLANE/chain_obs1")
    routes = {n: measure(n, {n: a, "U1.11": b}, [(a, b)], []) for n in nets}
    monkeypatch.setattr(sim, "q7", lambda *_: {})
    monkeypatch.setattr(sim, "shift_metrics", lambda *_: {})

    def probe(
        _text: str,
        route: sim.Route,
        _pf: int,
        src: sim.Source,
        *,
        idle_high: bool = False,
    ) -> dict[str, sim.si.Pulse]:
        assert idle_high == (route.driver == "commit")
        pin = {"srclk": "U.2", "commit": "U.1"}.get(route.driver, "U.14")
        edge = sim.si.Edge(1, 3, 100 * src.drive_ma + src.ohm, 3.5, -0.4, 2)
        wave = {"rise": edge, "fall": edge}
        if idle_high:
            return {pin: wave, "V.12": wave}
        return {pin: wave, "V.11": wave}

    monkeypatch.setattr(sim, "pulse", probe)
    cases = sim.sweep("", routes, 1, (22,), (33,))
    assert len(cases) == 28 * 8 * 8

    def setting(row: dict[str, object], key: str) -> int:
        value = row[key]
        assert isinstance(value, int)
        return value

    for row in cases:
        assert row["clock_returns"] == 4 * (
            100 * setting(row, "clock_ma") + setting(row, "clock_ohm")
        )
        assert row["commit_returns"] == 4 * (
            100 * setting(row, "commit_ma") + setting(row, "commit_ohm")
        )
        assert row["commit_excursion_v"] == pytest.approx(0.4)
    with pytest.raises(ValueError, match="negative source resistance"):
        sim.sweep("", routes, 1, (), (-1,))


def test_dvi_differential_fixture() -> None:
    # Solve 3.3 V = I * (270 + 50) + V_sink(I) in the 8-10 mA segment.
    current = (3.3 - 0.360 + 0.008 * 48) / (320 + 48)
    edge, swing = dvi.fixture(1.875, 0, 0)
    assert swing == pytest.approx(2 * 50 * current, abs=1e-6)
    assert edge == pytest.approx(1.125, abs=0.003)
    assert dvi.sample((0, 0, 1875))[-1]
    assert not dvi.sample((0, 0, 1100))[-1]
    assert not dvi.sample((0, 0, 2100))[-1]
    assert dvi.sample((8, 2, 1625))[-1]
    assert not dvi.sample((8, 5, 1625))[-1]
    assert dvi.sample((10, 5, 500))[-1]
    assert not dvi.sample((10, 5, 500), flat=False)[-1]
    with pytest.raises(ValueError, match="missing differential"):
        dvi.crossing([0, 1], [0, 0.1], 0.5)


def test_scan_pad_capacitance_precedes_resistor() -> None:
    a, b = (0, 0, pcbnew.F_Cu), (10_000_000, 0, pcbnew.F_Cu)
    route = measure("CPU.29", {"CPU.29": a, "U1.11": b}, [(a, b)], [])

    def midpoint(pf: int) -> float:
        src = sim.Source(12, 1.625, flat=False, ohm=220, pad_pf=pf)
        return sim.pulse("", route, 8, src)["U1.11"]["rise"].midpoint_ns

    # 10 pF after 220 ohms would add about 1.5 ns.
    min_ns, max_ns = 0.05, 0.6
    assert min_ns < midpoint(10) - midpoint(0) < max_ns
