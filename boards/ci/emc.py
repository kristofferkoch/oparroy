"""Screen single-ended routes on the filled four-layer CI board."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict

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
# OBS0 drives SDI in the centre-band order, so OBS1 names the other link.
X035_SCAN_NETS = (SCAN_NETS - {"PLANE/chain_obs0"}) | {"PLANE/chain_obs1"}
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
    plane_model: NotRequired[dict[str, object]]


def screen(board: pcbnew.BOARD, rules: LayoutRules) -> ReturnReport:
    """Report missing routes separately from defects on existing copper."""
    nets = set(SCAN_NETS | SUPERVISOR_NETS | ADC_NETS)
    capacitors = {
        rule.capacitor
        for rule in rules.decoupling
        if rule.supply_net == "3V3" and rule.ground_net == "GND"
    }
    capacitors.update(rules.stitching_capacitors)
    return _screen(board, nets, capacitors)


def _local_nets(prefix: str) -> set[str]:
    return {
        f"{unit}/AC/{prefix}_{side}"
        for unit in ("SUP", *(f"T{i}" for i in range(8)))
        for side in "ab"
    }


def _contact_nets(board: pcbnew.BOARD, *, receive: bool = False) -> set[str]:
    """Follow the series resistors to cable contacts on either side of breaks."""
    sources = _local_nets("plate" if receive else "drive")
    value, local, contact = ("470", "2", "1") if receive else ("150", "1", "2")
    contacts = {}
    for fp in board.GetFootprints():
        if fp.GetValue() == value:
            source = fp.FindPadByNumber(local).GetNetname()
            if source in sources:
                contacts[source] = fp.FindPadByNumber(contact).GetNetname()
    nets = set(contacts.values())
    if len(nets) != len(sources) or "" in nets:
        raise ValueError("missing or shared AC contacts")
    return nets


def _check_limit(*, cables_only: bool, limit: float | None, sweep: bool) -> None:
    if sweep and not cables_only:
        raise ValueError("--return-sweep requires --cables-only")
    if limit is not None and (
        not cables_only or not math.isfinite(limit) or limit <= 0
    ):
        raise ValueError(
            "--max-return-ohm requires --cables-only and a positive finite limit"
        )


def screen_x035(
    board: pcbnew.BOARD,
    *,
    contacts_only: bool = False,
    cables_only: bool = False,
    max_return_ohm: float | None = None,
    sweep: bool = False,
) -> ReturnReport:
    """Include branch clocks and debug links, even when an endpoint is missing."""
    _check_limit(cables_only=cables_only, limit=max_return_ohm, sweep=sweep)
    nets = set(X035_SCAN_NETS | SUPERVISOR_NETS | ADC_NETS)
    branches = {
        f"{net}_{end}" for net in ("srclk", "commit") for end in ("src", 1, 2, 3, 4)
    }
    if any(board.FindNet(name) for name in branches):
        nets.update(branches)
    if any(fp.GetValue() == "TBD62083AFNG" for fp in board.GetFootprints()) or any(
        board.FindNet(f"T{i}/RESET_ASSERT") for i in range(8)
    ):
        nets.update(
            name for i in range(8) for name in (f"T{i}/RESET_ASSERT", f"T{i}_reset")
        )
    if board.FindNet("FUSED_5V"):
        nets.update(_local_nets("drive"))
        nets.update(
            {
                "EN_IN",
                "OV_IN",
                "ILIM",
                "SLEW",
                "FLT_N",
                "RED_ON",
                "RED_A",
                "RED_K",
                "GREEN_A",
            }
        )
    if any(fp.GetValue() == "74HC594" for fp in board.GetFootprints()):
        nets.update(
            {
                "rclr_n",
                "commit_raw",
                "commit_low",
                "request_low",
                "both_low",
                "commit_hold",
                "permit",
                "armed",
                "disable_buf",
                "clear_delay",
            }
        )
    if board.FindNet("drive_north"):
        nets.update(
            {"north", "south", "middle", "drive_north", "drive_south", "drive_middle"}
        )
        nets.update(
            p.GetNetname() for p in board.GetPads() if p.GetNetname().startswith("Zd_")
        )
    if board.FindNet("prog_request"):
        nets.update({"prog_request", "prog_grant", "prog_clock", "prog_data"})
    nets.update(
        {
            "sup_run",
            "sup_swclk",
            "sup_swdio",
            "usb_boot",
            "sdi_clock",
            "sdi_clock_tree",
            "sdi_data_tree",
            "sdi_enable",
            "swio",
            *(f"swio_a{i}" for i in range(3)),
            *(f"T{i}/swio" for i in range(8)),
            *(f"T{i}_sdi_clock" for i in range(8)),
            *(
                f"{root}/{stage}{i}"
                for root in ("CLK", "SWIO")
                for stage, count in (("mid", 2), ("low", 4))
                for i in range(count)
            ),
        }
    )
    # transfer_distances also requires exactly one 3V3 and one GND pad.
    capacitors = {
        fp.GetReference()
        for fp in board.GetFootprints()
        if fp.GetReference().startswith("C")
        and fp.GetValue() == "100n"
        and not fp.IsDNP()
    }
    if contacts_only or cables_only:
        nets = _contact_nets(board)
        if cables_only:
            nets.update(_contact_nets(board, receive=True))
    report = _screen(board, nets, capacitors)
    if cables_only:
        from boards.ci.cable_returns import evaluate  # noqa: PLC0415

        evaluate(board, report, max_return_ohm, sweep=sweep)
    return report


def _screen(board: pcbnew.BOARD, nets: set[str], capacitors: set[str]) -> ReturnReport:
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


def main() -> int:
    """Screen the saved fills of an X035 board. Return nonzero on findings."""
    import pcbnew  # noqa: PLC0415 — only the CLI needs KiCad at runtime here

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--x035", type=Path, required=True, metavar="BOARD")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--cables-only",
        action="store_true",
        help="screen both transmit and receive contacts, including break switches",
    )
    scope.add_argument(
        "--contacts-only",
        action="store_true",
        help="screen resistor outputs separately",
    )
    parser.add_argument(
        "--max-return-ohm",
        type=float,
        help="gate modeled cable pairs on worst sampled impedance",
    )
    parser.add_argument(
        "--return-sweep",
        action="store_true",
        help="sample cable pairs every 10 MHz through 700 MHz",
    )
    args = parser.parse_args()
    try:
        _check_limit(
            cables_only=args.cables_only,
            limit=args.max_return_ohm,
            sweep=args.return_sweep,
        )
    except ValueError as exc:
        parser.error(str(exc))
    path = args.x035
    raw = path.read_bytes()
    report = screen_x035(
        pcbnew.LoadBoard(str(path)),
        contacts_only=args.contacts_only,
        cables_only=args.cables_only,
        max_return_ohm=args.max_return_ohm,
        sweep=args.return_sweep,
    )
    if path.read_bytes() != raw:
        raise ValueError("board changed during return review")
    result = {"board_sha256": hashlib.sha256(raw).hexdigest(), **report}
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return int(bool(report["violations"] or report["incomplete"]))


if __name__ == "__main__":
    raise SystemExit(main())
