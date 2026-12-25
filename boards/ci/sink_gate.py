"""Compare unterminated CI NFET loads on discharge and enable."""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby, product
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import fdv_gate as fd
from boards.ci import scan_si as si

_MARKER_V = 0.7
_DC_A = 0.035
_SAMPLE_S = 99.999e-9  # Allow 1 ps for the nominal 100 ns endpoint.


def chip(g: fd.Gate) -> str:
    """Group by the physical shift register."""
    return g.route.driver.split(".")[0]


def groups(gates: list[fd.Gate]) -> list[list[fd.Gate]]:
    """Exercise each pin alone and all sink outputs per package together."""
    result = [[g] for g in gates]
    for _, items in groupby(sorted(gates, key=chip), key=chip):
        bank = list(items)
        if len(bank) > 1:
            result.append(bank)
    return result


def simulate(  # noqa: PLR0913 — independent model and fixture controls
    bank: list[fd.Gate],
    case: fd.Case,
    lib: str,
    pins: fd.Pins,
    *,
    enable: bool = False,
    small_sink: bool = False,
    extra_via_nh: float = 0,
    mask: int | None = None,
) -> dict[str, str | float]:
    """Share power pins across independent NINV3 output cores."""
    pull = "10k" if small_sink else "47k"
    command, static = ("en", "data") if enable else ("data", "en")
    active = (1 << len(bank)) - 1 if mask is None else mask
    deck = [
        "gate screen",
        lib,
        fd._OPTIONS,  # noqa: SLF001
        f".temp {case.temp}",
        f"Vdd vdd 0 {case.supply}",
        f"Vstatic {static} 0 {case.supply if enable else 0}",
        f"Vin {command} 0 pulse({case.supply} 0 2n {case.ramp}n {case.ramp}n 3u 6u)",
    ]
    signals = ["i(Lpin8)", "i(Lpin16)", "v(ref)"]
    for i, g in enumerate(bank):
        lines, nodes = si.ladder(g.route, ohm_per_mm=0.0033, extra_via_nh=extra_via_nh)
        target = nodes[g.fet]
        package = fd.package(pins, int(g.route.driver.split(".")[1]))
        if i == 0:
            deck.extend(package[3:])
        data = "data" if active & (1 << i) else "0"
        deck.extend(
            [
                f".subckt branch{i} data en power ref terminal q launch",
                "Xdriver data en out power ref NINV3",
                *package[:3],
                f"Vwire launch {nodes[g.route.driver]} 0",
                *lines,
                f"Rpd {nodes[g.pull]} 0 {pull}",
                f"Rg {target} gg {case.ohm or '1m'}",
                f"Cgate gg 0 {case.pf}p",
                f"Etest terminal 0 {target} 0 1",
                ".ends",
                f"Xg{i} {data} en power ref gate{i} q{i} launch{i} branch{i}",
                f"Vs{i} q{i} launch{i} 0",
            ]
        )
        signals.extend([f"v(gate{i})", f"i(Vs{i})"])
    steps = (0.05, 0.025, 0.0125, 0.00625)
    end = 100
    if case.pf >= 630:  # noqa: PLR2004
        end = 1800 if case.process == "slow" else 700
        steps = (0.2, 0.1, 0.05, 0.025)
    for step in steps:
        with TemporaryDirectory() as tmp:
            try:
                time, ground, supply, bounce, *waves = si.transient(
                    deck, signals, Path(tmp), end, step
                )
                break
            except ValueError as exc:
                if "Timestep too small" not in str(exc) or step == steps[-1]:
                    raise
    volts = waves[::2]
    currents = waves[1::2]
    extra: dict[str, str | float] = {}
    if mask is not None:
        quiet = [
            (max(w), g.net)
            for i, (w, g) in enumerate(zip(volts, bank, strict=True))
            if not active & (1 << i)
        ]
        peak, victim = max(quiet, default=("", ""))
        extra = {
            "mask": mask,
            "quiet_net": victim,
            "quiet_peak_V": peak,
            "initial_max_V": max(w[0] for w in volts),
            "last_above_0.7_ns": max(
                (
                    1e9 * t
                    for t, row in zip(time, zip(*volts, strict=True), strict=True)
                    if max(row) >= _MARKER_V
                ),
                default="",
            ),
        }
    return {
        **extra,
        "edge": "enable" if enable else "fall",
        "at100_max_V": max(
            w[next(k for k, t in enumerate(time) if t >= _SAMPLE_S)] for w in volts
        ),
        "final_min_V": min(w[-1] for w in volts),
        "final_max_V": max(w[-1] for w in volts),
        "nets": " ".join(g.net for g in bank),
        "pins": " ".join(g.route.driver for g in bank),
        "process": case.process,
        "V": case.supply,
        "C": case.temp,
        "pF": case.pf,
        "pull": pull,
        "step_ns": step,
        "min_V": min(map(min, volts)),
        "max_V": max(map(max, volts)),
        "Q_mA": 1000 * max(abs(x) for w in currents for x in w),
        "GND_mA": 1000 * max(map(abs, ground)),
        "bounce_V": max(map(abs, bounce)),
        "VCC_mA": 1000 * max(map(abs, supply)),
        "above35_ns": 1e9
        * max(
            sum(time[k] - time[k - 1] for k in range(1, len(time)) if abs(w[k]) > _DC_A)
            for w in currents
        ),
    }


def main() -> None:
    """Write one CSV record per bank, load and operating point."""
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("board", "archive", "ibis"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--enable", action="store_true")
    parser.add_argument(
        "--bank", help="Sweep all data masks on one package, bit 0 first"
    )
    parser.add_argument(
        "--small-sink",
        action="store_true",
        help="Trial 10k pulls with the two 2SK3018 loads on the original local routes",
    )
    parser.add_argument(
        "--integrated",
        action="store_true",
        help="Require fitted 2SK3018 sinks and 10k pulls",
    )
    parser.add_argument(
        "--extra-via-nh",
        type=float,
        default=0,
        help="Hypothetical added loop inductance at every signal via, in nH",
    )
    args = parser.parse_args()
    if args.integrated:
        args.small_sink = True
    libs, pins = fd.models(args.archive, args.ibis)
    gates = fd.extract(pcbnew.LoadBoard(str(args.board)), integrated=args.integrated)
    masks: list[int | None] = [None]
    if args.bank:
        bank = [g for g in gates if chip(g) == args.bank]
        if not bank:
            parser.error("no sinks on this package")
        masks = list(range(1 << len(bank)))
        banks = [bank]
    else:
        banks = groups(gates)
    cases = [
        fd.Case(*corner, 6, pf, rg)
        for corner, (pf, rg) in product(
            [("nomi", 3.3, 25), ("fast", 3.3, 25), ("fast", 3.6, -40), ("slow", 3, 85)],
            [(13, 0), (39, 0)]
            if args.small_sink
            else [(13, 0), (39, 0), (630, 3), (1556, 3)],
        )
    ]

    def run(pair: tuple[list[fd.Gate], fd.Case, int | None]) -> dict[str, str | float]:
        bank, case, mask = pair
        return simulate(
            bank,
            case,
            libs[case.process],
            pins,
            enable=args.enable,
            mask=mask,
            small_sink=args.small_sink,
            extra_via_nh=args.extra_via_nh,
        )

    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(run, product(banks, cases, masks)))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
