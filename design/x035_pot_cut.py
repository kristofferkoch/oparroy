"""Screen a stuck PWM selector at cut. See docs/x035-switch.md#pot-override."""

from __future__ import annotations

import json
import math
import sys
from typing import TYPE_CHECKING, Literal

from boards.ci.x035_integrated_route import placement
from design.ci_restart import capacitance, measure
from design.x035_power_trial import FIXED
from design.x035_tps import PWM_QUIET_MS
from oparroy.dsl import KiCadLibraries

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

# Sensitivity points, including a weak low plus net filter leakage.
_HIGH = 3.4
_FILTER_R = 10_500
_FILTER_C = 120e-9
_LOW = 0.1 + 5e-6 * _FILTER_R
DRAIN_S = PWM_QUIET_MS / 1000
_PAD_HEADROOM = 0.3


def banks(board: Circuit) -> dict[str, float]:
    """Require the fitted filter, series resistor, selector and tile supply."""
    result = {}
    parts = board.parts
    for tile, pin in ((1, 17), (3, 18), (5, 27), (7, 28)):
        key = f"T{tile}"
        rail = key + "/3V3N"
        filt = key + "/H1_filt"
        mux = key + "/FI1/SWPOT"
        rsp = key + "/RSP"
        core = key + "/CORE/U1"
        for ref, value, pins in (
            (
                f"Xswitch{tile}",
                "TPS22919DCKR",
                ("3V3", "GND", key + "/POWER_ON", None, rail, rail),
            ),
            (key + "/FI1/RPF", "10k", (key + "/POT_PWM", filt)),
            (key + "/FI1/CPF", "100n", (filt, "GND")),
            (
                mux,
                "74LVC1G3157",
                (
                    filt,
                    "GND",
                    key + "/pot_w#a",
                    key + "/pot_w#b",
                    "3V3",
                    key + "/POT_SEL",
                ),
            ),
            (rsp, "1k", (key + "/pot_w#b", key + "/pot")),
            (key + "/POT1", "10k", (rail, key + "/pot_w#a", "GND")),
        ):
            part = parts[ref]
            if (
                part.dnp
                or part.value != value
                or any(
                    part.pin(i).net is not (board.nets[net] if net else None)
                    for i, net in enumerate(pins, 1)
                )
            ):
                raise ValueError(f"recheck {ref} before modeling a cut")
        if (
            parts["SUP/U1"].dnp
            or parts[core].dnp
            or parts["SUP/U1"].pin(pin).net is not board.nets[key + "/POT_PWM"]
            or parts[core].pin(10).net is not board.nets[key + "/pot"]
            or parts[core].pin(6).net is not board.nets[rail]
            or len(board.nets[filt].pins) != 3  # noqa: PLR2004 — RPF, CPF and mux
        ):
            raise ValueError(f"recheck {key} PWM and supply paths")
        result[key] = capacitance(board, rail)
    return result


def simulate(
    tile_f: float, *, low_s: float | Literal["high", "float"]
) -> dict[str, float]:
    """Compare an open pad to a hypothetical clamp at VDD + 0.3 V."""
    # Zero begins sinking at the instant of the cut.
    source = _HIGH if isinstance(low_s, str) else _LOW
    start = _HIGH
    if not isinstance(low_s, str):
        start = source + (_HIGH - source) * math.exp(-low_s / (_FILTER_R * _FILTER_C))
    deck = [
        "* Selected filter, duplicate tile rails for independent pad models",
        f"Vdrive drive 0 {source}",
    ]
    for name in ("open", "clamped"):
        if low_s != "float":
            deck.append(f"Rf{name} drive f{name} {_FILTER_R}")
        deck += [
            f"Cf{name} f{name} 0 {_FILTER_C} ic={start}",
            f"Ct{name} t{name} 0 {tile_f} ic={_HIGH}",
            f"Rq{name} t{name} 0 {FIXED.discharge_ohm}",
            f"Rpot{name} t{name} 0 10k",
        ]
    # With an open pad, RSP carries no current. With a clamp, use the
    # filter voltage above its knee across RSP, neglecting mux resistance.
    deck += [
        f"Bfeed fclamped sense i=max(0,v(fclamped,tclamped)-{_PAD_HEADROOM})/1k",
        "Vmeter sense tclamped 0",
        "Bdelta delta 0 v=v(fopen,topen)",
        ".tran 1u 10m uic",
        ".meas tran excess_v max v(delta)",
        ".meas tran peak_a max i(Vmeter)",
        ".meas tran final_a find i(Vmeter) at=9.99m",
        ".end",
    ]
    return {
        "initial_v": start,
        **measure("\n".join(deck) + "\n", ("excess_v", "peak_a", "final_a")),
    }


def main() -> None:
    """Compare a fully charged filter with short and extended low pulses."""
    board, _ = placement(KiCadLibraries.from_env())
    tiles = banks(board)
    (tile_f,) = set(tiles.values())
    cases: dict[str, float | Literal["high", "float"]] = {
        "high": "high",
        "float": "float",
        "at_cut": 0.0,
        "one_ms": 0.001,
        "drained": DRAIN_S,
    }
    rows = {k: simulate(tile_f, low_s=t) for k, t in cases.items()}
    json.dump({"tile_f": tiles, "low_s": cases, "results": rows}, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
