"""Screen the protected X035 topology against attended power allocations."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from boards.ci import scan_delay, scan_si
from design import x035_delay, x035_operating, x035_usb
from design.ci_restart import capacitance
from design.ci_tiles import MEASUREMENT_TILE
from oparroy.dsl import KiCadLibraries

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

# Conditional limits and evidence gaps in docs/x035-operating.md#rail-allocations.
_TILES = 8
_TILE_MA = 25
_SHARED_MA = 150  # Includes regulator ground current.
_RAW_MA = 2.5
_TOP_V = 3.4
_ADDRESS = {"north", "south", "middle", "a0", "a1", "a2"}


def attachments(board: Circuit) -> dict[str, dict[str, str]]:
    """List fitted direct attachments once per rail, retaining pin identities."""
    rails = ["5V", "FUSED_5V", "3V3", "T6/F8_sns", *(f"T{i}/3V3N" for i in range(8))]
    result = {}
    for rail in rails:
        pins: dict[str, list[str]] = {}
        for p in board.nets[rail].pins:
            if not p.part.dnp:
                pins.setdefault(p.part.ref, []).append(str(p.number))
        result[rail] = {
            ref: f"{board.parts[ref].value} on {','.join(sorted(numbers))}"
            for ref, numbers in sorted(pins.items())
        }
    return result


def scan_loads(nets: dict[str, scan_delay.Network]) -> dict[str, dict[str, float]]:
    """Compute full-swing charging at 1 MHz from each extracted LC ladder."""
    serial = {*x035_delay.STAGES, "OBS1"}
    if (
        set(nets) != serial | _ADDRESS | {"srclk", "commit", "rclr_n"}
        or {key for key, net in nets.items() if net.cap} != serial
    ):
        raise ValueError("review scan network coverage")
    result = {}
    for name, net in nets.items():
        lines, _ = scan_si.ladder(net.route, fine=True)
        copper = sum(float(s.split()[-1][:-1]) for s in lines if s.startswith("C"))
        load = copper + 10 * len(net.loads)
        if net.cap:
            load += 82 * 1.05
        if name in {"north", "south", "middle"}:
            load += 16.3
        if net.cap:
            cycles = 0.5
        elif name == "srclk":
            cycles = 1.0
        elif name in _ADDRESS:
            cycles = 1 / 208
        else:
            cycles = 1 / 104
        result[name] = {
            "copper_pf": copper,
            "total_pf": load,
            "ma": load * _TOP_V * cycles / 1000,
        }
    return result


def state(fused_ma: float, host_ma: int) -> dict[str, float]:
    """Calculate signed current and dropout margins at the low source corner."""
    total = fused_ma + _RAW_MA
    vin = 4.5 - (total * (0.4 + 0.25) + fused_ma * 0.045) / 1000
    return {
        "fused_ma": fused_ma,
        "vbus_ma": total,
        "host_margin_ma": host_ma - total,
        "fuse_margin_ma": x035_operating.LIMIT_MA - fused_ma,
        "u30_in_v": vin,
        "headroom_mv": 1000 * (vin - 4.1),
    }


def startup_trial(board: Circuit, source_v: float) -> dict[str, float]:
    """Replay the allocated resistive loads with the existing inlet deck."""
    load = x035_operating.Load
    budget = x035_operating.Budget(
        [
            load("SUP/U1", "shared", _SHARED_MA - x035_operating.GROUND_MA),
            *(load(f"T{i}/CORE/U1", "tile", _TILE_MA, i) for i in range(_TILES)),
        ]
    )
    case = x035_operating.Start(slew_mv_us=5.4, step_us=0.5, source_v=source_v)
    return x035_operating.startup(board, budget, case)


def report(board: Circuit, nets: dict[str, scan_delay.Network]) -> dict:
    """Compare scenarios and adverse controls without granting hardware clearance."""
    ports = attachments(board)
    digest = hashlib.sha256(json.dumps(ports, sort_keys=True).encode()).hexdigest()
    if digest != "afa15f9a5e634772e423b55dd69d9e2dfde6f59d2558c69cc3461b25d5bd9152":
        raise ValueError(f"review rail attachments {digest}")
    heavy = x035_operating.schmitt_stress(board)
    scan = scan_loads(nets)
    charging = sum(row["ma"] for row in scan.values())
    # Replace the earlier shunt and address estimates, retain internal reserve.
    shared = x035_operating.GROUND_MA + sum(
        r.ma
        for r in heavy.loads
        if r.tile is None
        and r.label
        not in {
            "serial delay charging",
            "address switching",
            "green indicator",
        }
    )
    # Both Rgreen and each high-side fault path have a 470 ohm arm.
    arm_ma = _TOP_V / (0.47 * 0.95)
    shared += arm_ma + charging + 3 * _TOP_V / (47 * 0.95)
    recovery = (
        sum(x035_usb.budget(x035_usb.inventory(board), "write").values()) + arm_ma
    )
    # Charge both debug wires at 1 MHz, including the probe.
    program = shared + 7 * 0.321 + 2 * 300 * _TOP_V / 1000
    scan_only = shared + 8 * 0.321
    steady = _SHARED_MA + _TILES * _TILE_MA
    charge = max(
        (capacitance(board, f"T{i}/3V3N") * 1e6 + 0.2) * 1.2 * 5.4
        for i in range(_TILES)
    )
    states = {
        "recovery_write": state(recovery, 100),
        "scan_100_adverse": state(scan_only, 100),
        "scan_500": state(scan_only, 500),
        "program_one": state(program + _TILE_MA, 500),
        "all_links": state(steady, 500),
        "simultaneous_adverse": state(steady + _TILES * charge, 500),
        "one_shunt_adverse": state(steady + charge + arm_ma, 500),
    }
    for i in range(_TILES):
        states[f"start_{i}"] = state(_SHARED_MA + (i + 1) * _TILE_MA + charge, 500)
    return {
        "attachments": ports,
        "scan": scan,
        "scan_charging_ma": charging,
        "shared_screen_ma": shared,
        "shared_margin_ma": _SHARED_MA - max(program, scan_only),
        "raw_screen_ma": 0.610
        + sum(5.25 / (r * 0.95) for r in (47, 390, 360, 34.8, 4.7)),
        "ldo_loss_w": (5.25 - 3.2) * (steady - x035_operating.GROUND_MA) / 1000
        + 5.25 * x035_operating.GROUND_MA / 1000,
        "tile_margin_ma": [_TILE_MA - ma for ma in heavy.tiles_ma],
        "charge_ma": charge,
        "states": states,
        "running_floor_v": [
            3.25
            - (
                (steady + charge) * 0.04
                + _TILE_MA * (0.7 + 0.225 + (0.083 if i == MEASUREMENT_TILE else 0))
            )
            / 1000
            for i in range(_TILES)
        ],
    }


def main() -> None:
    """Emit the budget for a routed delay board and its placement map."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path)
    parser.add_argument("--startup", action="store_true")
    args = parser.parse_args()
    path = args.pcb
    board = x035_delay.capture(KiCadLibraries.from_env())
    result = report(board, scan_delay.extract(path))
    if args.startup:
        result["startup"] = {str(v): startup_trial(board, v) for v in (4.5, 5.25)}
    result["pcb_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
