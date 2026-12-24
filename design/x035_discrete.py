"""All-0603 UART and input pulls for the AC fixture routing candidate."""

from design import x035_ac_board as ac
from design import x035_band, x035_full
from design.bins import R0603
from design.x035_core import X035Symbols
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries

# Element numbers match the four isolated pairs in the comparison capture.
_TOP_ANGLE = 180
_PULLS: tuple[Pose, ...] = (
    (20.5, 30.9, 90),
    (22.3, 30.9, 90),
    (20.5, 22.6, 90),
    (19.1, 26.8, -90),
)


def capture(source: Circuit, libs: KiCadLibraries) -> Circuit:
    """Expand each UART pack into independent TX pull-ups and RX pull-downs."""
    singles = ac.capture(source, libs, packed=False)
    board = Circuit("ac-discrete", X035Symbols(libs))
    harness = Circuit("harness", X035Symbols(libs))
    for unit in ac.UNITS:
        harness.instance(
            unit,
            _pulls,
            **{
                f"{end}{i}": harness.port(f"{unit}_{end}{i}")
                for end in "ab"
                for i in range(1, 5)
            },
        )
    flat = harness.flatten()
    for key, part in singles.parts.items():
        wiring = {p.number: p.net.name for p in part.pins if p.net}
        if key.endswith("/AC/RN1"):
            unit = key.split("/")[0]
            for i in range(1, 5):
                board.layout_part(
                    flat.parts[f"{unit}/RP{i}"],
                    {"1": wiring[str(i)], "2": wiring[str(9 - i)]},
                )
        else:
            board.layout_part(part, wiring)
    return board


def _pulls(cell: Circuit) -> None:
    for i in range(1, 5):
        cell.part(f"RP{i}", R0603("10k", a=cell.port(f"a{i}"), b=cell.port(f"b{i}")))


def placement(board: Circuit) -> dict[str, Pose]:
    """Rotate the pulls with the MCU and the interface."""
    sites = ac.placement(board)
    # Put both external clamps ahead of the probe and resistor branches.
    sites.update(
        {
            "T0/AC/D1": (15.7, 31.5, 180),
            "T0/AC/R3": (13.9, 33.65, 0),
            "T0/TPA2": (10, 34.8, 0),
        }
    )
    for unit in ac.UNITS:
        x, y, angle = sites.pop(f"{unit}/AC/RN1")
        sign = 1 if angle == _TOP_ANGLE else -1
        sites[f"{unit}/AC/D9"] = (x - 5.05 * sign, y - 4.2 * sign, angle)
        for i, (u, v, r) in enumerate(_PULLS, 1):
            sites[f"{unit}/RP{i}"] = (
                x + sign * (u - 21.3),
                y + sign * (v - 31),
                angle - 180 + r,
            )
    return sites


# Centre band, seed 3. Keep generation independent of the stochastic search.
ROWS = (
    (
        "AUX2",
        (
            "T7/POT_SEL T5/POT_SEL swio_a1 PLANE/aux2_spare7 "
            "PLANE/t6_spare2 PLANE/t6_spare3 PLANE/t6_spare4 swio_a0"
        ),
    ),
    ("T7", "T7/PWR T7/BRK_B T7/BTN_A T7/BTN_B T7/SHG_A T7/BRK_A T7/SHV_A T7/SHV_B"),
    (
        "AUX0",
        (
            "SUP/BRK_B T7/KA_CUT T7/SHG_B SUP/SHV_A "
            "SUP/BRK_A SUP/SHV_B SUP/SHG_A SUP/SHG_B"
        ),
    ),
    (
        "T0",
        "T0/PWR T0/BRK_A T0/SHV_B T0/SHV_A T0/SHG_A PLANE/t6_spare5 T0/BRK_B T0/SHG_B",
    ),
    ("T1", "T1/PWR T1/BTN_A T1/SHG_B T1/SHV_A T1/SHG_A T1/BRK_A T1/BRK_B T0/KA_CUT"),
    ("T2", "T2/BRK_B T1/BTN_B T2/PWR T1/KA_CUT T2/SHG_A T2/BRK_A T2/SHV_A T1/SHV_B"),
    (
        "AUX1",
        (
            "T1/POT_SEL swio_a2 T0/WD_DEFEAT T2/SHG_B "
            "T2/KA_CUT T3/POT_SEL T3/SHG_B T3/SHV_B"
        ),
    ),
    ("T3", "T3/SHG_A T2/SHV_B T3/BTN_A T3/BTN_B T3/PWR T3/BRK_A T3/SHV_A T3/BRK_B"),
    (
        "T4",
        (
            "T4/PWR T4/SHG_A PLANE/t6_spare1 PLANE/t6_spare7 "
            "T4/SHV_A T4/BRK_A T4/BRK_B T3/KA_CUT"
        ),
    ),
    ("T5", "T5/PWR T4/SHG_B T4/KA_CUT T4/SHV_B T5/SHG_A T5/BRK_A T5/BRK_B T5/SHV_A"),
    (
        "T6",
        (
            "T6/PWR T5/BTN_B T5/SHG_B T5/BTN_A T5/SHV_B "
            "PLANE/aux2_spare6 T5/KA_CUT PLANE/t6_spare6"
        ),
    ),
    ("OBS1", "T4/sel T5/3V3N T7/3V3N T3/3V3N T7/sel T6/sel T6/3V3N T5/sel"),
    ("OBS0", "T0/3V3N T1/3V3N T2/3V3N T4/3V3N T3/sel T2/sel T1/sel T0/sel"),
)
ORDER = tuple(stage for stage, _ in ROWS)


def selected(libs: KiCadLibraries) -> Circuit:
    """Apply the routed assignment to the discrete physical capture."""
    board = capture(x035_full.capture(libs), libs)
    return x035_band.remap(board, libs, board.name, ORDER, x035_band.pin_map(ROWS))
