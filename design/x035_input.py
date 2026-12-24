"""One CI input tile with two AC links, local injection and the centre-band scan map."""

from design import x035_ac, x035_full
from design.node import TestPoint
from design.x035_ac_parts import PARTS
from design.x035_core import X035Symbols
from oparroy.dsl import Circuit, KiCadLibraries, check, raise_on_errors, solve

# Preserve the selected serial order. Some controls cross the cell boundary.
_PORTS = (
    "3V3",
    "GND",
    "3V3N",
    "sel",
    "swio",
    "T1_sdi_clock",
    "T1_reset",
    "T1_boot",
    "debug_tx",
    "POT_PWM",
    "POT_SEL",
    "BTN_B",
    "KA_CUT",
    "SHV_B",
    "T0_KA_CUT",
    "srclk",
    "commit",
    "oe_n",
    "PLANE_chain_t0",
    "PLANE_chain_t1",
    "SEG1_A",
    "SEG1_B",
    "SEG2_A",
    "SEG2_B",
)
_PAYLOAD = ("T1/RPA", "T1/RPB", "T1/FI1/RPF")
_UART = {"opa_p": "rx_a", "opa_p_b": "rx_b", "txa_drv": "tx_a", "txb_drv": "tx_b"}


def _local(name: str) -> str:
    local = name.removeprefix("T1/").replace("/", "_")
    return _UART.get(local, local)


def add_pack(board: Circuit) -> None:
    """Share one isolated pack between PWM and both switched button pulls."""
    part = PARTS.find("YC164-FR-0710KL")
    pack = board.part(
        "RN2",
        symbol=part.symbol,
        value=part.value,
        footprint=part.footprint,
        note=f"{part.name} ({part.lcsc}), spare 4-5",
    )
    for i, (a, b) in enumerate(
        (("H1_filt", "POT_PWM"), ("btn_a", "3V3N"), ("btn_b", "3V3N")), 1
    ):
        board.connect(board.nets[a], pack.pin(i))
        board.connect(board.nets[b], pack.pin(9 - i))


def capture(libs: KiCadLibraries, *, packed: bool = False) -> Circuit:
    """Cut the first input cell out of the fixture and replace its entire PHY."""
    fixture = x035_full.capture(libs)
    board = Circuit("x035-input", X035Symbols(libs))
    for port in _PORTS:
        board.port(port)
    for path, part in fixture.parts.items():
        if not path.startswith(("T1/", "PLANE/T1/", "PLANE/R_T1_")) and path not in {
            "ViaC11",
            "ViaC29",
        }:
            continue
        if path.startswith("T1/PHY1/") or (packed and path in _PAYLOAD):
            continue
        board.layout_part(
            part,
            {
                pin.number: _local(pin.net.name)
                for pin in part.pins
                if pin.net and pin.net.name != "T1/buzzer"
            },
        )
    if packed:
        add_pack(board)
    nets = board.nets
    board.instance(
        "AC",
        x035_ac.populate,
        VDD=nets["3V3N"],
        GND=nets["GND"],
        rx_a=nets["rx_a"],
        rx_b=nets["rx_b"],
        tx_a=nets["tx_a"],
        tx_b=nets["tx_b"],
        receive_a=nets["SEG1_A"],
        send_b=nets["SEG1_B"],
        send_a=nets["TX_A#a"],
        receive_b=nets["RX_B#a"],
    )
    for i, name in enumerate(("SEG1_A", "SEG1_B", "TX_A#a", "RX_B#a"), 1):
        board.part(f"TPA{i}", TestPoint(name, p=nets[name]))
    flat = board.flatten()
    raise_on_errors(solve(flat).issues)
    raise_on_errors(check(flat, footprints=libs))
    return flat
