"""Screen CI reset pull-ups, release timing and driven-low levels."""

from __future__ import annotations

import argparse
import itertools
import math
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

# Bounds and screening assumptions in docs/ci-reset.md#release-corners.
_SUPPLY = 3.2
_HIGH_SUPPLY = 3.6
_TOLERANCE = 0.01
_DOWN_MIN = 50_000
_LEAK = 1e-6
_DRIVE = 4e-3
_BANK_SINK = 50e-3
_VOL_RAIL = 3.3
_VOL = 0.5
# docs/ci-reset.md#driven-low-screen. No HC row at the operating rail.
_VIL = {"oe_n": None, "T6/F8_cs": (3.0, 0.4)}
_RISE_LIMIT = 500e-9
_LOAD = 200e-12


@dataclass(frozen=True)
class Pull:
    """One active-low shared line and its external pull-up."""

    net: str
    ref: str
    ohms: float
    receivers: int
    threshold: float


@dataclass(frozen=True)
class Release:
    """Worst high and sink corners. Times are seconds, sink current is amperes."""

    high_margin: float
    time_to_high: float
    rise: float
    sink: float

    def issues(self, line: Pull) -> list[str]:
        """Report independently actionable failures of the release screen."""
        result = []
        if self.high_margin <= 0:
            result.append("reset high")
        if self.sink > _DRIVE:
            result.append("sink current")
        if line.net == "oe_n" and self.rise > _RISE_LIMIT:
            result.append("enable rise")
        return result


def release(line: Pull, capacitance: float = _LOAD) -> Release:
    """Bound passive release from 0 V and the opposing driven-low load."""
    up = line.ohms * (1 + _TOLERANCE)
    parallel = 1 / (1 / up + 1 / _DOWN_MIN)
    leakage = (line.receivers + 1) * _LEAK  # all receivers plus the GPIO
    settled = parallel * (_SUPPLY / up - leakage)

    def crossing(level: float) -> float:
        if level >= settled:
            return math.inf
        return -parallel * capacitance * math.log1p(-level / settled)

    # Use 10-90% of the rail, even when the final level is below the rail.
    rise = math.inf
    if settled > 0.9 * _SUPPLY:
        rise = crossing(0.9 * _SUPPLY) - crossing(0.1 * _SUPPLY)
    sink = _HIGH_SUPPLY / (line.ohms * (1 - _TOLERANCE)) + leakage
    return Release(settled - line.threshold, crossing(line.threshold), rise, sink)


def pulls(board: Circuit) -> list[Pull]:
    """Read values and fanout from the annotated board, including the ADC tap."""
    result = []
    for name, gpio, receiver, number, count, threshold in (
        ("oe_n", "GPIO22", "74HC595", "13", 11, 0.7 * _SUPPLY),
        ("T6/F8_cs", "GPIO1", "ADCS7476", "6", 1, 2.4),
    ):
        pins = list(board.nets[name].pins)
        drivers = [pin.name for pin in pins if pin.part.value == "RP2040"]
        loads = [
            pin for pin in pins if pin.part.value == receiver and pin.number == number
        ]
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


def report_corners(lines: list[Pull]) -> int:
    """Print engineering margins separately from the ngspice sensitivity sweep."""
    failed = False
    sys.stdout.write(
        "net,ref,high_margin_V,time_to_high_ns,rise_10_90_ns,sink_mA,issues\n"
    )
    for line in lines:
        result = release(line)
        issues = result.issues(line)
        failed |= bool(issues)
        sys.stdout.write(
            f"{line.net},{line.ref},{result.high_margin:.4f},"
            f"{result.time_to_high * 1e9:.1f},{result.rise * 1e9:.1f},"
            f"{result.sink * 1e3:.4f},{'|'.join(issues)}\n"
        )
    return int(failed)


def report_driven_low(lines: list[Pull]) -> int:
    """Compare published points without interpolating voltage or current."""
    sys.stdout.write(
        "net,ref,sink_mA,drive_mA,iovdd_V,rated_vol_V,receiver_rail_V,vil_V,"
        "vil_minus_vol_V,issues\n"
    )
    subtotal = 0.0
    failed = False
    for line in lines:
        sink = release(line).sink
        subtotal += sink
        issues = []
        receiver = _VIL[line.net]
        target = ","
        delta = ""
        if sink > _DRIVE:
            issues.append("sink current exceeds rated drive")
        if receiver is None:
            issues.append("missing HC VIL at operating rail")
        else:
            rail, vil = receiver
            target = f"{rail:g},{vil:g}"
            if rail != _VOL_RAIL:
                issues.append("different supply test points")
            if sink <= _DRIVE:
                delta = f"{vil - _VOL:.3f}"
                if vil < _VOL:
                    issues.append("VOL exceeds VIL target")
        failed |= bool(issues)
        sys.stdout.write(
            f"{line.net},{line.ref},{sink * 1e3:.4f},{_DRIVE * 1e3:g},"
            f"{_VOL_RAIL:g},{_VOL:g},{target},{delta},{'|'.join(issues)}\n"
        )
    sys.stderr.write(
        f"Pull sink subtotal {subtotal * 1e3:.4f} mA of {_BANK_SINK * 1e3:g} mA. "
        "Other GPIO and QSPI sink currents not checked.\n"
    )
    return int(failed)


def main() -> int:
    """Report stressed scenarios separately from guaranteed operating limits."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trial-ohms", type=int, help="override both pull-ups in the model"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--driven-low", action="store_true", help="compare rated VOL and VIL points"
    )
    modes.add_argument(
        "--corners", action="store_true", help="check passive release and sink limits"
    )
    args = parser.parse_args()
    trial = args.trial_ohms
    if trial is not None and trial <= 0:
        parser.error("trial resistance must be positive")
    circuit = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(circuit).issues)
    lines = pulls(apply_annotation(circuit, annotate(circuit)))
    if trial is not None:
        lines = [replace(line, ohms=trial) for line in lines]
    if args.driven_low:
        return report_driven_low(lines)
    if args.corners:
        return report_corners(lines)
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
