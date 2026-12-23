"""Check the G8R6 package independently of the GPIO allocator."""

import os
from pathlib import Path

import pytest

from design import x035_core, x035_pins
from oparroy.dsl import (
    Circuit,
    DefinitionError,
    KiCadLibraries,
    PinType,
    check,
    emit_netlist,
    parse_board,
    raise_on_errors,
)


def test_physical_package(kicad_libs: KiCadLibraries) -> None:
    core = x035_core.capture(kicad_libs)
    raise_on_errors(check(core, footprints=kicad_libs))
    device = core.parts["U1"]
    # datasheets/CH32X035/notes/ports.md#g8r6-package-and-payload
    names = [
        "PC19",
        "PC16/PC11",
        "PC17/PC10",
        "PA12/PC14",
        "PA13/PC15",
        "VDD",
        "GND",
        "PC3",
        "PA0",
        "PA1",
        "PA2",
        "PA3",
        "PA6",
        "PB0",
        "PA4",
        "PA5",
        "PA7",
        "PB3",
        "PB4",
        "PB1/PB5",
        "PB6",
        "PB7",
        "PB8",
        "PB9",
        "PB10",
        "PB11",
        "PB12",
        "PC18",
    ]
    assert [(p.number, p.name) for p in device.pins] == [
        (str(i), name) for i, name in enumerate(names, 1)
    ]
    assert {p.name for p in device.pins if p.type == PinType.POWER_IN} == {"VDD", "GND"}
    assert device.value == "CH32X035G8R6"
    footprint = "QSOP-28_3.9x9.9mm_P0.635mm"
    assert device.footprint == f"Package_SO:{footprint}"
    stock = Path(os.environ["OPARROY_KICAD_FOOTPRINT_DIR"]) / "Package_SO.pretty"
    text = (stock / f"{footprint}.kicad_mod").read_text(encoding="utf-8")
    placed = text.rstrip()[:-1] + "(at 0 0))"
    (land,) = parse_board(f"(kicad_pcb (layers) {placed})").footprints
    assert sorted(p.number for p in land.pads) == sorted(p.number for p in device.pins)


def test_parent_ports_and_flat_netlist(kicad_libs: KiCadLibraries) -> None:
    pins = {
        "VDD": 6,
        "GND": 7,
        "boot": 3,
        "reset": 8,
        "sdi_clock": 1,
        "sdi_data": 28,
        "debug_tx": 25,
        "tx_b": 11,
        "rx_a": 12,
        "tx_a": 18,
        "rx_b": 19,
        "led_working": 15,
        "led_segments": 16,
        "pot": 10,
        "buzzer": 24,
        "button_a": 13,
        "button_b": 17,
    }
    symbols = x035_core.X035Symbols(kicad_libs)
    assert symbols.lookup("Device:R") == kicad_libs.lookup("Device:R")
    parent = Circuit("test", symbols)
    parent.instance(
        "CORE", x035_core.X035Core(), **{name: parent.port(name) for name in pins}
    )
    flat = parent.flatten()
    assert set(flat.ports) == set(pins)
    for name, number in pins.items():
        (pin,) = flat.ports[name].pins
        assert pin.part.ref == "CORE/U1"
        assert pin.number == str(number)
    netlist = emit_netlist(parent)
    assert '(value "CH32X035G8R6")' in netlist
    assert '(footprint "Package_SO:QSOP-28_3.9x9.9mm_P0.635mm")' in netlist
    assert netlist.count('(node (ref "CORE/U1")') == len(pins)


def test_no_double_wiring(kicad_libs: KiCadLibraries) -> None:
    board = Circuit("fixture", x035_core.X035Symbols(kicad_libs))
    vdd, gnd = board.port("VDD"), board.port("GND")
    with pytest.raises(DefinitionError, match="package pin 20"):
        x035_core.Ch32x035g8r6(vdd=vdd, gnd=gnd, gpio={"PB1": vdd, "PB5": gnd})


def test_invalid_map_cannot_emit(
    kicad_libs: KiCadLibraries, monkeypatch: pytest.MonkeyPatch
) -> None:
    allocation = x035_pins.capture()
    allocation.request("extra")
    allocation.bind(extra="PC10")
    monkeypatch.setattr(x035_core, "allocate", lambda: allocation)
    with pytest.raises(DefinitionError, match="reserved"):
        x035_core.capture(kicad_libs)
