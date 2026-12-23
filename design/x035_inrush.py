"""Screen X035 cold plug and a power-cut cycle against a current-limited source."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING

from design.ci_board import TILE_COUNT, capture
from design.ci_restart import capacitance, measure
from design.ci_supply import x035_supply
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_full import capture as x035_capture
from design.x035_restart import Branch, branch
from oparroy.dsl import KiCadLibraries, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@dataclass(frozen=True)
class Rails:
    """Fitted bypass banks, gate pulls and DC screening assumptions."""

    inlet_f: float
    bulk_f: float
    tiles: tuple[Branch, ...]
    ground_a: float
    dropout_v: float
    rated_a: float
    floor_v: float


def rails(board: Circuit, fixture: Circuit) -> Rails:
    """Require the actual X035 regulator, capacitors and branch wiring."""
    model = x035_supply(board, fixture)
    return Rails(
        capacitance(board, "5V"),
        capacitance(board, "3V3"),
        tuple(branch(board, i) for i in range(TILE_COUNT)),
        model.regulator.ground_a,
        model.regulator.dropout_v,
        model.regulator.rated_a,
        model.output_v.low,
    )


@dataclass(frozen=True)
class Cycle:
    """Hypothetical test conditions, independent of the host's actual permission."""

    source_v: float = 4.5
    source_a: float = 0.5
    loop_ohm: float = 0.4
    ramp_s: float = 1e-3
    existing_a: float = 0.1
    tile_a: float = 0.01
    bulk_scale: float = 1
    tile_scale: float = 1
    esr_ohm: float = 0.01
    gate_s: float = 0.1e-6
    simultaneous: bool = False
    cut_s: float = 0.016
    injected_a: float = 0
    bleed_siemens: float = 0
    limit_a: float | None = None


def simulate(banks: Rails, case: Cycle) -> dict[str, float]:
    """Ramp the supply with all gates on, cut at 15 ms, then reconnect."""
    close = 0.015 + case.cut_s
    end = close + 0.003
    deck = [
        "* Inlet and pass element proxies, no vendor regulator dynamics",
        ".options method=gear",
        f"Vhost host 0 pwl(0 0 {case.ramp_s} {case.source_v})",
        f"Bhost host meter i=max(0,min({case.source_a},v(host,vin)/{case.loop_ohm}))",
        "Vusb meter vin 0",
        f"Cin vin 0 {banks.inlet_f}",
        f"Bground vin 0 i={banks.ground_a}*min(1,v(vin)/2)",
        (
            f"Bpass vin rail i=max(0,min({banks.rated_a},min(3.3-v(rail),"
            f"v(vin,rail)-{banks.dropout_v})/0.1))"
        ),
        f"Rbulk rail bulk {case.esr_ohm}",
        f"Cbulk bulk 0 {banks.bulk_f * case.bulk_scale}",
        f"Rexisting rail 0 {3.3 / case.existing_a}",
        f"Vgate gate 0 pwl(0 1 15m 1 15.0001m 0 {close} 0 {close + case.gate_s} 1)",
    ]
    for i, tile in enumerate(banks.tiles):
        gate = "v(gate)" if case.simultaneous or i == 0 else "1"
        current = f"{gate}*v(rail,t{i})/{0.085 + tile.shunt_ohm}"
        if case.limit_a is not None:
            current = f"min({case.limit_a},{current})"
        # Remove useful load on cut. Credit no discharge through the MCU.
        deck.extend(
            (
                f"Bswitch{i} rail t{i} i={current}",
                f"Rtile{i} t{i} c{i} {case.esr_ohm}",
                f"Ctile{i} c{i} 0 {tile.farads * case.tile_scale}",
                (
                    f"Btile{i} t{i} 0 i=v(t{i})*({gate}*{case.tile_a / 3.3}"
                    f"+(1-{gate})*{case.bleed_siemens})"
                ),
                (
                    f"Bfeed{i} 0 t{i} i={case.injected_a}*(1-{gate})"
                    f"*min(1,max(0,(3.3-v(t{i}))/0.01))"
                ),
            )
        )
    sense = f"t{MEASUREMENT_TILE}"
    measures = {
        "plug_peak_a": "max i(Vusb) to=14m",
        "plug_rail_v": "find v(rail) at=14m",
        "plug_tile_v": "find v(t0) at=14m",
        "plug_sense_v": f"find v({sense}) at=14m",
        "sense_2ms_v": f"find v({sense}) at={close + 0.002}",
        "residual_v": f"find v(t0) at={close - 1e-6}",
        "restart_peak_a": f"max i(Vusb) from={close}",
        "min_input_v": f"min v(vin) from={close}",
        "min_rail_v": f"min v(rail) from={close}",
        "rail_100us_v": f"find v(rail) at={close + 0.0001}",
        "rail_2ms_v": f"find v(rail) at={close + 0.002}",
        "tile_2ms_v": f"find v(t0) at={close + 0.002}",
    }
    deck.append(f".tran 2u {end}")
    deck.extend(f".meas tran {key} {expr}" for key, expr in measures.items())
    deck.append(".end")
    return measure("\n".join(deck) + "\n", tuple(measures))


def margins(banks: Rails, results: dict[str, float]) -> tuple[float, float]:
    """Screen rail floor and pre-restart residual independently."""
    required = (
        "plug_rail_v",
        "plug_tile_v",
        "plug_sense_v",
        "min_rail_v",
        "tile_2ms_v",
        "sense_2ms_v",
    )
    return min(results[k] for k in required) - banks.floor_v, 0.1 - results[
        "residual_v"
    ]


def main() -> int:
    """Report measured proxy values. Flag residual charge and rail excursions."""
    libs = KiCadLibraries.from_env()
    board = x035_capture(libs)
    raise_on_errors(solve(board).issues)
    banks = rails(board, capture(libs, tlv1117lv=True))
    bleed = Cycle(bleed_siemens=1 / 250, injected_a=321e-6)
    all_on = replace(bleed, simultaneous=True)
    cases = {
        "floating": Cycle(),
        "bleed": bleed,
        "all": all_on,
        "all_slow": replace(all_on, gate_s=100e-6),
        "all_derated": replace(all_on, bulk_scale=0.5, tile_scale=0.5, esr_ohm=0.1),
        "slow_plug": replace(bleed, ramp_s=0.01),
        "weak_host": replace(bleed, source_a=0.1),
        "controlled": replace(bleed, ramp_s=0.01, limit_a=0.05),
        "large_bank": replace(bleed, tile_scale=1.2),
        "strong": replace(bleed, source_v=5.25, loop_ohm=0.1, source_a=1),
        "weak": replace(bleed, loop_ohm=1, existing_a=0.25),
        "limited": replace(bleed, limit_a=0.05),
        "limited_all": replace(all_on, limit_a=0.05),
    }
    rows = {}
    failed = False
    for name, case in cases.items():
        results = simulate(banks, case)
        rail, discharge = margins(banks, results)
        failed |= min(rail, discharge) < 0
        rows[name] = {
            "case": asdict(case),
            **results,
            "rail_margin_v": rail,
            "discharge_margin_v": discharge,
        }
    json.dump({"banks": asdict(banks), "cases": rows}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
