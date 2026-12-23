"""Standalone X035 controlled-slew power branch. No routed board changes."""

from __future__ import annotations

import argparse
import json
import math
import sys
from typing import TYPE_CHECKING, ClassVar

from design.ci_restart import capacitance
from design.parts_db import C0603, PARTS, R0603, R082
from oparroy.dsl import (
    Circuit,
    KiCadLibraries,
    TypedPart,
    check,
    emit_netlist,
    parse_value,
    raise_on_errors,
    solve,
)

if TYPE_CHECKING:
    from oparroy.dsl import Net, SymbolTable


class _Switch(TypedPart):
    """DBV pin map from datasheets/TPS22917/notes/facts.md#connections."""

    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "vin": "1",
        "gnd": "2",
        "on": "3",
        "ct": "4",
        "qod": "5",
        "out": "6",
    }

    def __init__(  # noqa: PLR0913 — one argument per net
        self,
        *,
        vin: Net,
        gnd: Net,
        on: Net,
        ct: Net,
        out: Net,
        value: str | None = None,
        footprint: str | None = None,
    ) -> None:
        super().__init__(
            value,
            footprint,
            {"vin": vin, "gnd": gnd, "on": on, "ct": ct, "qod": out, "out": out},
        )


Tps22917 = PARTS.bind("tps22917", _Switch, class_name="Tps22917")


def capture(symbols: SymbolTable, *, measurement: bool = False) -> Circuit:
    """Keep the measurement shunt downstream of both pass and discharge paths."""
    board = Circuit("x035-switch", symbols)
    supply = board.port("3V3")
    ground = board.port("GND")
    enable = board.port("POWER_ON")
    tile = board.port("3V3N")
    ct = board.net("ct")
    out = board.port("F8_sns") if measurement else tile
    board.part("U1", Tps22917(vin=supply, gnd=ground, on=enable, ct=ct, out=out))
    board.part("RPW", R0603("47k", a=enable, b=ground))
    board.part("CT", C0603("1n", a=ct, b=supply))
    board.part("Cin", C0603("1u", a=supply, b=ground))
    if measurement:
        board.part("RSH", R082("R082", a=out, b=tile))
    # Include the existing switched bypass pair exactly once in this trial.
    board.part("C1", C0603("100n", a=tile, b=ground))
    board.part("C2", C0603("10u", a=tile, b=ground))
    return board


def _check_path(board: Circuit) -> float:
    """Verify active-high logic, bypass and discharge before crediting a shunt."""

    def require(ref: str, value: str, *nets: str) -> None:
        part = board.parts[ref]
        if (
            part.dnp
            or part.value != value
            or any(
                part.pin(i).net is not board.nets[net]
                for i, net in enumerate(nets, start=1)
            )
        ):
            raise ValueError(f"recheck {ref} before screening the switch")

    out = "F8_sns" if "F8_sns" in board.ports else "3V3N"
    require("U1", "TPS22917DBVR", "3V3", "GND", "POWER_ON", "ct", out, out)
    require("RPW", "47k", "POWER_ON", "GND")
    require("Cin", "1u", "3V3", "GND")
    if out == "F8_sns":
        require("RSH", "R082", out, "3V3N")
        return 0.082
    return 0


def screen(board: Circuit, *, qod_ohm: float, injected_a: float) -> dict[str, float]:
    """Check sensitivity to the trial discharge and fastest slew assumptions."""
    if not (0 < qod_ohm < math.inf and 0 <= injected_a < math.inf):
        raise ValueError("invalid discharge assumptions")
    ct = board.parts["CT"]
    if (
        ct.dnp
        or not isinstance(ct.value, str)
        or {p.net for p in ct.pins} != {board.nets["ct"], board.nets["3V3"]}
    ):
        raise ValueError("fit CT from pin 4 to VIN")
    pf = parse_value(ct.value, family="capacitor") * 1e12
    # The TI coefficients only apply above 100 pF at 3.6 and 5 V.
    if pf * 0.9 < 100:  # noqa: PLR2004
        raise ValueError("CT below timing table range")
    farads = capacitance(board, "3V3N") * 1.2
    # datasheets/TPS22917/notes/facts.md#timing-and-isolation
    # 5 V slew coefficient as sensitivity case, no guaranteed maximum.
    slew = 2300 / (pf * 0.9)
    peak = farads * slew * 1000 + 0.01
    path = qod_ohm + _check_path(board)
    asymptote = injected_a * path
    off_v = asymptote + (3.4 - asymptote) * math.exp(-0.016 / (path * farads))
    return {
        "nominal_on_s": pf * 3.8e-6,
        "nominal_rise_s": pf * 1.6e-6,
        "trial_peak_a": peak,
        "branch_margin_a": 0.05 - peak,
        "residual_v": off_v,
        "discharge_margin_v": 0.1 - off_v,
    }


def main() -> int:
    """Emit a trial netlist or compare discharge resistances."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurement", action="store_true")
    parser.add_argument("--netlist", action="store_true")
    args = parser.parse_args()
    libs = KiCadLibraries.from_env()
    board = capture(libs, measurement=args.measurement)
    raise_on_errors(solve(board).issues)
    raise_on_errors(check(board, footprints=libs))
    if args.netlist:
        sys.stdout.write(emit_netlist(board))
        return 0
    rows = {r: screen(board, qod_ohm=r, injected_a=321e-6) for r in (150, 250, 300)}
    json.dump(rows, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return int(
        any(
            min(row["branch_margin_a"], row["discharge_margin_v"]) < 0
            for row in rows.values()
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
