"""Check AC interface wiring and ideal UART framing after a break."""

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


def _frame(byte: int) -> str:
    return "0" + f"{byte:08b}"[::-1] + "1"


def test_balanced_marker() -> None:
    """Exclude long runs and false markers, including across character boundaries."""
    ones = 4
    codes = {
        _frame(x) for x in range(256) if x.bit_count() == ones and x not in (0x0F, 0xF0)
    }
    marker = _frame(0xE8)
    assert marker in codes
    assert _frame(0x55) in codes
    assert len(codes) == 64 + 4
    for first in codes:
        assert "00000" not in first
        assert "11111" not in first
        for second in codes:
            assert marker not in (first + second)[1:-1]
    # Restoring the excluded byte creates a false start five bits into a pair.
    assert (_frame(0x0F) * 2)[5:15] == marker


def _acquires(
    extra_high: int, listening: int, *, miss_first_high: bool = False
) -> bool:
    """Ideal 8N1. Start on a falling edge and rearm after sampling the stop."""
    training = _frame(0x55) * 8 + "1" * extra_high
    marker = _frame(0xE8)
    wire = training + marker + _frame(0x17)
    if miss_first_high:
        wire = "00" + wire[2:]
    # RX rests low after silence. The first transmitted start has no edge.
    ready = listening
    for bit in range(1, len(training) + 1):
        if bit >= ready and wire[bit - 1 : bit + 1] == "10":
            if bit == len(training):
                return wire[bit : bit + 10] == marker
            ready = bit + 10
    return False


def test_marker_after_break() -> None:
    """Give even a receiver that starts at the last training low time to rearm."""
    assert not _acquires(0, 0)
    assert not _acquires(7, 78)
    assert all(_acquires(8, start) for start in range(80))
    assert all(_acquires(8, start, miss_first_high=True) for start in range(80))
