"""Node-board capture tests (need the nix-provisioned libraries).

The golden netlist at tests/golden/oparroy-node.net is what pcbnew
ingests — the post-annotation emission; regenerate it from the dev
shell with:

    python -m design.node > tests/golden/oparroy-node.net
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from design.bins import R0603
from design.ci_restart import measure
from design.node import capture
from design.watchdog_chargepump import SPICE_MODELS
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    Severity,
    SimSymbols,
    annotate,
    apply_annotation,
    check,
    emit_netlist,
    emit_spice,
    raise_on_errors,
    solve,
)

GOLDEN = Path(__file__).parent / "golden" / "oparroy-node.net"

#: The MCU pins the node leaves unconnected: the §6 payload-superset
#: pads (PD5, PD6, PC4, PC5, PC6) plus PC1, freed by the §4.1 LED
#: merge (PC7 is a spare too, but lands on the TP4 test pad).
EXPECTED_NC_WARNINGS = {f"U1.{pin} is not connected" for pin in (2, 3, 11, 14, 15, 16)}


def solved(circuit: Circuit) -> Circuit:
    """Run the value-solve pass, failing the test on its errors."""
    raise_on_errors(solve(circuit).issues)
    return circuit


def nets_of(circuit: Circuit) -> dict[str, set[str]]:
    """Net name -> member pins as 'ref.number', over the flattened IR."""
    flat = circuit.flatten() if circuit.instances else circuit
    return {
        name: {f"{p.part.ref}.{p.number}" for p in net.pins}
        for name, net in flat.nets.items()
    }


def test_bypass_switch_topology(kicad_libs: KiCadLibraries) -> None:
    # §3/§4: B1 = upstream (the node's RX tap stays connected in
    # bypass), B2 = node TX, COM toward the downstream connector.
    nets = nets_of(capture(kicad_libs))
    assert nets["opa_p"] == {"U1.6", "PHY1/Rar.2", "PHY1/SW1.3", "PHY1/Rfb.2"}
    assert nets["txa_drv"] == {"U1.19", "PHY1/SW1.1"}
    assert nets["PHY1/txa_sw"] == {"PHY1/SW1.4", "PHY1/Rat.1"}
    assert nets["TX_A"] == {"J2.5", "PHY1/Rat.2", "PHY1/Dat.1"}


def test_terminal_protection_sits_connector_side(kicad_libs: KiCadLibraries) -> None:
    # §7 checklist: connector -> TVS -> R -> µC, on every ring terminal.
    nets = nets_of(capture(kicad_libs))
    assert nets["RX_A"] == {"J1.5", "PHY1/Rar.1", "PHY1/Dar.1"}
    assert nets["RX_B"] == {"J2.7", "PHY1/Rbr.1", "PHY1/Dbr.1"}
    assert nets["TX_B"] == {"J1.7", "PHY1/Rbt.2", "PHY1/Dbt.1"}
    assert nets["opa_p_b"] == {"U1.4", "PHY1/Rbr.2"}
    assert nets["txb_drv"] == {"U1.13", "PHY1/Rbt.1"}


def test_sel_drives_switch_and_brake(kicad_libs: KiCadLibraries) -> None:
    # §2/§4: the watchdog's sel drives TIM1_BKIN (PC2, the hardware
    # TX-kill) and, through the 0 Ω bridge (the DNP Schmitt buffer
    # straddles it), the bypass select — bypass engaging
    # brakes both TX.
    nets = nets_of(capture(kicad_libs))
    assert nets["sel"] == {
        "U1.12",
        "WD1/D1.2",
        "WD1/Cs.1",
        "WD1/Rb.1",
        "PHY1/Rsel.1",
        "PHY1/BUF1.2",
    }
    assert nets["PHY1/sel_sw"] == {"PHY1/Rsel.2", "PHY1/BUF1.4", "PHY1/SW1.6"}


def test_connector_leds_share_one_antiparallel_gpio(kicad_libs: KiCadLibraries) -> None:
    # §4.1: both connector LEDs sit on PC0 as an
    # antiparallel pair behind one shared 470 Ω — pin high lights
    # upstream (Du), pin low lights downstream (Dd), Hi-Z dark. Dd's
    # anode returns to 3V3: the pin-low state sinks rail current
    # through Dd and Rs into the pad. The block is the SL1 instance;
    # the drive-state contract is sim-asserted in tb_status_leds.
    nets = nets_of(capture(kicad_libs))
    assert nets["led_seg"] == {"U1.10", "SL1/Rs.1"}
    assert nets["SL1/led_x"] == {"SL1/Rs.2", "SL1/Du.2", "SL1/Dd.1"}
    assert {"SL1/Du.1", "SL1/Dp.1", "SL1/Dw.1"} <= nets["GND"]
    assert "SL1/Dd.2" in nets["3V3"]


def test_status_leds_stay_reverse_mount(kicad_libs: KiCadLibraries) -> None:
    """The node board keeps the §4.1 light-pipe delivery.

    The other half of the split pinned in
    test_ci_board.py::test_tiles_carry_forward_mount_status_leds.
    """
    flat = capture(kicad_libs).flatten()
    expected = {
        "Dp": "XL-3216SURC-FB",
        "Dw": "XL-3216UYC-FB",
        "Du": "XL-3216SYGC-FB",
        "Dd": "XL-3216SYGC-FB",
    }
    for role, value in expected.items():
        part = flat.parts[f"SL1/{role}"]
        assert part.value == value
        assert (
            part.footprint == "Oparroy:LED_1206_3216Metric_ReverseMount_Hole1.5x2.4mm"
        )


def test_pc7_spare_lands_on_a_test_pad(kicad_libs: KiCadLibraries) -> None:
    # The PC7 spare is a bare test pad, not a floating pin.
    nets = nets_of(capture(kicad_libs))
    assert nets["pc7"] == {"U1.17", "TP4.1"}


def test_threshold_divider_on_opa_negative(kicad_libs: KiCadLibraries) -> None:
    # §2: VDD/2 from the 10k bin on OPA_N0 (PA1).
    nets = nets_of(capture(kicad_libs))
    assert nets["opa_n"] == {"U1.5", "PHY1/Rth1.2", "PHY1/Rth2.1"}


def test_power_loop_enters_from_both_faces(kicad_libs: KiCadLibraries) -> None:
    # §3: UNREG/3V3/GND alias into both connectors; 3V3 is doubled and
    # row 2 (pins 2/4/6/8/10) is a solid ground row.
    nets = nets_of(capture(kicad_libs))
    assert {"J1.1", "J2.1"} <= nets["UNREG"]
    assert {"J1.3", "J1.9", "J2.3", "J2.9"} <= nets["3V3"]
    assert {
        f"{j}.{pin}" for j in ("J1", "J2") for pin in ("2", "4", "6", "8", "10")
    } <= nets["GND"]


def test_capture_checks_clean(kicad_libs: KiCadLibraries) -> None:
    issues = check(solved(capture(kicad_libs)), footprints=kicad_libs)
    assert [i for i in issues if i.severity is Severity.ERROR] == []
    assert {i.message for i in issues} == EXPECTED_NC_WARNINGS


def test_annotation_is_stable(kicad_libs: KiCadLibraries) -> None:
    circuit = capture(kicad_libs)
    first = annotate(circuit)
    assert annotate(circuit, prior=first).refs == first.refs


def test_netlist_matches_golden(kicad_libs: KiCadLibraries) -> None:
    circuit = solved(capture(kicad_libs))
    rendered = emit_netlist(apply_annotation(circuit, annotate(circuit)))
    assert rendered == GOLDEN.read_text(encoding="utf-8")


def test_netlist_byte_identical_across_runs(kicad_libs: KiCadLibraries) -> None:
    def render() -> str:
        circuit = solved(capture(kicad_libs))
        return emit_netlist(apply_annotation(circuit, annotate(circuit)))

    assert render() == render()


def _bypass_dut(board: Circuit, libraries: KiCadLibraries, threshold: float) -> str:
    """Extract the populated ring A path and watchdog from the flat node."""
    symbols = SimSymbols(libraries)
    switch = symbols.subckt("sn74lvc1g3157", ("a", "b1", "b2", "s", "vcc", "gnd"))
    dut = Circuit("bypass", symbols)
    # Flattened paths contain slashes, forbidden in a fresh capture.
    names = {name: f"n{i}" for i, name in enumerate(board.nets)}

    def net(ref: str, number: int) -> str:
        part = board.parts[ref]
        assert not part.dnp, ref
        wire = part.pin(number).net
        assert wire is not None, (ref, number)
        return names[wire.name]

    # Connect stimulus and probes to physical pins independently of net names.
    sw = "PHY1/SW1"
    terminals = {
        "upstream": net("J1", 5),
        "downstream": net("J2", 5),
        "ka": net("U1", 20),
        "tx": net("U1", 19),
        "brake": net("U1", 12),
        "select": net(sw, 6),
        "vdd": net("J1", 3),
        "0": net("J1", 2),
    }
    for wire in terminals.values():
        dut.port(wire)
    signals = set(dut.ports) - {terminals["vdd"], terminals["0"]}
    for part in board.parts.values():
        if part.dnp or part.symbol.ref not in {"Device:R", "Device:C", "Diode:BAT54S"}:
            continue
        wiring = {p.number: net(part.ref, int(p.number)) for p in part.pins}
        if part.ref.startswith("WD1/") or signals.intersection(wiring.values()):
            dut.layout_part(part, wiring)

    # datasheets/SN74LVC1G3157/notes/umw.md — S low joins 4 to 3.
    assert net(sw, 5) == terminals["vdd"]
    assert net(sw, 2) == terminals["0"]
    assert board.parts[sw].symbol.ref == "74xGxx:74LVC1G3157"
    assert board.parts["PHY1/BUF1"].dnp
    assert not board.parts["PHY1/Rsel"].dnp
    # Model the populated bridge at 1 mΩ. An ideal zero makes the
    # transient solve ill-conditioned at the select pin.
    bridge = dut.parts["PHY1/Rsel"]
    assert bridge.value == "0R"
    bridge.value = "1m"
    # An open can leave a switch terminal alone on its net.
    for number in range(1, 7):
        wire = net(sw, number)
        if wire not in dut.nets:
            dut.net(wire)
    dut.part(
        "Xsw",
        switch(
            a=net(sw, 4),
            b1=net(sw, 3),
            b2=net(sw, 1),
            s=net(sw, 6),
            vcc=net(sw, 5),
            gnd=net(sw, 2),
            params={"vth": str(threshold)},
        ),
    )
    model = Path(__file__).resolve().parents[1] / "circuits/lib/sn74lvc1g3157.spi"
    subckt = emit_spice(dut, models=SPICE_MODELS, includes=[f'"{model}"'])
    return f"{subckt}Xnode {' '.join(terminals)} bypass"


def _bypass_deck(dut: str, held: float | None) -> str:
    """Check the default, active insertion and recovery after one MCU fault."""
    # The dead MCU floats both outputs. A hung MCU freezes KA and leaves
    # TX driving the opposite data, exposing a switch stuck on the TX throw.
    resistance = "1T" if held is None else "50"
    # At a final rising edge Cp also discharges through the pump diode.
    # Sample 2 ms after this fault, 0.5 ms after a low or floating cut.
    sample = "5.5m" if held else "4m"
    return f"""* Ring A, always-on rail intact, nominal passive values
{dut}
Vdd vdd 0 3.3
Vup upstream 0 pulse(0 3.3 100u 10n 10n 300u 1m)
Rload downstream 0 100k
* Weak adverse bias exposes an open select bridge or missing bleed.
Rbias select vdd 3.3meg
Vpump strobe 0 pulse(0 3.3 500u 10n 10n 25u 50u)
Bka driver 0 V={{time < 3.5m ? V(strobe) : {held or 0}}}
Rka driver ka R={{time < 3.5m ? 50 : {resistance}}}
Btx opposite 0 V={{3.3 - V(upstream)}}
Rtx opposite tx R={{time < 3.5m ? 50 : {resistance}}}
.tran 1u 6.5m
.meas tran initial find v(select) at=200u
.meas tran boot find v(downstream) at=200u
.meas tran active find v(select) at=3.2m
.meas tran inserted find v(downstream) at=3.2m
.meas tran crossing when v(select)=0.99 td=3.5m fall=last
.meas tran released find v(select) at={sample}
.meas tran brake find v(brake) at={sample}
.meas tran high find v(downstream) at=6.2m
.meas tran low find v(downstream) at=5.5m
.end
"""


_BOOT = ("initial", "boot")
_VIL = 0.99
_VIH = 2.4


def _check_default(result: dict[str, float]) -> None:
    assert result["initial"] < _VIL, f"watchdog default high: {result}"
    assert result["boot"] > _VIH, f"ring A open at boot: {result}"


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
@pytest.mark.parametrize(
    "held", [None, 0.0, 3.3], ids=["dead", "hung-low", "hung-high"]
)
@pytest.mark.parametrize("threshold", [_VIL, _VIH])
def test_bypass_after_mcu_fault(
    kicad_libs: KiCadLibraries, held: float | None, threshold: float
) -> None:
    flat = solved(capture(kicad_libs)).flatten()
    deck = _bypass_deck(_bypass_dut(flat, kicad_libs, threshold), held)
    result = measure(
        deck,
        (*_BOOT, "active", "inserted", "crossing", "released", "brake", "high", "low"),
    )
    _check_default(result)
    assert result["active"] > _VIH, result
    assert result["inserted"] < _VIL, result
    delay_ms = 1e3 * result["crossing"] - 3.5
    limit_ms = 2.0 if held else 0.5
    assert 0 < delay_ms < limit_ms, result
    assert result["released"] < _VIL, result
    assert result["brake"] < _VIL, result
    assert result["high"] > _VIH, result
    assert result["low"] < _VIL, result


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
def test_open_bypass_fails(kicad_libs: KiCadLibraries) -> None:
    flat = solved(capture(kicad_libs)).flatten()
    flat.cut_net("PHY1/txa_sw", [flat.parts["PHY1/Rat"].pin(1)], name="open")
    deck = _bypass_deck(_bypass_dut(flat, kicad_libs, _VIL), None)
    with pytest.raises(AssertionError, match="ring A open at boot"):
        _check_default(measure(deck, _BOOT))


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
def test_inverted_watchdog_default_fails(kicad_libs: KiCadLibraries) -> None:
    flat = solved(capture(kicad_libs)).flatten()
    flat.parts["WD1/Rb"].dnp = True
    flat.part("Rup", R0603("47k", a="sel", b="3V3"))
    deck = _bypass_deck(_bypass_dut(flat, kicad_libs, _VIL), None)
    with pytest.raises(AssertionError, match="watchdog default high"):
        _check_default(measure(deck, _BOOT))
