"""Protected X035 with isolated scan inputs and 1 MHz serial RC delays."""

from design import x035_efuse
from design.parts_db import R0R
from oparroy.dsl import Capacitor, Circuit, KiCadLibraries, Resistor

R = "Resistor_SMD:R_0402_1005Metric"
C = "Capacitor_SMD:C_0402_1005Metric"
STAGES = (*(f"AUX{i}" for i in range(3)), *(f"T{i}" for i in range(8)))
BANKS = {
    "north": (
        "CLK/SW4",
        "CLK/SW5",
        "CLK/SW6",
        "DBG/SW4",
        "SWIO/SW4",
        "SWIO/SW5",
        "SWIO/SW6",
    ),
    "south": ("CLK/SW7", "DBG/SW5", "DBG/SW6", "DBG/SW7", "SWIO/SW7"),
    "middle": tuple(f"{root}/SW{i}" for root in ("CLK", "DBG", "SWIO") for i in (2, 3)),
}


def _r(board: Circuit, key: str, value: str, a: str, b: str) -> None:
    board.part(key, Resistor(value, a=a, b=b, footprint=R), note="1%")


def _isolate(board: Circuit, key: str, ref: str, number: int, value: str) -> None:
    pin = board.parts[ref].pin(number)
    net = pin.net
    if not net:
        raise ValueError(ref)
    board.cut_net(net, [pin], name=key)
    _r(board, key, value, net.name, key)


def capture(libs: KiCadLibraries) -> Circuit:
    """Keep upstream pulls and test points and drive three distinct select trees."""
    board = x035_efuse.capture(libs)
    for name in STAGES:
        for number, kind, value in (
            (11, "clk", "150"),
            (12, "latch", "330"),
            (13, "clear", "330"),
        ):
            _isolate(board, f"Zd_{kind}_{name}", f"PLANE/{name}/U1", number, value)
    _isolate(board, "Zd_guard", "Zguard", 13, "330")
    for name in (*STAGES, "OBS1"):
        pin = board.parts[f"PLANE/{name}/U1"].pin(9)
        net = pin.net
        if not net or not net.name.startswith("PLANE/chain_"):
            raise ValueError(name)
        key = f"Zd_data_{name}"
        board.cut_net(net, [pin], name=key)
        _r(board, key, "1k", key, net.name)
        board.part(
            f"Zd_cap_{name}",
            Capacitor("82p", a=net.name, b="GND", footprint=C),
            note="C0G 5%",
        )
    _buffers(board)
    for i in range(11):
        board.part(
            f"Zd_return{i}",
            Capacitor("100n", a="3V3", b="GND", footprint=C),
            note="X7R 10 V return transfer",
        )
    board.cut_net("rclr_n", [board.parts["Xinhibit"].pin(8)], name="Zd_rclr_src")
    _r(board, "Zd_rclr_src", "100", "Zd_rclr_src", "rclr_n")
    # Split between the two probe sites. Keep each clamp with its tile.
    for lane in "AB":
        net = board.nets[f"SEG7_{lane}"]
        remote = [pin for pin in net.pins if pin.part.ref.startswith("T7/")]
        other = f"SEG7_{lane}_T7"
        board.cut_net(net, remote, name=other)
        board.part(f"Zlink7{lane}", R0R("0R", a=other, b=net.name))
    for i in range(2):
        ref = f"PLANE/OBS{i}/U1"
        board.parts[ref].value = "SN74HCS165DR"
        board.parts[ref].note = "TI Schmitt inputs C2864745"
        for pin in (3, 4, 5, 6, 11, 12, 13, 14):
            _isolate(board, f"Zobs{i}_{pin}", ref, pin, "10k")
    return board


def _buffers(board: Circuit) -> None:
    for bank, refs in BANKS.items():
        line = "swio_a1" if bank == "middle" else "swio_a0"
        board.cut_net(line, [board.parts[k].pin(6) for k in refs], name=bank)
        board.net("drive_" + bank)
        _r(board, "Zd_source_" + bank, "47", "drive_" + bank, bank)
        for ref in refs:
            _isolate(board, "Zd_" + ref.replace("/", "_"), ref, 6, "220")
    for root in ("CLK", "DBG", "SWIO"):
        _isolate(board, f"Zd_{root}_SW1", f"{root}/SW1", 6, "150")
    for i, outs in enumerate((("drive_north", "drive_south"), ("drive_middle", None))):
        net = f"swio_a{i}"
        buf = board.part(
            f"Zd_buf{i}",
            symbol="74xGxx:74LVC2G17",
            value="74LVC2G17GW,125",
            footprint="Package_TO_SOT_SMD:SOT-363_SC-70-6",
            note="Nexperia C80500",
        )
        for num, target in enumerate(
            (net, "GND", net if i == 0 else "GND", outs[1], "3V3", outs[0]), 1
        ):
            if target:
                board.connect(board.nets[target], buf.pin(num))
        board.part(
            f"Zd_bypass{i}",
            Capacitor("100n", a="3V3", b="GND", footprint=C),
            note="X7R 10 V",
        )
