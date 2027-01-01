"""Pin-level requirements for the 1 MHz scan option."""

from __future__ import annotations

import itertools

import pytest

pytest.importorskip("pcbnew")

from boards.ci.scan_delay import budget, clock_pulses
from design import x035_delay
from oparroy.dsl import Circuit, KiCadLibraries, raise_on_errors, solve


def test_delay(kicad_libs: KiCadLibraries) -> None:
    board = x035_delay.capture(kicad_libs)
    raise_on_errors(solve(board).issues)
    parts = board.parts
    _check_links(board)
    order = [
        "AUX2",
        "T7",
        "AUX0",
        "T0",
        "T1",
        "T2",
        "AUX1",
        "T3",
        "T4",
        "T5",
        "T6",
        "OBS1",
        "OBS0",
    ]
    assert parts["PLANE/AUX2/U1"].pin(14).net is board.nets["sdo"]
    assert parts["PLANE/OBS0/U1"].pin(9).net is board.nets["sdi"]
    for a, b in itertools.pairwise(order):
        src = parts[f"PLANE/{a}/U1"]
        dst = parts[f"PLANE/{b}/U1"]
        r = parts["Zd_data_" + a]
        cap = parts["Zd_cap_" + a]
        assert r.value == "1k"
        assert cap.value == "82p"
        assert r.pin(1).net is src.pin(9).net
        assert (
            r.pin(2).net
            is cap.pin(1).net
            is dst.pin(10 if b.startswith("OBS") else 14).net
        )
        assert cap.pin(2).net is board.nets["GND"]
        if not a.startswith("OBS"):
            for pin, key, value, prefix in (
                (11, "clk", "150", "srclk_"),
                (12, "latch", "330", "commit_"),
                (13, "clear", "330", "rclr_n"),
            ):
                arm = parts[f"Zd_{key}_{a}"]
                assert arm.value == value
                assert arm.pin(2).net is src.pin(pin).net
                net = arm.pin(1).net
                assert net is not None
                assert net.name.startswith(prefix)
    source = parts["Zd_rclr_src"]
    assert source.value == "100"
    assert (
        source.pin(1).net is parts["Xinhibit"].pin(8).net is board.nets["Zd_rclr_src"]
    )
    assert len(board.nets["Zd_rclr_src"].pins) == 2  # noqa: PLR2004
    assert source.pin(2).net is board.nets["rclr_n"]
    assert parts["Zd_guard"].pin(1).net is source.pin(2).net
    assert parts["Zd_guard"].pin(2).net is parts["Zguard"].pin(13).net
    for i in range(2):
        buf = parts[f"Zd_buf{i}"]
        assert buf.pin(1).net is board.nets[f"swio_a{i}"]
        assert buf.pin(2).net is parts[f"Zd_bypass{i}"].pin(2).net is board.nets["GND"]
        assert buf.pin(5).net is parts[f"Zd_bypass{i}"].pin(1).net is board.nets["3V3"]
    assert parts["Zd_buf0"].pin(3).net is board.nets["swio_a0"]
    assert parts["Zd_buf1"].pin(3).net is board.nets["GND"]
    assert parts["Zd_buf1"].pin(4).net is None
    for bank, idx, pin, count in (
        ("north", 0, 6, 7),
        ("south", 0, 4, 5),
        ("middle", 1, 6, 6),
    ):
        r = parts[f"Zd_source_{bank}"]
        assert r.value == "47"
        assert r.footprint == "Resistor_SMD:R_0402_1005Metric"
        assert not r.dnp
        assert r.pin(1).net is parts[f"Zd_buf{idx}"].pin(pin).net
        assert r.pin(2).net is board.nets[bank]
        assert len(board.nets[bank].pins) == count + 1
    for root in ("CLK", "DBG", "SWIO"):
        for j in range(1, 8):
            arm = parts[f"Zd_{root}_SW{j}"]
            assert arm.pin(2).net is parts[f"{root}/SW{j}"].pin(6).net
            assert arm.value == ("150" if j == 1 else "220")
            net = arm.pin(1).net
            assert net is not None
            assert net.name in (
                {"swio_a2"}
                if j == 1
                else {"middle"}
                if j in (2, 3)
                else {"north", "south"}
            )


@pytest.mark.heavy
def test_delay_supply(
    kicad_libs: KiCadLibraries, monkeypatch: pytest.MonkeyPatch
) -> None:
    from design import x035_operating as op  # noqa: PLC0415
    from design.ci_restart import capacitance  # noqa: PLC0415

    board = x035_delay.capture(kicad_libs)
    heavy = op.budget(board, heavy=True)
    assert capacitance(board, "3V3") == pytest.approx(41.1e-6)
    assert heavy.fused_ma == pytest.approx(322.101, abs=0.002)
    assert op.budget(board, heavy=False).fused_ma == pytest.approx(188.19, abs=0.01)
    staged = op.startup(board, heavy, op.Start(slew_mv_us=5.4))
    assert staged["peak_a"] < op.LIMIT_MA / 1000
    assert staged["attach_peak_a"] < 0.100  # noqa: PLR2004
    assert staged["usb_peak_a"] < 0.500  # noqa: PLR2004
    assert staged["ldo_min_v"] >= 4.10  # noqa: PLR2004
    stress = op.schmitt_stress(board)
    assert stress.fused_ma == pytest.approx(heavy.fused_ma + 8)
    assert stress.tiles_ma == heavy.tiles_ma
    upper = op.startup(board, stress, op.Start(slew_mv_us=5.4, source_v=5.25))
    assert upper["ldo_min_v"] == pytest.approx(5.075, abs=0.005)
    assert upper["attach_peak_a"] < 0.100  # noqa: PLR2004
    assert upper["peak_a"] < op.LIMIT_MA / 1000
    fast = op.startup(board, stress, op.Start(slew_mv_us=10))
    assert fast["peak_a"] == pytest.approx(0.425, abs=0.001)
    assert fast["ldo_min_v"] < 4.10  # noqa: PLR2004
    assert staged["floor_v"] >= 3.2  # noqa: PLR2004
    together = op.startup(board, heavy, op.Start(spacing_ms=0))
    assert together["floor_v"] < 3.2  # noqa: PLR2004
    for ref in ("Zd_buf1", "Zd_cap_OBS1", "Zd_return1"):
        with monkeypatch.context() as patch:
            patch.setattr(board.parts[ref], "dnp", True)
            with pytest.raises(ValueError, match="review delay"):
                op.budget(board, heavy=True)


def test_band_budget() -> None:

    rows: list[dict] = [
        {"name": "srclk", "edges": {"A": [2, 7], "B": [5, 13]}},
        {"name": "srclk", "edges": {"A": [7, 15], "B": [3, 11]}},
        {"name": "link", "source": "A", "edges": {"B": [30, 140]}, "early_ns": 28},
        {"name": "link", "source": "A", "edges": {"B": [34, 148]}, "early_ns": 31},
    ]
    result = budget(rows)["link"]
    # Capture late hurts hold. Capture early hurts setup on the next cycle.
    assert result["hold"] == 28 - 5 - (13 - 2)
    assert result["setup"] == 1000 - 310 - 148 + (3 - 15)

    # Delay one capture corner until the hold margin goes negative.
    rows[0]["edges"]["B"] = [25, 33]
    assert budget(rows)["link"]["hold"] < 0
    # Only a rising clock shifts data. An equally late falling threshold
    # extends the pulse-width requirement without moving that capture.
    rows[0]["rising"] = {"A": [2, 7], "B": [5, 13]}
    assert budget(rows)["link"]["hold"] == 28 - 5 - (13 - 2)


def test_clock_pulses() -> None:
    rows: list[dict] = [
        {"name": "srclk", "edges": {"A": [2, 7, 4, 0], "B": [5, 13, 8, 0]}},
        {"name": "srclk", "edges": {"A": [7, 15, 9, 0], "B": [3, 11, 6, 0]}},
    ]
    assert clock_pulses(rows) == {"A": 138, "B": 135}
    rows[1]["edges"]["A"][3] = 1
    with pytest.raises(ValueError, match="recrossing at A"):
        clock_pulses(rows)
    del rows[1]["edges"]["A"]
    with pytest.raises(ValueError, match="missing SRCLK"):
        clock_pulses(rows)


def _check_links(board: Circuit) -> None:
    parts = board.parts
    for lane, left, right in (
        ("A", ("AC/R2", "AC/D2", "AC/D6", "TPA3"), ("AC/R3", "AC/D3", "TPA1")),
        ("B", ("AC/R4", "AC/D4", "TPA4"), ("AC/R1", "AC/D1", "AC/D5", "TPA2")),
    ):
        link = parts[f"Zlink7{lane}"]
        assert link.value == "0R"
        assert not link.dnp
        for suffix, prefix, expected, number in (
            ("", "T6/", left, 2),
            ("_T7", "T7/", right, 1),
        ):
            net = board.nets[f"SEG7_{lane}{suffix}"]
            assert link.pin(number).net is net
            assert {p.part.ref for p in net.pins} == {link.ref} | {
                prefix + key for key in expected
            }


@pytest.mark.heavy
def test_prototype_interfaces(kicad_libs: KiCadLibraries) -> None:
    from design.x035_efuse_sim import deck, simulate  # noqa: PLC0415

    board = x035_delay.capture(kicad_libs)
    parts = board.parts

    def check(key: str, value: str, nets: tuple[str, ...]) -> None:
        part = parts[key]
        assert not part.dnp
        assert part.value == value
        for index, name in enumerate(nets, 1):
            assert part.pin(index).net is board.nets[name]

    check("Xclock", "27", ("prog_clock", "sdi_clock"))
    check("Xdata", "27", ("prog_data", "swio"))
    check("Xenable", "100", ("prog_grant", "sdi_enable"))
    check("CLK_GATE/Rdisable", "10k", ("sdi_enable", "GND"))
    check("T6/FI1/RCS", "4k7", ("T6/F8_cs", "3V3"))
    assert parts["SUP/U1"].pin(3).net is board.nets["T6/F8_cs"]
    assert parts["T6/FI1/UAD"].pin(6).net is board.nets["T6/F8_cs"]
    check("PWR/Cout", "22u", ("3V3", "GND"))
    for site, pin, name in (
        ("TPrun", 26, "sup_run"),
        ("TPswclk", 24, "sup_swclk"),
        ("TPswdio", 25, "sup_swdio"),
    ):
        check(site, name, (name,))
        assert parts["SUP/U1"].pin(pin).net is board.nets[name]

    for i, signals in enumerate(
        (
            "T3/sel T2/sel T1/sel T0/sel T0/3V3N T1/3V3N T2/3V3N T4/3V3N",
            "T7/sel T6/sel T6/3V3N T5/sel T4/sel T5/3V3N T7/3V3N T3/3V3N",
        )
    ):
        stage = parts[f"PLANE/OBS{i}/U1"]
        assert stage.value == "SN74HCS165DR"
        assert not stage.dnp
        for number, signal in zip(
            (3, 4, 5, 6, 11, 12, 13, 14), signals.split(), strict=True
        ):
            key = f"Zobs{i}_{number}"
            check(key, "10k", (signal, key))
            assert parts[key].footprint == "Resistor_SMD:R_0402_1005Metric"
            assert stage.pin(number).net is board.nets[key]
            assert {p.part.ref for p in board.nets[key].pins} == {stage.ref, key}
    nominal = simulate(deck(board, "plug"))
    assert nominal["peak_a"] == pytest.approx(0.0904, abs=0.001)
    assert simulate(deck(board, "fast_attach"))["peak_a"] == pytest.approx(0.5)


@pytest.mark.heavy
def test_cut_paths(kicad_libs: KiCadLibraries, monkeypatch: pytest.MonkeyPatch) -> None:
    from design.ci_restart import capacitance  # noqa: PLC0415
    from design.x035_pot_cut import banks  # noqa: PLC0415
    from design.x035_watchdog_cut import network  # noqa: PLC0415

    board = x035_delay.capture(kicad_libs)
    assert banks(board) == pytest.approx(
        dict.fromkeys(("T1", "T3", "T5", "T7"), 10.3e-6)
    )
    assert network(board).defeat_ohm == pytest.approx(470)
    for tile in range(8):
        rail = f"T{tile}/3V3N"
        assert capacitance(board, rail) == pytest.approx(10.3e-6)
        switch = board.parts[f"Xswitch{tile}"]
        assert switch.value == "TPS22919DCKR"
        assert not switch.dnp
        out = "T6/F8_sns" if tile == 6 else rail  # noqa: PLR2004
        assert all(switch.pin(pin).net is board.nets[out] for pin in (5, 6))
    for ref, nets in (
        ("SWKA", (None, "GND", "T0/ka#b", "T0/ka#a", "3V3", "T0/KA_CUT")),
        ("SWWD", ("T0/B5_leg", "GND", None, "T0/sel", "3V3", "T0/WD_DEFEAT")),
    ):
        mux = board.parts[f"T0/FI1/{ref}"]
        assert mux.value == "74LVC1G3157"
        assert not mux.dnp
        for pin, name in enumerate(nets, 1):
            assert mux.pin(pin).net is (board.nets[name] if name else None)
    shunt = board.parts["T6/FI1/RSH"]
    assert shunt.value == "R082"
    assert not shunt.dnp
    assert shunt.pin(1).net is board.nets["T6/F8_sns"]
    assert shunt.pin(2).net is board.nets["T6/3V3N"]
    for net in ("T0/opa_p", "T0/opa_p_b", "SEG1_A"):
        assert all(pin.part.ref != "SUP/U1" for pin in board.nets[net].pins)
    assert {pin.part.ref for pin in board.nets["T6/F8_cs"].pins} == {
        "SUP/U1",
        "T6/FI1/UAD",
        "T6/FI1/RCS",
    }
    assert board.parts["T6/FI1/UAD"].pin(1).net is board.nets["3V3"]
    # Loss of the switched feed invalidates the watchdog calculation.
    monkeypatch.setattr(board.parts["T0/FI1/RWD"], "dnp", True)
    with pytest.raises(ValueError, match="RWD"):
        network(board)
