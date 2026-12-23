"""Screen a discharged output tile restart. See docs/ci-supply.md#tile-restart."""

from __future__ import annotations

import itertools
import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from design.ci_board import capture
from design.ci_supply import supply
from oparroy.dsl import KiCadLibraries, parse_value, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@dataclass(frozen=True)
class Banks:
    """Nominal capacitances directly on each rail, in farads."""

    always: float
    switched: float


def capacitance(flat: Circuit, rail: str) -> float:
    """Count only fitted two-terminal bypasses directly to ground."""
    values = []
    for pin in flat.nets[rail].pins:
        part = pin.part
        if part.dnp or part.symbol.ref != "Device:C":
            continue
        if not isinstance(part.value, str) or not any(
            p.net is flat.nets["GND"] for p in part.pins
        ):
            raise ValueError(f"recheck capacitor {part.ref}")
        values.append(parse_value(part.value, family="capacitor"))
    if not values:
        raise ValueError(f"missing capacitance on {rail}")
    return math.fsum(values)


def banks(flat: Circuit) -> Banks:
    """Check the ordinary output tile path and total its populated bypasses."""
    switch = flat.parts["T4/FI1/QPW"]
    if (
        switch.value != "AO3401A"
        or switch.dnp
        or [switch.pin(n).net for n in (1, 2, 3)]
        != [flat.nets[k] for k in ("T4/PWR", "3V3", "T4/3V3N")]
    ):
        raise ValueError("recheck tile switch model")

    return Banks(capacitance(flat, "3V3"), capacitance(flat, "T4/3V3N"))


@dataclass(frozen=True)
class Trial:
    """Hypothetical linear conductance ramp, bank ESR and spare source current."""

    ramp_s: float
    esr_ohm: float
    spare_a: float


def simulate(caps: Banks, trial: Trial) -> dict[str, float]:
    """Apply a bounded incremental source 2 µs after switching starts."""
    deck = f"""* AO3401A turn-on proxy, not a transistor or AMS1117 model
Calways bulk 0 {caps.always} ic=3.3
Rbulk bulk rail {trial.esr_ohm}
Ctile dec 0 {caps.switched} ic=0
Rtile dec tile {trial.esr_ohm}
Vturn turn 0 pwl(0 0 {trial.ramp_s} 1)
Bswitch rail probe i=v(turn)*v(rail,tile)/0.085
Vsense probe tile 0
Vready ready 0 pwl(0 0 2u 0 2.01u 1)
Bextra 0 rail i=v(ready)*min({trial.spare_a},max(0,(3.3-v(rail))/0.1))
.tran 10n 300u uic
.meas tran min_v min v(rail)
.meas tran peak_a max i(Vsense)
.meas tran rail_end_v find v(rail) at=299u
.meas tran tile_end_v find v(tile) at=299u
.end
"""
    return measure(deck, ("min_v", "peak_a", "rail_end_v", "tile_end_v"))


def measure(deck: str, names: tuple[str, ...]) -> dict[str, float]:
    """Reject failed simulations, missing results and non-finite measurements."""
    exe = shutil.which("ngspice")
    if not exe:
        raise RuntimeError("ngspice is required")
    run = subprocess.run(  # noqa: S603 - resolved ngspice and generated deck
        [exe, "-n", "-b"], input=deck, capture_output=True, text=True, check=True
    )
    measures = dict(re.findall(r"^(\w+)\s+=\s+(\S+)", run.stdout, re.MULTILINE))
    if not all(k in measures and math.isfinite(float(measures[k])) for k in names):
        raise RuntimeError(f"incomplete restart measurements: {run.stdout[-500:]}")
    return {k: float(measures[k]) for k in names}


def main() -> int:
    """Report sensitivity to effective capacitance, ESR and switch turn-on."""
    board = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(board).issues)
    nominal = banks(board.flatten())
    floor = supply(board).output_v.low
    rows = []
    failed = False
    for bulk, tile, ramp, esr in itertools.product(
        (0.5, 1.0), (0.5, 1.0), (0.1e-6, 100e-6), (0.01, 0.1)
    ):
        caps = Banks(nominal.always * bulk, nominal.switched * tile)
        trial = Trial(ramp, esr, 0.2)
        result = simulate(caps, trial)
        failed |= result["min_v"] < floor
        rows.append(
            {
                "banks_f": asdict(caps),
                **asdict(trial),
                **result,
                "rail_margin_v": result["min_v"] - floor,
            }
        )
    json.dump(
        {"floor_v": floor, "usb_current": "not checked", "runs": rows},
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
