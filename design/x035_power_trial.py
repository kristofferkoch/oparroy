"""Compare tile power options using the local programmable board's capacitor banks."""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace

from design.ci_board import capture
from design.ci_restart import measure
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_inrush import Rails, rails
from design.x035_local import capture as local
from oparroy.dsl import KiCadLibraries, raise_on_errors, solve


@dataclass(frozen=True)
class Option:
    """Behavioral parameters, with slew in mV/us and bypass per switch in F."""

    slew: float
    on_ohm: float
    discharge_ohm: float | None
    bypass_f: float
    passive: bool = False


@dataclass(frozen=True)
class Trial:
    """Zero spacing requests simultaneous reconnect. None cuts only T6."""

    switch: Option
    spacing_ms: float | None = 5
    source_a: float = 0.5
    initial_limit_a: float | None = None
    loop_ohm: float = 0.4
    existing_a: float = 0.1
    tile_a: float = 0.01
    injection_a: float = 321e-6
    tile_scale: float = 1.2
    bulk_scale: float = 1
    esr: float = 0.01
    cut_ms: float = 16
    plug_ms: float = 1


# See docs/x035-switch.md for the limits of these sensitivity points.
FIXED = Option(2.7, 0.09, 24, 1e-6)
TIMED = Option(2300 / 900, 0.16, 150, 1e-6)
PULL_UP = Option(0, 0.085, None, 0)


def simulate(banks: Rails, test: Trial) -> dict[str, float]:
    """Plug with outputs disabled, enable in sequence, cut and restart."""
    opt = test.switch
    bulk = (banks.bulk_f + len(banks.tiles) * opt.bypass_f) * test.bulk_scale
    initial = (
        test.initial_limit_a if test.initial_limit_a is not None else test.source_a
    )
    deck = [
        "* Local supply, 4.5 V source and instantaneous LDO proxy",
        ".options method=gear",
        f"Vhost host 0 pwl(0 0 {test.plug_ms}m 4.5)",
        f"Vbudget budget 0 pwl(0 {initial} 14m {initial} 14.01m {test.source_a})",
        f"Bhost host meter i=max(0,min(v(budget),v(host,vin)/{test.loop_ohm}))",
        "Vusb meter vin 0",
        f"Cin vin 0 {banks.inlet_f}",
        f"Bground vin 0 i={banks.ground_a}*min(1,v(vin)/2)",
        (
            f"Bpass vin rail i=max(0,min({banks.rated_a},min(3.3-v(rail),"
            f"v(vin,rail)-{banks.dropout_v})/0.1))"
        ),
        f"Rbulk rail bulk {test.esr}",
        f"Cbulk bulk 0 {bulk}",
        f"Rexisting rail 0 {3.3 / test.existing_a}",
    ]
    cut = 55
    restart = cut + test.cut_ms
    spacing = test.spacing_ms or 0
    end = restart + 7 * spacing + 5
    metrics = {
        "plug_peak_a": "max i(Vusb) to=14m",
        "plug_rail_v": "find v(rail) at=14m",
        "plug_tile_v": f"find v(t{MEASUREMENT_TILE}) at=14m",
        "start_floor_v": "min v(rail) from=15m to=54m",
        "start_peak_a": "max i(Vusb) from=15m to=54m",
        "restart_floor_v": f"min v(rail) from={restart}m",
        "restart_peak_a": f"max i(Vusb) from={restart}m",
        "vin_floor_v": f"min v(vin) from={restart}m",
    }
    discharge = []
    for i, tile in enumerate(banks.tiles):
        start = 15 + 5 * i
        again = restart + i * spacing
        off = test.spacing_ms is not None or i == MEASUREMENT_TILE
        # Active discharge disconnects before the rising ramp. The PMOS
        # control assumes an all-ones cut word, not the current zero word.
        edges = f"0 0 {start}m 0 {start + 0.0001}m 1"
        ramp = 3.3 / opt.slew if opt.slew else 0.0001
        target = f"0 0 {start}m 0 {start + ramp}m 3.3"
        if off:
            change = f" {cut}m {{high}} {cut + 0.0001}m 0 {again}m 0"
            edges += change.format(high=1) + f" {again + 0.0001}m 1"
            target += change.format(high=3.3) + f" {again + ramp}m 3.3"
        # Ramp the voltage ceiling, never force charge from an ideal
        # auxiliary source. The ungated PMOS control ramps conductance.
        limit = f"min(v(rail),v(r{i}))" if opt.slew else "v(rail)"
        current = f"v(g{i})*max(0,{limit}-v(t{i}))/{opt.on_ohm + tile.shunt_ohm}"
        bleed = "0"
        if opt.discharge_ohm is not None:
            enabled = "1" if opt.passive else f"(1-v(g{i}))"
            bleed = f"{enabled}*v(t{i})/{opt.discharge_ohm + tile.shunt_ohm}"
        discharge.append(bleed)
        deck.extend(
            [
                f"Vg{i} g{i} 0 pwl({edges})",
                f"Bpull{i} rail 0 i=v(g{i})*v(rail)/10000",
                f"Vr{i} r{i} 0 pwl({target})",
                f"Bs{i} rail s{i} i={current}",
                f"Vs{i} s{i} t{i} 0",
                f"Rt{i} t{i} c{i} {test.esr}",
                f"Ct{i} c{i} 0 {tile.farads * test.tile_scale}",
                f"Bt{i} t{i} 0 i={bleed}+v(g{i})*v(t{i})*{test.tile_a / 3.3}",
                (
                    f"Bfeed{i} 0 t{i} i={test.injection_a}*(1-v(g{i}))"
                    f"*min(1,max(0,v(rail,t{i})/0.01))"
                ),
            ]
        )
        metrics[f"before{i}"] = f"find v(t{i}) at=54m"
        metrics[f"after{i}"] = f"find v(t{i}) at={end - 0.01}m"
        metrics[f"peak{i}"] = f"max i(Vs{i}) from={restart}m"
        if off:
            metrics[f"off{i}"] = f"find v(t{i}) at={restart - 0.001}m"
    deck.append("Bsum total 0 v=" + "+".join(discharge))
    metrics["discharge_peak_a"] = f"max v(total) from={cut}m to={restart}m"
    deck.append(f".tran 10u {end}m")
    deck.extend(f".meas tran {key} {expr}" for key, expr in metrics.items())
    deck.append(".end")
    results = measure("\n".join(deck) + "\n", tuple(metrics))

    def values(prefix: str) -> list[float]:
        return [v for k, v in results.items() if k.startswith(prefix)]

    return {
        **{k: v for k, v in results.items() if "_" in k},
        "precut_min_v": min(values("before")),
        "residual_max_v": max(values("off")),
        "branch_peak_a": max(values("peak")),
        "final_min_v": min(values("after")),
    }


def trials() -> dict[str, Trial]:
    """Independent sweeps of charge, leakage, source and simultaneous restart."""
    fixed = Trial(FIXED)
    timed = Trial(TIMED)
    passive = replace(PULL_UP, passive=True, discharge_ohm=220)
    cases = {
        "pull_only": Trial(PULL_UP, injection_a=0, spacing_ms=None),
        "pull_backfeed": Trial(PULL_UP),
        "pull_bleed": Trial(passive),
        "fixed_qod_100": Trial(replace(FIXED, discharge_ohm=124)),
        "fixed_qod_100_high_feed": Trial(
            replace(FIXED, discharge_ohm=124), injection_a=0.001
        ),
        "fixed_fast_all": Trial(replace(FIXED, slew=3.2), spacing_ms=0),
        "fixed_double_all": Trial(replace(FIXED, slew=5.4), spacing_ms=0),
        "fixed_20ma": replace(fixed, tile_a=0.02),
        "fixed_20ma_heavy": replace(
            fixed, tile_a=0.02, loop_ohm=1, existing_a=0.25, bulk_scale=0.5, esr=0.1
        ),
        "fixed_step_75": replace(fixed, initial_limit_a=0.1, existing_a=0.075),
        "fixed_step_100": replace(fixed, initial_limit_a=0.1),
        "fixed_host_75": replace(fixed, source_a=0.1, existing_a=0.075),
        "fixed_double_heavy": Trial(
            replace(FIXED, slew=5.4, discharge_ohm=48),
            loop_ohm=1,
            existing_a=0.25,
            bulk_scale=0.5,
            esr=0.1,
        ),
        "fixed_100us": replace(fixed, plug_ms=0.1),
        "timed_2n2_heavy_all": Trial(
            replace(TIMED, slew=2300 / 1980),
            spacing_ms=0,
            loop_ohm=1,
            existing_a=0.25,
            bulk_scale=0.5,
            esr=0.1,
        ),
        "pull_series": Trial(replace(passive, on_ohm=68.085)),
        "fixed_low_c": replace(fixed, tile_scale=0.5, bulk_scale=0.5, esr=0.1),
        "fixed_slow_r": Trial(replace(FIXED, on_ohm=0.225)),
        "fixed_fast": Trial(replace(FIXED, slew=3.2)),
        "fixed_double": Trial(replace(FIXED, slew=5.4, discharge_ohm=48)),
        "fixed_no_extra_bulk": Trial(replace(FIXED, bypass_f=0)),
        "fixed_high_feed": Trial(replace(FIXED, discharge_ohm=48), injection_a=0.002),
        "timed_high_r": Trial(replace(TIMED, discharge_ohm=300)),
        "timed_470p": Trial(replace(TIMED, slew=2300 / 423)),
        "timed_2n2": Trial(replace(TIMED, slew=2300 / 1980)),
        "fixed_weak_host": replace(fixed, source_a=0.1),
        "fixed_slow_plug": replace(fixed, plug_ms=10),
    }
    for name, base in (("fixed", fixed), ("timed", timed)):
        cases[name] = base
        cases[name + "_all"] = replace(base, spacing_ms=0)
        cases[name + "_one"] = replace(base, spacing_ms=None)
        cases[name + "_heavy"] = replace(
            base, loop_ohm=1, existing_a=0.25, bulk_scale=0.5, esr=0.1
        )
        cases[name + "_heavy_all"] = replace(cases[name + "_heavy"], spacing_ms=0)
        cases[name + "_short"] = replace(base, cut_ms=3)
    return cases


def main() -> None:
    """Obtain banks from the existing local circuit and report each experiment."""
    libs = KiCadLibraries.from_env()
    board = local(libs)
    raise_on_errors(solve(board).issues)
    banks = rails(board, capture(libs, tlv1117lv=True))
    cases = trials()
    with ThreadPoolExecutor(6) as pool:
        rows = dict(
            zip(
                cases,
                pool.map(lambda t: simulate(banks, t), cases.values()),
                strict=True,
            )
        )
    json.dump(
        {
            "banks": asdict(banks),
            "cases": {k: {"trial": asdict(cases[k]), **v} for k, v in rows.items()},
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
