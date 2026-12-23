"""Front-side CI peripheral sites around the two rows of G8R6 clusters."""

from __future__ import annotations

from design.ci_board import INPUT_TILES, TILE_COUNT
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_array import placement as clusters
from design.x035_tile import CELL_MM, Pose

# Coordinates in a top-row cell. Keep the two paths in parallel rows
# on the upstream side. Leave the probe strip and LED bank accessible.
_COMMON: dict[str, Pose] = {
    "PHY1/Rar": (4, 26, 0),
    "PHY1/Rbr": (4, 31, 0),
    "PHY1/SW1": (10, 26, 0),
    "PHY1/BUF1": (10, 31, 0),
    "PHY1/Rat": (16, 26, 0),
    "PHY1/Rbt": (16, 31, 0),
    "PHY1/Rsel": (10, 35, 0),
    "WD1/D1": (5, 38, 0),
    "WD1/Cp": (10, 38, 0),
    "WD1/Cs": (15, 38, 0),
    "WD1/Rs": (10, 41, 0),
    "WD1/Rb": (15, 41, 0),
    "FI1/QPW": (34, 24, 0),
    "FI1/RPW": (34, 27, 0),
}
_BOUNDARY: dict[str, Pose] = {
    "J1": (4, 13, 90),
    "PHY1/Dar": (2.25, 22, 0),
    "PHY1/Dbt": (6, 22, 0),
    "FI1/SWWD": (40, 38, 0),
    "FI1/RWD": (40, 42, 0),
}
_INPUT: dict[str, Pose] = {
    "POT1": (4, 7, 0),
    "SWA": (28, 8, 0),
    "SWB": (44, 8, 0),
    "RSP": (13, 19, 0),
    "RSA": (26, 14, 0),
    "RSB": (42, 14, 0),
    "RPA": (30, 14, 0),
    "RPB": (46, 14, 0),
    "FI1/SWPOT": (21, 8, 0),
    "FI1/CPF": (21, 12, 0),
    "FI1/RPF": (21, 15, 0),
    "FI1/QBA": (35, 8, 0),
    "FI1/QBB": (51, 8, 0),
    "FI1/RBA": (35, 14, 0),
    "FI1/RBB": (51, 14, 0),
}
_OUTPUT: dict[str, Pose] = {"BZ1": (42, 9, 0), "RBZ": (42, 18, 0)}
# Each shorting switch faces the resistor in its branch.
_FAULTS: dict[str, Pose] = {
    "FI1/SWAB": (40, 22, 0),
    "FI1/SWAG": (46, 22, 0),
    "FI1/RAG": (52, 22, 0),
    "FI1/SWBB": (40, 30, 0),
    "FI1/SWBG": (46, 30, 0),
    "FI1/RBG": (52, 30, 0),
    "FI1/SWAV": (46, 26, 0),
    "FI1/RAV": (52, 26, 0),
    "FI1/SWBV": (46, 34, 0),
    "FI1/RBV": (52, 34, 0),
    "FI1/SWKA": (46, 38, 0),
    "FI1/RKA": (52, 38, 0),
}
_MEASURE: dict[str, Pose] = {
    "FI1/RSH": (39, 24, 0),
    "FI1/UIM": (43, 24, 0),
    "FI1/CIM": (46.5, 24.5, 90),
    "FI1/RFC": (44, 28, 0),
    "FI1/CFC": (41.975, 32.175, 90),
    "FI1/UAD": (45, 32, 0),
    "FI1/CAD1": (41, 35, 0),
    "FI1/CAD2": (45, 35, 0),
    "FI1/RCS": (50, 31, 0),
}
_PULLS = ("BRK_A", "SHG_A", "SHV_A", "BRK_B", "SHG_B", "SHV_B", "KA_CUT")


def _cell(tile: int) -> dict[str, Pose]:
    parts = _COMMON.copy()
    if tile == MEASUREMENT_TILE:
        parts.update(_MEASURE)
    else:
        parts.update(_FAULTS)
        parts.update(_INPUT if tile in INPUT_TILES else _OUTPUT)
    if tile == 0:
        parts.update(_BOUNDARY)
    root = f"T{tile}"
    sites = {f"{root}/{part}": pose for part, pose in parts.items()}
    # The 595 faces the centre band. Put C1.1 next to U1.16 (VCC).
    sites[f"PLANE/{root}/U1"] = (7, 48, 0)
    sites[f"PLANE/{root}/C1"] = (12.75, 43.55, 0)
    if tile != MEASUREMENT_TILE:
        for i, bit in enumerate(_PULLS):
            sites[f"PLANE/R_{root}_{bit}"] = (15 + 4.5 * i, 49, 90)
    return sites


def placement() -> dict[str, Pose]:
    """Orient peripheral sites with the MCU, retaining the front copper side."""
    anchors = clusters()
    sites = {}
    for tile in range(TILE_COUNT):
        cx, cy, angle = anchors[f"T{tile}/CORE/U1"]
        sign = -1 if angle else 1
        for path, (x, y, rotation) in _cell(tile).items():
            sites[path] = (
                cx + sign * (x - CELL_MM / 2),
                cy + sign * (y - CELL_MM / 2),
                (angle + rotation) % 360,
            )
    return sites
