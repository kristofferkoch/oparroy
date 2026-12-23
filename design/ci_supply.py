"""Check CI supply corners against a trial DC load, without assuming host support."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from design.ci_board import capture
from oparroy.dsl import Interval, KiCadLibraries, emit_netlist, raise_on_errors, solve

if TYPE_CHECKING:
    from collections.abc import Mapping

    from oparroy.dsl import Circuit

# datasheets/AMS1117/notes/facts.md#electrical-quick-table
_IQ_A = 0.011
_RATED_A = 0.8
_DROPOUT_V = 1.3
_OPERATING_V = 1.5
_MAX_W = 1.2
_MAX_C = 125


@dataclass(frozen=True)
class Trial:
    """Assumed source, series loop, temperature and steady output current."""

    load_a: float
    source_a: float
    loop_ohm: float
    ambient_c: float
    theta_ja: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in asdict(self).values()):
            raise ValueError("trial values must be finite")
        if min(self.load_a, self.source_a, self.loop_ohm) < 0 or self.theta_ja <= 0:
            raise ValueError("negative current or resistance, or nonpositive θJA")


@dataclass(frozen=True)
class Supply:
    """Voltage contracts and DC draw locations on the instrumented board."""

    input_v: Interval
    output_v: Interval
    loads: tuple[str, ...]
    high_shunts: int

    def margins(self, trial: Trial) -> dict[str, float]:
        """Return signed headroom. Use zero series drop at the hot corner."""
        input_a = trial.load_a + _IQ_A
        differential = self.input_v.low - input_a * trial.loop_ohm - self.output_v.high
        loss = (self.input_v.high - self.output_v.low) * trial.load_a
        loss += self.input_v.high * _IQ_A
        return {
            "source_a": trial.source_a - input_a,
            "rated_output_a": _RATED_A - trial.load_a,
            "dropout_v": differential - _DROPOUT_V,
            "operating_v": differential - _OPERATING_V,
            "dissipation_w": _MAX_W - loss,
            "junction_c": _MAX_C - trial.ambient_c - trial.theta_ja * loss,
        }

    def total(self, draws: Mapping[str, Interval]) -> Interval:
        """Sum explicit load intervals in A. Never treat missing draws as zero."""
        if unknown := set(draws).symmetric_difference(self.loads):
            raise ValueError(f"unmatched 3V3 loads: {sorted(unknown)}")
        if any(i.low < 0 or not math.isfinite(i.high) for i in draws.values()):
            raise ValueError("expected finite nonnegative load currents")
        return Interval(
            math.fsum(i.low for i in draws.values()),
            math.fsum(i.high for i in draws.values()),
        )


def supply(board: Circuit) -> Supply:
    """Identify 3V3 consumers and check the assumed single VBUS load."""
    power = board.instances["PWR"]
    vin = power.circuit.ports["5V"].sink
    vout = power.circuit.ports["3V3"].source
    if vin is None or vout is None:
        raise ValueError("missing voltage contracts")
    flat = board.flatten()
    regulator = flat.parts["PWR/U1"]
    if (
        regulator.value != "AMS1117-3.3"
        or regulator.dnp
        or [regulator.pin(i).net for i in (1, 2, 3)]
        != [flat.nets[k] for k in ("GND", "3V3", "5V")]
    ):
        raise ValueError("unsupported regulator or connections")
    if {p.part.ref for p in flat.nets["5V"].pins} != {"PWR/U1", "PWR/Cin", "PWR/J1"}:
        raise ValueError("unexpected VBUS load")
    local = {p.part.ref for p in flat.nets["3V3"].pins if p.part.ref.startswith("PWR/")}
    if local != {"PWR/U1", "PWR/Cout"}:
        raise ValueError("unexpected local regulator load")
    rail = board.nets["3V3"]
    loads = {
        f"{child.name}/{port}"
        for child in board.instances.values()
        for port, net in child.connections.items()
        if net is rail and child is not power
    }
    # J0 loops back to T0/J1. Only the local DC load enters this calculation.
    loads.update(
        p.part.ref
        for p in rail.pins
        if p.part.ref != "J0" and p.part.symbol.ref != "Device:C"
    )
    shunts = {
        p.part
        for p in flat.nets["3V3"].pins
        if p.part.ref.endswith(("/FI1/RAV", "/FI1/RBV", "/FI1/RWD"))
    }
    if any(r.value != "470" or r.dnp for r in shunts):
        raise ValueError("recheck high-side fault resistor and tolerance")
    return Supply(vin.voltage, vout.voltage, tuple(sorted(loads)), len(shunts))


def _capture_digest(board: Circuit, model: Supply) -> str:
    """Bind all loads together because the scan and ring signals cross tiles."""
    # Solve in the hierarchy so generators see the parent rail contracts.
    raise_on_errors(solve(board).issues)
    payload = json.dumps([asdict(model), emit_netlist(board)], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _read_draws(path: Path, digest: str, model: Supply) -> Interval:
    budget = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(budget, dict) or budget.get("capture_sha256") != digest:
        raise ValueError("missing or stale capture_sha256, review all 3V3 draws")
    rows = budget.get("draws_ma")
    if not isinstance(rows, dict):
        raise TypeError("expected draws_ma object")
    draws = {}
    endpoints = 2
    for name, pair in rows.items():
        if not (
            isinstance(pair, list)
            and len(pair) == endpoints
            and all(type(v) in (float, int) and math.isfinite(v) for v in pair)
        ):
            raise ValueError(f"expected two finite mA values for {name}")
        draws[name] = Interval(pair[0] / 1000, pair[1] / 1000)
    return model.total(draws)


def main() -> int:
    """Print trial assumptions and margins. Actual board draws remain open."""
    parser = argparse.ArgumentParser(description=__doc__)
    load = parser.add_mutually_exclusive_group()
    load.add_argument("--load-ma", type=float, default=500)
    load.add_argument(
        "--draws-ma",
        type=Path,
        help="JSON with capture_sha256 and per-consumer draws_ma",
    )
    parser.add_argument(
        "--inlet-v",
        type=float,
        nargs=2,
        metavar=("MIN", "MAX"),
        help="trial voltage window within the 5V port limits",
    )
    parser.add_argument("--source-ma", type=float, default=500)
    parser.add_argument("--loop-ohm", type=float, default=0)
    parser.add_argument("--ambient-c", type=float, default=40)
    parser.add_argument("--theta-ja", type=float, default=90)
    args = parser.parse_args()
    board = capture(KiCadLibraries.from_env())
    model = supply(board)
    digest = _capture_digest(board, model)
    if args.inlet_v is not None:
        window = Interval(*args.inlet_v)
        if not model.input_v.contains(window):
            parser.error(f"inlet outside the {model.input_v} V port limits")
        model = replace(model, input_v=window)
    draws = None
    if args.draws_ma is not None:
        try:
            draws = _read_draws(args.draws_ma, digest, model)
        except (TypeError, ValueError, OverflowError) as exc:
            parser.error(str(exc))
    trial = Trial(
        draws.high if draws is not None else args.load_ma / 1000,
        args.source_ma / 1000,
        args.loop_ohm,
        args.ambient_c,
        args.theta_ja,
    )
    margins = model.margins(trial)
    report = {
        "capture_sha256": digest,
        "trial": asdict(trial),
        "trial_margins": margins,
        "trial_draw_a": asdict(draws) if draws else None,
        "input_v": asdict(model.input_v),
        "output_v": asdict(model.output_v),
        "unbudgeted_ports": model.loads if draws is None else (),
        "high_shunts": model.high_shunts,
        # design/parts_db.py C23179, 470 Ω ±1%. Each switched to ideal ground.
        "high_shunt_ceiling_a": model.high_shunts * model.output_v.high / (470 * 0.99),
        "stability": "not checked",
    }
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return int(draws is None or any(v < 0 for v in margins.values()))


if __name__ == "__main__":
    raise SystemExit(main())
