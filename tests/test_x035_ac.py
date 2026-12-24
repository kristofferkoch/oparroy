"""Check actual pad order including the independent resistor elements."""

from design.x035_ac import capture
from oparroy.dsl import KiCadLibraries, check, raise_on_errors, solve


def test_ac_interface(kicad_libs: KiCadLibraries) -> None:
    board = capture(kicad_libs)
    raise_on_errors(solve(board).issues)
    raise_on_errors(check(board, footprints=kicad_libs))

    def path(ref: str, value: str, *nets: str) -> None:
        part = board.parts[ref]
        assert part.value == value
        assert not part.dnp
        for i, name in enumerate(nets, 1):
            assert part.pin(i).net is board.nets[name], (ref, i)

    path("RN1", "10k", "tx_b", "tx_a", "rx_a", "rx_b", "GND", "GND", "VDD", "VDD")
    path("U1", "74LVC2G17GW,125", "gate_a", "GND", "gate_b", "rx_b", "VDD", "rx_a")
    path("U2", "74LVC2G17GW,125", "tx_b", "GND", "tx_a", "drive_a", "VDD", "drive_b")
    path("D9", "LBAT54ALT1G", "gate_a", "gate_b", "bias")
    path("D10", "RB751V-40", "guard", "VDD")
    path("D11", "BZT52C3V9S", "guard", "GND")
    path("R11", "3k3", "guard", "bias")
    path("R12", "820", "bias", "GND")
    for i, supply in enumerate(("VDD", "VDD", "guard", "bias"), 1):
        path(f"C{i}", "100n", supply, "GND")
    for i, side in enumerate(("a", "b"), 1):
        path(f"R{i + 2}", "470", f"receive_{side}", f"plate_{side}")
        path(f"C{i + 4}", "2n2", f"plate_{side}", f"gate_{side}")
        path(f"R{i + 4}", "33k", f"gate_{side}", "GND")
        path(f"R{3 - i}", "150", f"drive_{side}", f"send_{side}")
    for i, (line, pad) in enumerate(
        (
            ("send_b", "drive_b"),
            ("send_a", "drive_a"),
            ("receive_a", "gate_a"),
            ("receive_b", "gate_b"),
        ),
        1,
    ):
        path(f"D{i}", "PESD5V0U1BL,315", line, "GND")
        path(f"D{i + 4}", "BAT54S", "GND", "guard", pad)
