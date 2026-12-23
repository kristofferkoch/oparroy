"""Screen single-ended routes on the filled four-layer CI board."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, TypedDict

from boards.ci.return_path import plane_crossings
from boards.ci.return_transfer import transfer_distances

if TYPE_CHECKING:
    import pcbnew

    from oparroy.dsl import LayoutRules

# Include both ends of the chain and all twelve inter-stage links.
SCAN_NETS = frozenset(
    {
        "srclk",
        "commit",
        "oe_n",
        "sdo",
        "sdi",
        *(f"PLANE/chain_t{i}" for i in range(8)),
        *(f"PLANE/chain_aux{i}" for i in range(3)),
        "PLANE/chain_obs0",
    }
)
SUPERVISOR_NETS = frozenset(
    {
        "USB_DP",
        "USB_DM",
        "SUP/usb_dp_r",
        "SUP/usb_dm_r",
        "SUP/xin",
        "SUP/xout",
        "SUP/xosc",
        *(f"SUP/qspi_{line}" for line in ("ss", "sclk", "sd0", "sd1", "sd2", "sd3")),
    }
)
ADC_NETS = frozenset(
    {"T6/F8_sclk", "T6/F8_sdata", "T6/F8_cs", "T6/F8_adc_in", "T6/F8_imeas"}
)
# A placement screening budget, not an emissions or impedance limit.
_TRANSFER_MM = 5.0


def _incomplete(board: pcbnew.BOARD, nets: set[str]) -> list[str]:
    """Require every pad on a signal to be in the same KiCad copper island."""
    pads = defaultdict(list)
    for pad in board.GetPads():
        if pad.GetNetname() in nets:
            pads[pad.GetNetname()].append(pad)
    connectivity = board.GetConnectivity()
    incomplete = []
    for net in sorted(nets):
        if len(pads[net]) < 2:  # noqa: PLR2004 — a signal needs two endpoints
            incomplete.append(net)
            continue
        reached = {
            item.m_Uuid.AsString()
            for item in connectivity.GetConnectedItems(pads[net][0])
        }
        if any(pad.m_Uuid.AsString() not in reached for pad in pads[net]):
            incomplete.append(net)
    return incomplete


class ReturnReport(TypedDict):
    """Separate coverage from findings so an unrouted signal cannot pass."""

    nets: list[str]
    incomplete: list[str]
    stitched_bridges: list[dict[str, object]]
    plane_crossings: list[dict[str, object]]
    transfer_limit_mm: float
    transfers: list[dict[str, object]]
    violations: int


def screen(board: pcbnew.BOARD, rules: LayoutRules) -> ReturnReport:
    """Report missing routes separately from defects on existing copper."""
    nets = set(SCAN_NETS | SUPERVISOR_NETS | ADC_NETS)
    capacitors = {
        rule.capacitor
        for rule in rules.decoupling
        if rule.supply_net == "3V3" and rule.ground_net == "GND"
    }
    capacitors.update(rules.stitching_capacitors)
    stitched: list[dict[str, object]] = []
    crossings = plane_crossings(board, nets, stitched=stitched)
    transfers = transfer_distances(board, nets, capacitors)
    for transfer in transfers:
        distance = transfer["distance_mm"]
        transfer["too_far"] = (
            not isinstance(distance, (float, int)) or distance > _TRANSFER_MM
        )
    return {
        "nets": sorted(nets),
        "incomplete": _incomplete(board, nets),
        "plane_crossings": crossings,
        "stitched_bridges": stitched,
        "transfer_limit_mm": _TRANSFER_MM,
        "transfers": transfers,
        "violations": len(crossings) + sum(bool(t["too_far"]) for t in transfers),
    }
