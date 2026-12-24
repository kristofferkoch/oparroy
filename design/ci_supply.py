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

from design.ci_board import TILE_COUNT, capture
from design.ci_tiles import MEASUREMENT_TILE
from oparroy.dsl import Interval, KiCadLibraries, emit_netlist, raise_on_errors, solve

if TYPE_CHECKING:
    from collections.abc import Mapping

    from oparroy.dsl import Circuit


@dataclass(frozen=True)
class Regulator:
    """Device-specific screening limits and ground current allowance."""

    value: str
    ground_a: float
    rated_a: float
    dropout_v: float
    operating_v: float | None
    max_w: float | None


# datasheets/AMS1117/notes/facts.md#electrical-quick-table
_AMS = Regulator("AMS1117-3.3", 0.011, 0.8, 1.3, 1.5, 1.2)
# datasheets/TLV1117LV/notes/facts.md#ci-substitution-trial
# Reserve the same 11 mA for comparison. TI gives no loaded IQ maximum.
_TLV = Regulator("TLV1117LV33DCYR", 0.011, 1, 0.7, None, None)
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
    regulator: Regulator = _AMS

    def margins(self, trial: Trial) -> dict[str, float]:
        """Return signed headroom. Use zero series drop at the hot corner."""
        r = self.regulator
        input_a = trial.load_a + r.ground_a
        differential = self.input_v.low - input_a * trial.loop_ohm - self.output_v.high
        loss = (self.input_v.high - self.output_v.low) * trial.load_a
        loss += self.input_v.high * r.ground_a
        margins = {
            "source_a": trial.source_a - input_a,
            "rated_output_a": r.rated_a - trial.load_a,
            "dropout_v": differential - r.dropout_v,
            "junction_c": _MAX_C - trial.ambient_c - trial.theta_ja * loss,
        }

        if r.operating_v is not None:
            margins["operating_v"] = differential - r.operating_v
        if r.max_w is not None:
            margins["dissipation_w"] = r.max_w - loss
        return margins

    def load_ceiling(self, trial: Trial) -> float | None:
        """Invert the DC margins. None means the trial fails even at no load."""
        r = self.regulator
        vin = self.input_v.high
        allowed_w = (_MAX_C - trial.ambient_c) / trial.theta_ja
        if r.max_w is not None:
            allowed_w = min(r.max_w, allowed_w)
        hot_a = (allowed_w - vin * r.ground_a) / (vin - self.output_v.low)
        max_a = min(trial.source_a - r.ground_a, r.rated_a, hot_a)
        drop_v = (
            self.input_v.low - self.output_v.high - max(r.dropout_v, r.operating_v or 0)
        )
        if trial.loop_ohm:
            max_a = min(max_a, drop_v / trial.loop_ohm - r.ground_a)
        if drop_v < 0 or max_a < 0:
            return None
        return max_a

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


def _check_regulator(flat: Circuit, expected: Regulator) -> int:
    """Check the shared DC assumptions on the netlist under review."""
    regulator = flat.parts["PWR/U1"]
    if (
        regulator.value != expected.value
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
    shunts = {
        p.part
        for p in flat.nets["3V3"].pins
        if p.part.ref.endswith(("/FI1/RAV", "/FI1/RBV", "/FI1/RWD"))
    }
    if any(r.value != "470" or r.dnp for r in shunts):
        raise ValueError("recheck high-side fault resistor and tolerance")
    return len(shunts)


def _contracts(board: Circuit) -> tuple[Interval, Interval]:
    power = board.instances["PWR"]
    vin = power.circuit.ports["5V"].sink
    vout = power.circuit.ports["3V3"].source
    if vin is None or vout is None:
        raise ValueError("missing voltage contracts")
    return vin.voltage, vout.voltage


def x035_supply(flat: Circuit, fixture: Circuit) -> Supply:
    """Recover the direct rail attachments after layout flattens the hierarchy.

    Use the source fixture only for its original voltage contracts. Include
    control inputs on switched rails, even when their IC draws VCC elsewhere.
    """
    shunts = _check_regulator(flat, _TLV)
    for key, value, net in (("Cin", "10u", "5V"), ("Cout", "22u", "3V3")):
        part = flat.parts[f"PWR/{key}"]
        if (
            part.dnp
            or part.value != value
            or part.symbol.ref != "Device:C"
            or {p.net for p in part.pins} != {flat.nets[net], flat.nets["GND"]}
        ):
            raise ValueError(f"recheck {key} on the X035 inlet")
    intermediate = f"T{MEASUREMENT_TILE}/F8_sns"
    rails = ("3V3", intermediate, *(f"T{i}/3V3N" for i in range(TILE_COUNT)))
    loads = {
        f"{rail}:{p.part.ref}"
        for rail in rails
        for p in flat.nets[rail].pins
        if not p.part.dnp
        and p.part.ref != "PWR/U1"
        and p.part.symbol.ref not in {"Device:C", "Connector:TestPoint"}
    }
    return Supply(*_contracts(fixture), tuple(sorted(loads)), shunts, _TLV)


def supply(board: Circuit) -> Supply:
    """Identify 3V3 consumers and check the assumed single VBUS load."""
    power = board.instances["PWR"]
    shunts = _check_regulator(board.flatten(), _AMS)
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
    return Supply(*_contracts(board), tuple(sorted(loads)), shunts)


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
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument(
        "--discrete", action="store_true", help="use the selected all-0603 X035 capture"
    )
    variant.add_argument(
        "--x035", action="store_true", help="use the earlier X035 comparison capture"
    )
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
    libs = KiCadLibraries.from_env()
    x035 = args.x035 or args.discrete
    fixture = capture(libs, tlv1117lv=True) if x035 else capture(libs)
    if x035:
        from design import x035_discrete, x035_full  # noqa: PLC0415 — requires pcbnew

        board = (
            x035_discrete.selected(libs) if args.discrete else x035_full.capture(libs)
        )
        model = x035_supply(board, fixture)
    else:
        board = fixture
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
        "regulator": asdict(model.regulator),
        "ground_current_basis": "stress assumption" if x035 else "specified maximum",
        "dc_load_ceiling_a": model.load_ceiling(trial),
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
