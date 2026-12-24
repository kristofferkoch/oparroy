"""Check CI jig registration and electrical reach on routed copper."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pcbnew

if TYPE_CHECKING:
    from collections.abc import Iterator


# Fixed jig coordinates in mm, projected through the front. Keep independent
# of the generated tile poses so a moved or mirrored bank fails.
def _bank(*, ac: bool = False) -> Iterator[tuple[str, str, float, float, str]]:
    first, stride = (8, 11) if ac else (4, 7)
    for i in range(8):
        upper = i < 4  # noqa: PLR2004 — four tiles per bank
        ground_x = 37.5 + 55 * (i if upper else 7 - i)
        nets = (f"T{i}/3V3N", "GND", f"T{i}_sdi_clock", f"T{i}/swio")
        for j, net in enumerate(nets):
            x = ground_x + (j - 1) * (3 if upper else -3)
            yield (
                f"T{i}/TP{j + 1}",
                f"TP{first + stride * i + j}",
                x,
                29 if upper else 151,
                net,
            )


def _distance(point: pcbnew.VECTOR2I, box: pcbnew.BOX2I) -> float:
    lo, hi = box.GetOrigin(), box.GetEnd()
    dx = max(lo.x - point.x, point.x - hi.x, 0)
    dy = max(lo.y - point.y, point.y - hi.y, 0)
    return math.hypot(dx, dy) / 1e6


def jig_clearance(board: pcbnew.BOARD, refs: dict[str, str]) -> float:
    """Return the minimum free radius in mm across the local four-pin rows."""
    boxes = {
        fp.GetReference(): fp.GetBoundingBox(False, False)  # noqa: FBT003
        for fp in board.GetFootprints()
    }
    radius = math.inf
    for key, ref, x, y, net in _bank(ac="SUP/TPA1" in refs):
        if refs[key] != ref:
            raise ValueError(f"{key} must land on {ref}")
        pad = board.FindFootprintByReference(ref).FindPadByNumber("1")
        if (
            not pad.IsOnLayer(pcbnew.F_Mask)
            or not pad.IsOnLayer(pcbnew.F_Cu)
            or pcbnew.ToMM(pad.GetSize()) != (1.5, 1.5)
            or pcbnew.ToMM(pad.GetPosition()) != (x, y)
            or pad.GetNetname() != net
        ):
            raise ValueError(f"{ref} misses keyed {net} at {x}, {y}")
        pos = pad.GetPosition()
        radius = min(
            radius,
            *(_distance(pos, box) for name, box in boxes.items() if name != ref),
        )
    return radius


def check_jig_paths(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    """Trace contacts to the actual pin, including selector fanout and rails."""
    graph = board.GetConnectivity()

    def contact(key: str, net: str, targets: list[tuple[str, int]]) -> None:
        pad = board.FindFootprintByReference(refs[key]).FindPadByNumber("1")
        reached = {
            (p.GetParentFootprint().GetReference(), p.GetNumber())
            for p in graph.GetConnectedItems(pad)
            if isinstance(p, pcbnew.PAD) and p.GetNetname() == net
        }
        for name, number in targets:
            if pad.GetNetname() != net or (refs[name], str(number)) not in reached:
                raise ValueError(f"{key} misses {name}.{number} on {net}")

    contact("TPrun", "sup_run", [("SUP/U1", 26)])
    stages = [f"T{i}" for i in range(8)] + ["AUX0", "AUX1", "AUX2"]
    contact(
        "TPwatchOE", "oe_n", [("SUP/U1", 34), *((f"PLANE/{s}/U1", 13) for s in stages)]
    )
    # Seed 3 moves the upper two selector bits on the discrete board.
    select = ((2, 7), (2, 2), (1, 1)) if "SUP/RP1" in refs else ((2, 7), (2, 3), (1, 2))
    for bit, (stage, pin) in enumerate(select):
        first = 4 >> bit
        sinks = [
            (f"{tree}/SW{i}", 6)
            for tree in ("CLK", "SWIO", "DBG")
            for i in range(first, 2 * first)
        ]
        contact(
            f"TPwatch{bit}", f"swio_a{bit}", [(f"PLANE/AUX{stage}/U1", pin), *sinks]
        )
    contact("CLK_GATE/TPclk", "sdi_clock", [("CLK_GATE/SWC", 4)])
    contact("CLK_GATE/TPdata", "swio", [("CLK_GATE/SWD", 4)])
    contact(
        "CLK_GATE/TPenable", "sdi_enable", [("CLK_GATE/SWC", 6), ("CLK_GATE/SWD", 6)]
    )
    for i in range(8):
        for j, (net, pin) in enumerate(
            ((f"T{i}/3V3N", 6), ("GND", 7), (f"T{i}_sdi_clock", 1), (f"T{i}/swio", 28)),
            1,
        ):
            contact(f"T{i}/TP{j}", net, [(f"T{i}/CORE/U1", pin)])
