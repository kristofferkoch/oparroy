"""Screen CI reset pull-ups against hypothetical GPIO loads with ngspice."""

from __future__ import annotations

import argparse
import itertools
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from design.ci_board import capture
from oparroy.dsl import (
    KiCadLibraries,
    annotate,
    apply_annotation,
    parse_value,
    raise_on_errors,
    solve,
)

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

_SUPPLY = 3.2


@dataclass(frozen=True)
class Pull:
    """One active-low shared line and its external pull-up."""

    net: str
    ref: str
    ohms: float
    receivers: int
    threshold: float


def pulls(board: Circuit) -> list[Pull]:
    """Read values and fanout from the annotated board, including the ADC tap."""
    result = []
    for name, gpio, receiver, count, threshold in (
        ("oe_n", "GPIO22", "74HC595", 11, 0.7 * _SUPPLY),
        ("T6/F8_cs", "GPIO1", "ADCS7476", 1, 2.4),
    ):
        pins = list(board.nets[name].pins)
        drivers = [pin.name for pin in pins if pin.part.value == "RP2040"]
        loads = [pin for pin in pins if pin.part.value == receiver]
        resistors = [pin.part for pin in pins if pin.part.ref.startswith("R")]
        if drivers != [gpio] or len(loads) != count or len(pins) != count + 2:
            raise ValueError(f"unexpected {name} topology")
        (resistor,) = resistors
        if {pin.net for pin in resistor.pins} != {board.nets[name], board.nets["3V3"]}:
            raise ValueError(f"{name} missing pull-up to 3V3")
        if not isinstance(resistor.value, str):
            raise TypeError(f"{resistor.ref} needs a resolved resistance")
        ohms = parse_value(resistor.value, family="resistor")
        result.append(Pull(name, resistor.ref, ohms, len(loads), threshold))
    return result


def simulate(
    lines: list[Pull], down: float, leak: float, capacitance: float
) -> dict[str, tuple[float, float]]:
    """Return node voltage at 2 and 100 us following release from zero volts."""
    exe = shutil.which("ngspice")
    if not exe:
        raise RuntimeError("ngspice is required")
    deck = ["CI pull-up release", f"Vio rail 0 {_SUPPLY}"]
    measures = []
    for i, line in enumerate(lines):
        deck.extend(
            (
                f"Rup{i} rail n{i} {line.ohms}",
                f"Rdown{i} n{i} 0 {down}",
                f"Iload{i} n{i} 0 {line.receivers * leak}",
                f"Cline{i} n{i} 0 {capacitance} ic=0",
            )
        )
        measures.extend(f"meas tran m{i}t{us} find v(n{i}) at={us}u" for us in (2, 100))
    deck.extend(
        (".control", "tran 20n 101u uic", *measures, "quit", ".endc", ".end", "")
    )
    output = subprocess.run(  # noqa: S603 — resolved ngspice and generated deck
        [exe, "-n", "-b"],
        input="\n".join(deck),
        text=True,
        check=True,
        capture_output=True,
    )
    values = dict(re.findall(r"(?m)^(m\d+t\d+)\s*=\s*([0-9.eE+-]+)", output.stdout))
    if len(values) != len(measures):
        raise RuntimeError(f"missing ngspice measurement: {output.stdout[-500:]}")
    return {
        line.net: (float(values[f"m{i}t2"]), float(values[f"m{i}t100"]))
        for i, line in enumerate(lines)
    }


def main() -> int:
    """Report stressed scenarios separately from guaranteed operating limits."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trial-ohms", type=int, help="override both pull-ups in the model"
    )
    trial = parser.parse_args().trial_ohms
    if trial is not None and trial <= 0:
        parser.error("trial resistance must be positive")
    circuit = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(circuit).issues)
    lines = pulls(apply_annotation(circuit, annotate(circuit)))
    if trial is not None:
        lines = [replace(line, ohms=trial) for line in lines]
    failed = False
    sys.stdout.write(
        "net,ref,pull_up_ohm,pull_down_ohm,leak_uA_per_input,load_pF,v_2us,v_100us,margin_100us_V\n"
    )
    for down, ua, pf in itertools.product(
        (30000, 50000, 100000, 150000), (0, 1), (30, 200)
    ):
        readings = simulate(lines, down, ua * 1e-6, pf * 1e-12)
        for line in lines:
            early, late = readings[line.net]
            margin = late - line.threshold
            failed |= margin < 0
            sys.stdout.write(
                f"{line.net},{line.ref},{line.ohms:g},{down},{ua},{pf},{early:.5f},{late:.5f},{margin:.5f}\n"
            )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
