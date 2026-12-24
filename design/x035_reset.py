"""Trial one TBD62083AFNG for all eight independent CI resets."""

from pathlib import Path

from design import x035_program
from design.x035_core import X035Symbols
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries, PinType, Symbol, SymbolPin

# Pin explanations and clamp wiring in datasheets/TBD62083A/notes/facts.md.
_PINS = (
    *(SymbolPin(str(i), f"I{i}", PinType.INPUT) for i in range(1, 9)),
    SymbolPin("9", "GND", PinType.POWER_IN),
    SymbolPin("10", "COMMON", PinType.PASSIVE),
    *(SymbolPin(str(i), f"O{19 - i}", PinType.OPEN_COLLECTOR) for i in range(11, 19)),
)
_DRIVER = Symbol("Driver_Oparroy", "TBD62083AFNG", _PINS, common_pins=_PINS)


class _Symbols(X035Symbols):
    def lookup(self, ref: str) -> Symbol:
        return _DRIVER if ref == _DRIVER.ref else super().lookup(ref)


# In driver input order, physical scan stage and output pad, then target.
CHANNELS = (
    ("AUX2", 3, 0),
    ("AUX2", 4, 1),
    ("AUX2", 5, 2),
    ("AUX2", 6, 3),
    ("T0", 5, 4),
    ("T6", 7, 7),
    ("T4", 3, 5),
    ("T6", 5, 6),
)


def controls(
    libs: KiCadLibraries, name: str, channels: tuple[tuple[str, int, int], ...]
) -> Circuit:
    """Replace only unused parallel outputs. Keep PC3 contacts and local bias."""
    base = x035_program.capture(libs)
    board = Circuit(name, _Symbols(libs))
    replace = {
        (f"PLANE/{stage}/U1", str(pin)): f"T{tile}/RESET_ASSERT"
        for stage, pin, tile in channels
    }
    for ref, part in base.parts.items():
        wiring = {p.number: p.net.name for p in part.pins if p.net}
        for pin, net in wiring.items():
            if (ref, pin) in replace:
                if not net.startswith("PLANE/") or "_spare" not in net:
                    raise ValueError(f"occupied scan output {ref}.{pin}")
                wiring[pin] = replace[ref, pin]
        board.layout_part(part, wiring)
    return board


def capture(libs: KiCadLibraries) -> Circuit:
    """Fit the shared octal sink."""
    board = controls(libs, "ac-reset", CHANNELS)
    driver = board.part(
        "Xreset",
        symbol=_DRIVER.ref,
        value=_DRIVER.name,
        footprint="Package_SO:SSOP-18_4.4x6.5mm_P0.65mm",
    )
    board.connect(board.nets["GND"], driver.pin(9))
    # COMMON stays open. Never join the switched rails.
    for channel, (_, _, tile) in enumerate(CHANNELS, 1):
        board.connect(board.nets[f"T{tile}/RESET_ASSERT"], driver.pin(channel))
        board.connect(board.nets[f"T{tile}_reset"], driver.pin(19 - channel))
    return board


def placement(board: Circuit) -> dict[str, Pose]:
    """Keep the driver below the selector bank and clear of U39."""
    return {**x035_program.placement(board), "Xreset": (83, 118.7, 0)}


def placement_board(directory: Path) -> Path:
    """Generate netlist, placement and matching frame with reset controls."""
    board = capture(KiCadLibraries.from_env())
    return x035_program.emit(
        directory, board, placement(board), "boards.ci.x035_reset_route"
    )
