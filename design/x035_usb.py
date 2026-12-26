"""Screen all-off USB recovery and capacitor charging on the TPS22919 capture."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from typing import TYPE_CHECKING

from design.ci_restart import capacitance, measure
from design.x035_tps import capture
from oparroy.dsl import KiCadLibraries, emit_netlist, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

# mA per fitted component. Conditions and exclusions in docs/x035-usb.md.
_STATIC = {
    "74LVC1G3157": 0.010,
    "74HC595": 0.080,
    # Use the same per-package trial allowance on protected logic.
    "74HC594": 0.080,
    "SN74HCS14": 0.080,
    "SN74HCS08": 0.080,
    "74HC165": 0.080,
    "SN74HCS165DR": 0.080,
    "74LVC2G17GW,125": 0.004,
    "TPS22919DCKR": 0.0008,
    "ADCS7476": 1.6,
    "INA241A5": 3.2,
    "1k": 3.4 / 0.95,
    "10k": 3.4 / 9.5,
    "4k7": 3.4 / (4.7 * 0.95),
    "RB751V-40": 0,
    "Conn_02x05_Odd_Even": 0,
    "470": 0,
}
_MODES = {
    "idle": (14.3 + 4.3 + 0.6, 0.05),
    "active": (14.7 + 4.3 + 2, 0.05),
    "read": (14.7 + 4.3 + 2, 20),
    "write": (14.7 + 4.3 + 2, 25),
}


def inventory(board: Circuit) -> Counter[str]:
    """Require an explicit disposition for every direct always-on attachment."""
    parts = {
        p.part.ref: p.part
        for p in board.nets["3V3"].pins
        if not p.part.dnp
        and p.part.symbol.ref not in {"Device:C", "Connector:TestPoint"}
    }
    counts = Counter(str(part.value) for part in parts.values())
    special = {"RP2040": 1, "W25Q16JVSSIQ": 1, "TLV1117LV33DCYR": 1, "TPS22919DCKR": 8}
    if "Uin" in board.parts:
        special.update(
            {"74LVC1G3157": 83, "74HC594": 11, "SN74HCS14": 1, "SN74HCS08": 1}
        )
        absent = {"74HC595"}
    else:
        special.update({"74LVC1G3157": 84, "74HC595": 11})
        absent = {"74HC594", "SN74HCS14", "SN74HCS08"}
    if "Zobs0_3" in board.parts:
        absent.add("74HC165")
        special["SN74HCS165DR"] = 2
    else:
        absent.add("SN74HCS165DR")
        special["74HC165"] = 2
    if set(counts) != (set(_STATIC) - absent) | set(special) or any(
        counts[k] != n for k, n in special.items()
    ):
        raise ValueError(f"review changed supervisor inventory {counts}")
    return counts


def budget(counts: Counter[str], mode: str) -> dict[str, float]:
    """Sum current screens, including allowances even where paths overlap."""
    rp, flash = _MODES[mode]
    return {
        **{name: counts[name] * ma for name, ma in _STATIC.items() if name in counts},
        "RP2040": rp,
        "flash": flash,
        "off_injection": 0.321 * counts["TPS22919DCKR"],
        "unallocated": 5,
        "LDO": 11,
    }


def plug(  # noqa: PLR0913 — independent inlet and source parameters
    cin: float,
    cout: float,
    load_ma: float,
    *,
    ramp_ms: float,
    ceiling_ma: float,
    soft_ms: float = 0,
) -> dict[str, float]:
    """Charge both banks from one source. Optional ramp is an ideal inlet trial."""
    # A hypothetical inlet stage leaves 1 uF exposed and moves Cin downstream.
    front = 1e-6 if soft_ms else cin
    deck = [
        "* Cold attach, off tiles, no USB signalling",
        ".options method=gear",
        f"Vhost host 0 pwl(0 0 {ramp_ms}m 4.5)",
        f"Bhost host pin i=max(0,min({ceiling_ma / 1000},v(host,bus)/0.4))",
        "Vusb pin bus 0",
        f"Cfront bus 0 {front}",
    ]
    if soft_ms:
        deck.extend(
            [
                f"Vref ref 0 pwl(0 0 {ramp_ms}m 0 {ramp_ms + soft_ms}m 4.5)",
                "Bsw bus vin i=max(0,(min(v(ref),v(bus))-v(vin))/0.1)",
                f"Cin vin 0 {cin}",
            ]
        )
    else:
        deck.append("Vlink bus vin 0")
    deck.extend(
        [
            "Bground vin 0 i=.011*min(1,v(vin)/2)",
            "Bpass vin rail i=max(0,min(1,min(3.3-v(rail),v(vin,rail)-.7)/.1))",
            f"Cbulk rail 0 {cout}",
            f"Rexisting rail 0 {3300 / (load_ma - 11)}",
        ]
    )
    metrics = {
        "peak_a": "max i(Vusb)",
        "charge_1ms_c": "integ i(Vusb) from=0 to=1m",
        "rail_14ms_v": "find v(rail) at=14m",
        "steady_a": "find i(Vusb) at=29m",
    }
    deck.append(".tran 1u 30m")
    deck.extend(f".meas tran {name} {expr}" for name, expr in metrics.items())
    deck.append(".end")
    return measure("\n".join(deck) + "\n", tuple(metrics))


def main() -> None:
    """Emit a candidate netlist or report supervisor current and plug sensitivity."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--netlist", action="store_true")
    args = parser.parse_args()
    board = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(board).issues)
    if args.netlist:
        sys.stdout.write(emit_netlist(board))
        return
    counts = inventory(board)
    loads = {m: budget(counts, m) for m in _MODES}
    totals = {m: sum(row.values()) for m, row in loads.items()}
    cin, cout = (capacitance(board, k) for k in ("5V", "3V3"))
    trials = {}
    for ramp, cap, soft in (
        (0.1, 500, 0),
        (1, 500, 0),
        (10, 500, 0),
        (1, 100, 0),
        (0.1, 500, 10),
        (1, 500, 10),
    ):
        trials[f"{ramp}ms_{cap}mA_soft{soft}ms"] = plug(
            cin, cout, totals["write"], ramp_ms=ramp, ceiling_ma=cap, soft_ms=soft
        )
    json.dump(
        {
            "parts": dict(counts),
            "mA": loads,
            "totals_mA": totals,
            "input_F": cin,
            "output_F": cout,
            "trials": trials,
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
