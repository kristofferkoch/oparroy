"""Standalone two-port trial for docs/x035-ac.md. Keep off release copper."""

from typing import ClassVar

from design.bins import C0603, R0603
from design.x035_ac_parts import fitted
from oparroy.dsl import Bat54s, Circuit, MultiUnitPart, Net, SymbolTable, TvsDiode


class _Buffer(MultiUnitPart):
    """Two noninverting channels and one supply unit."""

    symbol = "74xGxx:74LVC2G17"
    unit_pins: ClassVar[dict[int, dict[str, str]]] = {
        1: {"gate": "1", "out": "6"},
        2: {"gate": "3", "out": "4"},
        3: {"gnd": "2", "vcc": "5"},
    }
    default_value = "74LVC2G17GW,125"
    default_footprint = "Package_TO_SOT_SMD:SOT-363_SC-70-6"


def _bias(board: Circuit, vdd: Net, ground: Net, guard: Net) -> Net:
    bias = board.net("bias")
    for ref, symbol, value, cathode, anode in (
        ("D10", "Device:D_Schottky", "RB751V-40", guard, vdd),
        ("D11", "Device:D_Zener", "BZT52C3V9S", guard, ground),
    ):
        diode = board.part(
            ref, symbol=symbol, value=value, footprint="Diode_SMD:D_SOD-323"
        )
        board.connect(cathode, diode.pin(1))
        board.connect(anode, diode.pin(2))
    board.part("R11", R0603("3k3", a=guard, b=bias))
    board.part("R12", R0603("820", a=bias, b=ground))
    board.part("C3", C0603("100n", a=guard, b=ground))
    board.part("C4", C0603("100n", a=bias, b=ground))
    return bias


def capture(libs: SymbolTable) -> Circuit:
    """Expose the four node UART nets and the four cable contacts separately."""
    board = Circuit("x035-ac", libs)
    populate(board)
    return board


def populate(board: Circuit) -> None:
    """Place the fitted network in a fresh child circuit."""
    vdd, ground = board.port("VDD"), board.port("GND")
    guard = board.net("guard")
    bias = _bias(board, vdd, ground, guard)
    restore = board.part(
        "D9",
        symbol="Diode:BAT54A",
        value="LBAT54ALT1G",
        footprint="Package_TO_SOT_SMD:SOT-23",
    )
    board.connect(bias, restore.pin(3))
    pulls = board.part(
        "RN1",
        symbol="Device:R_Pack04",
        value="10k",
        footprint="Resistor_SMD:R_Array_Convex_4x0603",
        note="YC164-FR-0710KL, four isolated elements",
    )
    receiver, driver = (board.part(ref, _Buffer()) for ref in ("U1", "U2"))
    for i, chip in enumerate((receiver, driver), 1):
        board.connect(vdd, chip.unit(3).vcc)
        board.connect(ground, chip.unit(3).gnd)
        board.part(f"C{i}", C0603("100n", a=vdd, b=ground))

    # Left receives A and sends B. Right receives B and sends A.
    for i, (incoming, outgoing) in enumerate((("a", "b"), ("b", "a")), 1):
        tx, rx = board.port(f"tx_{outgoing}"), board.port(f"rx_{incoming}")
        launch = board.port(f"send_{outgoing}")
        far = board.port(f"receive_{incoming}")
        drive = board.net(f"drive_{outgoing}")
        plate, gate = board.net(f"plate_{incoming}"), board.net(f"gate_{incoming}")
        board.connect(tx, driver.unit(i).gate, pulls.pin(i))
        board.connect(vdd, pulls.pin(9 - i))
        board.connect(rx, receiver.unit(i).out, pulls.pin(i + 2))
        board.connect(ground, pulls.pin(7 - i))
        board.connect(drive, driver.unit(i).out)
        board.connect(gate, receiver.unit(i).gate, restore.pin(i))
        board.part(f"R{i}", R0603("150", a=drive, b=launch))
        board.part(f"R{i + 2}", R0603("470", a=far, b=plate))
        board.part(f"C{i + 4}", C0603("2n2", a=plate, b=gate))
        board.part(f"R{i + 4}", R0603("33k", a=gate, b=ground))
        for n, contact, pad in ((i, launch, drive), (i + 2, far, gate)):
            board.part(
                f"D{n}",
                TvsDiode(
                    a=contact,
                    b=ground,
                    value="PESD5V0U1BL,315",
                    footprint="Diode_SMD:D_SOD-882",
                ),
            )
            board.part(f"D{n + 4}", Bat54s(anode=ground, com=pad, cathode=guard))
    for ref, record in fitted(board).items():
        board.parts[ref].note = f"{record.name} ({record.lcsc})"
