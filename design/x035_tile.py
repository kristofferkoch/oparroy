"""Front-side X035 local placement in a 55 mm CI cell, before routing."""

from __future__ import annotations

CELL_MM = 55.0
# A straight probe row with margin between the 2.59 mm test-point courtyards.
PROBE_PITCH_MM = 3.0

type Pose = tuple[float, float, float]


def placement(*, bottom: bool = False) -> dict[str, Pose]:
    """Map local X035Node paths to cell-relative x, y (mm) and KiCad degrees.

    Rotate the complete cluster for the return row. Never mirror the land
    pattern or change the order of the contacts relative to the MCU.
    """
    center = CELL_MM / 2
    parts: dict[str, Pose] = {
        "CORE/U1": (center, center, 0),
        # Pin 1 of each capacitor faces up alongside VDD (6), then GND (7).
        "C1": (22.7, 26.865, -90),
        "C2": (20.7, 26.865, -90),
        "Rboot": (22.7, 23.25, -90),
        "SL1/Rp": (21.5, 35, -90),
        "SL1/Rw": (25.5, 35, -90),
        "SL1/Rs": (29.5, 35, -90),
        "SL1/Dp": (21.5, 40, 90),
        "SL1/Dw": (25.5, 40, 90),
        "SL1/Du": (29.5, 40, 90),
        "SL1/Dd": (33.5, 40, -90),
    }
    # Group reference, ground, clock and data on consecutive pads.
    for offset, number in enumerate((5, 6, 1, 2, 3, 4, 7), start=-3):
        parts[f"TP{number}"] = (center + offset * PROBE_PITCH_MM, 19, 0)
    if bottom:
        return {
            key: (CELL_MM - x, CELL_MM - y, (angle + 180) % 360)
            for key, (x, y, angle) in parts.items()
        }
    return parts
