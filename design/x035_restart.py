"""Screen X035 switched-bank restart. See docs/ci-supply.md#x035-restart."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from design.ci_board import TILE_COUNT, capture
from design.ci_restart import capacitance, measure
from design.ci_supply import x035_supply
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_full import capture as x035_capture
from oparroy.dsl import KiCadLibraries, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@dataclass(frozen=True)
class Branch:
    """One switched bank and its series measurement resistor."""

    farads: float
    shunt_ohm: float


def branch(board: Circuit, index: int) -> Branch:
    """Validate each gate pull, pass device, drain path and populated bank."""
    tile = f"T{index}"
    feed = f"{tile}/3V3N"
    gate = f"{tile}/PWR"
    drain = f"{tile}/F8_sns" if index == MEASUREMENT_TILE else feed

    def check(key: str, value: str, *pins: str) -> None:
        part = board.parts[f"{tile}/FI1/{key}"]
        if (
            part.dnp
            or part.value != value
            or any(
                part.pin(i).net is not board.nets[net]
                for i, net in enumerate(pins, start=1)
            )
        ):
            raise ValueError(f"recheck {part.ref} before modeling restart")

    check("QPW", "AO3401A", gate, "3V3", drain)
    check("RPW", "47k", gate, "GND")
    if drain != feed:
        check("RSH", "R082", drain, feed)
    return Branch(capacitance(board, feed), 0.082 if drain != feed else 0)


@dataclass(frozen=True)
class Restart:
    """Stress assumptions for an incremental source above existing rail load."""

    ramp_s: float = 0.1e-6
    spacing_s: float = 0
    esr_ohm: float = 0.01
    effective: float = 1
    spare_a: float = 0.2
    limit_a: float | None = None
    load_a: float = 0.01


def simulate(
    bulk_f: float, tiles: tuple[Branch, ...], trial: Restart
) -> dict[str, float]:
    """Start discharged branches from a steady rail. Measure the final tile too."""
    # The 85 mΩ switch and delayed source follow design/ci_restart.py.
    # Use separate ESRs and conductance ramps so currents can overlap.
    deck = [
        "* Incremental restart proxy, no USB cable or regulator dynamics",
        f"Calways bulk 0 {bulk_f * trial.effective} ic=3.3",
        f"Rbulk bulk main {trial.esr_ohm}",
        "Vsense main rail 0",
        "Vready ready 0 pwl(0 0 2u 0 2.01u 1)",
        f"Bextra 0 main i=v(ready)*min({trial.spare_a},max(0,(3.3-v(main))/0.1))",
    ]
    for i, tile in enumerate(tiles):
        start = i * trial.spacing_s
        end = start + trial.ramp_s
        current = f"v(g{i})*v(rail,t{i})/{0.085 + tile.shunt_ohm}"
        if trial.limit_a is not None:
            current = f"min({trial.limit_a},{current})"
        deck.extend(
            (
                f"Vg{i} g{i} 0 pwl({start} 0 {end} 1)",
                f"Bswitch{i} rail t{i} i={current}",
                f"C{i} c{i} 0 {tile.farads * trial.effective} ic=0",
                f"R{i} c{i} t{i} {trial.esr_ohm}",
                f"Bload{i} t{i} 0 i=v(t{i})*{trial.load_a / 3.3}",
            )
        )
    last = len(tiles) - 1
    stop = trial.spacing_s * last + 0.002
    deck.extend(
        (
            f".tran 100n {stop} uic",
            ".meas tran min_v min v(rail)",
            ".meas tran peak_a max i(Vsense)",
            f".meas tran rail_end_v find v(rail) at={stop - 1e-6}",
            f".meas tran last_end_v find v(t{last}) at={stop - 1e-6}",
            ".end",
        )
    )
    return measure(
        "\n".join(deck) + "\n", ("min_v", "peak_a", "rail_end_v", "last_end_v")
    )


def main() -> int:
    """Report the fitted circuit and a hypothetical current-limited alternative."""
    libs = KiCadLibraries.from_env()
    board = x035_capture(libs)
    raise_on_errors(solve(board).issues)
    floor = x035_supply(board, capture(libs, tlv1117lv=True)).output_v.low
    tiles = tuple(branch(board, index) for index in range(TILE_COUNT))
    bulk = capacitance(board, "3V3")
    cases = {
        "single": (tiles[:1], Restart()),
        "single_slow": (tiles[:1], Restart(ramp_s=100e-6)),
        "measurement": ((tiles[MEASUREMENT_TILE],), Restart()),
        "simultaneous": (tiles, Restart()),
        "staggered": (tiles, Restart(spacing_s=0.0015)),
        "staggered_slow": (
            tiles,
            Restart(ramp_s=100e-6, spacing_s=0.0015, esr_ohm=0.1),
        ),
        "limited": (tiles, Restart(limit_a=0.05)),
        "limited_staggered": (tiles, Restart(limit_a=0.05, spacing_s=0.0015)),
        "limited_weak_source": (
            tiles,
            Restart(limit_a=0.05, spacing_s=0.0015, spare_a=0.09, effective=0.5),
        ),
    }
    runs = {}
    failed = False
    for name, (selected, trial) in cases.items():
        result = simulate(bulk, selected, trial)
        margin = min(result["min_v"], result["last_end_v"]) - floor
        if trial.limit_a is None and margin < 0:
            failed = True
        runs[name] = {**asdict(trial), **result, "margin_v": margin}
    report = {
        "always_f": bulk,
        "tiles": [asdict(tile) for tile in tiles],
        "floor_v": floor,
        "usb_current": "not checked",
        "runs": runs,
    }
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
