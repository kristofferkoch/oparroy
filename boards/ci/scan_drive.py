"""Routed scan sensitivity. See docs/scan-drive.md for model boundaries."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import scan_si as si
from boards.ci.scan_paths import Route, scan_routes
from design import x035_ac_ibis as ibis

_DIGEST = "e555368235978acfe6c075dc9fb2da48f4015f1e3d0c15bf639bba717fdad521"
# RP2040 DS Figure 171, see datasheets/RP2040/notes/pinout.md#scan-output-slew.
# Approximate source and sink drops in mV at successive 2 mA intervals.
_DROPS = {
    2: (
        (125, 256, 396, 541, 700, 877, 1073, 1316, 1639, 2171),
        (88, 178, 265, 360, 456, 557, 665, 780, 908, 1047),
    ),
    4: (
        (87, 176, 265, 358, 452, 555, 662, 774, 896, 1031, 1181, 1349),
        (61, 119, 180, 240, 303, 366, 431, 499, 569, 643, 719, 798),
    ),
    8: (
        (59, 106, 162, 214, 270, 326, 386, 443, 508, 569, 634, 704, 774, 849, 921),
        (38, 74, 110, 148, 187, 225, 261, 301, 342, 380, 420, 463, 506, 548, 590),
    ),
    12: (
        (45, 92, 134, 181, 228, 274, 321, 372, 424, 471, 527, 578, 634, 690, 749),
        (31, 63, 94, 126, 157, 189, 222, 254, 288, 321, 353, 387, 422, 458, 491),
    ),
}
_EDGES = ("Rising Waveform", "Falling Waveform")
_VMEAS = 1.65
_STEP = 0.025
_START = 2
_DWELL = 125


def pad_table(drive: int, *, flat: bool) -> str:
    """Return I out of the pad node vs pad voltage minus internal command."""
    high, low = _DROPS[drive]
    pairs: list[tuple[int, float]] = [(-v, -i * 2.0) for i, v in enumerate(high, 1)][
        ::-1
    ]
    pairs.append((0, 0))
    pairs.extend((v, i * 2) for i, v in enumerate(low, 1))
    if flat:
        pairs = [(-5000, pairs[0][1]), *pairs, (5000, pairs[-1][1])]
    else:
        for k, j in ((0, 1), (-1, -2)):
            x, y = pairs[k]
            u, w = pairs[j]
            end = 5000 if x > 0 else -5000
            pairs.insert(
                0 if k == 0 else len(pairs), (end, y + (end - x) * (y - w) / (x - u))
            )
    return ",".join(f"{v}m,{i}m" for v, i in pairs)


def read_model(path: Path) -> str:
    """Accept only the audited D pin table and selector revision."""
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != _DIGEST:
        raise ValueError("expected NXP hc165.ibs revision 1.0")
    return data.decode("ascii")


def package(text: str, pin: str, tag: str, terminal: str, die: str) -> list[str]:
    """Place the D package between the terminal and the die."""
    block = text.split("[Component]      74HC165_D\r\n")[1].split(
        "[Component]", maxsplit=1
    )[0]
    r, inductance, c = next(
        line.split()[-3:] for line in block.splitlines() if line.split()[:1] == [pin]
    )
    return [
        f"Rpkg{tag} {terminal} lead{tag} {r}",
        f"Lpkg{tag} lead{tag} {die} {inductance}",
        f"Cpkg{tag} {terminal} 0 {c}",
    ]


def receiver(text: str, pin: str, tag: str, terminal: str) -> list[str]:
    """Attach the typical 165 input clamps and die capacitance."""
    model = ibis.TableModel(text, 1, "HC165_IN_33")
    die = f"in{tag}"
    low = ibis.pwl(model.curve("GND_clamp"))
    high = ibis.pwl(model.curve("POWER_clamp"))
    return [
        *package(text, pin, tag, terminal, die),
        f"Cdie{tag} {die} 0 {model.capacitance}",
        f"Bg{tag} {die} 0 I=pwl(v({die}),{low})",
        f"Bp{tag} {die} vdd I=pwl(v(vdd,{die}),{high})",
    ]


def network(
    text: str, route: Route, pf: float, *, fine: bool = False
) -> tuple[list[str], list[str], str]:
    """Resolve the X035 receiver types by their physical scan pins."""
    copper, pins = si.ladder(route, fine=fine)
    lines = ["CI scan sensitivity", "Vdd vdd 0 3.3", *copper]
    outputs = []
    for i, pin in enumerate(route.paths):
        number = pin.split(".")[1]
        node = pins[pin]
        if number in {"1", "2", "10"}:
            lines.extend(receiver(text, number, str(i), node))
            node = f"in{i}"
        elif number in {"11", "12", "14", "31"}:
            lines.append(f"Cin{i} {node} 0 {pf}p")
        else:
            raise ValueError(f"unexpected scan receiver {pin}")
        outputs.append(f"v({node})")
    return lines, outputs, pins[route.driver]


@dataclass(frozen=True)
class Source:
    """Ohms specify external series R for RP2040 or total R for a 595."""

    drive_ma: int
    ramp_ns: float
    flat: bool
    ohm: int = 0
    pad_pf: float = 0


def pulse(  # noqa: PLR0913 — excitation and resolution vary independently
    text: str,
    route: Route,
    pf: int,
    src: Source,
    *,
    idle_high: bool = False,
    fine: bool = False,
) -> dict[str, si.Pulse]:
    """Drive one full cycle and bound all receiver crossings."""
    deck, outputs, pad = network(text, route, pf, fine=fine)
    ramp = src.ramp_ns
    initial, active = (3.3, 0) if idle_high else (0, 3.3)
    deck.append(
        f"Vcmd cmd 0 pulse({initial} {active} {_START}n "
        f"{ramp}n {ramp}n {_DWELL - ramp}n 1u)"
    )
    if src.ohm < 0:
        raise ValueError("negative source resistance")
    if src.drive_ma:
        if src.ohm:
            deck.append(f"Rseries gpio {pad} {src.ohm}")
            pad = "gpio"
        if src.pad_pf:
            deck.append(f"Cgpio {pad} 0 {src.pad_pf}p")
        table = pad_table(src.drive_ma, flat=src.flat)
        deck.append(f"Bpad {pad} 0 I=pwl(v({pad},cmd),{table})")
    else:
        deck.append(f"Rpad {pad} cmd {src.ohm}")
    with TemporaryDirectory() as tmp:
        times, *waves = si.transient(
            deck, outputs, Path(tmp), _START + 2 * _DWELL, _STEP / 2 if fine else _STEP
        )
    ns = [s * 1e9 - _START for s in times]
    cut = next(i for i, t in enumerate(ns) if t >= _DWELL)
    later = [t - _DWELL for t in ns[cut:]]
    result = {}
    for pin, wave in zip(route.paths, waves, strict=True):
        rise, fall = (wave[cut:], wave[:cut]) if idle_high else (wave[:cut], wave[cut:])
        result[pin] = {
            "rise": si.edge(later if idle_high else ns[:cut], rise),
            "fall": si.edge(ns[:cut] if idle_high else later, [3.3 - v for v in fall]),
        }
    return result


def q7_edge(ns: list[float], ref: list[float], wave: list[float]) -> si.Edge:
    """Keep sample bounds for margin checks and interpolate only for diagnostics."""
    anchor = next(i for i, v in enumerate(ref) if v >= _VMEAS)
    result = si.edge(ns, wave)
    return si.Edge(
        result.first_ns - ns[anchor],
        result.settled_ns - ns[anchor - 1],
        result.reversals,
        result.peak_v,
        result.trough_v,
        result.midpoint_ns - si.midpoint(ns, ref),
        "q7_50pf_midpoint",
    )


def q7(text: str, route: Route, pf: int) -> dict[str, si.Pulse]:
    """Express the receiver window relative to Q7's 50 pF timing fixture."""
    model = ibis.TableModel(text, 1, "HC165_STDOUTN_33")
    (pin,) = route.paths
    pulse_edges = {}
    for edge, direction in zip(_EDGES, ("rise", "fall"), strict=True):
        deck, outputs, pad = network(text, route, pf)
        deck.extend(
            [
                model.sources(edge),
                model.driver("a"),
                *package(text, "9", "q", pad, "diea"),
                model.driver("b"),
                *package(text, "9", "ref", "ref", "dieb"),
                "Cref ref 0 50p",
                "Rref ref 0 1meg",
            ]
        )
        with TemporaryDirectory() as tmp:
            t, ref, wave = si.transient(
                deck, ["v(ref)", *outputs], Path(tmp), 60, _STEP
            )
        if direction == "fall":
            ref, wave = ([3.3 - v for v in values] for values in (ref, wave))
        pulse_edges[direction] = q7_edge([v * 1e9 for v in t], ref, wave)
    return {pin: pulse_edges}


def reversals(wave: dict[str, si.Pulse]) -> int:
    """Count threshold returns across both edges of every receiver."""
    return sum(e.reversals for pair in wave.values() for e in pair.values())


def excursion(wave: dict[str, si.Pulse]) -> float:
    """Largest excursion outside the rails on either normalized polarity."""
    return max(
        max(0.0, e.peak_v - 3.3, -e.trough_v)
        for pair in wave.values()
        for e in pair.values()
    )


def pair_metrics(
    clock: dict[str, si.Pulse], commit: dict[str, si.Pulse], period: int
) -> dict[str, float]:
    """Use the idle-high COMMIT release for both control latch and observation."""
    budgets = si.commit_budgets({"srclk": clock, "commit": commit}, period)
    return {
        "clock_returns": reversals(clock),
        "clock_excursion_v": excursion(clock),
        "commit_excursion_v": excursion(commit),
        "commit_returns": reversals(commit),
        "last_shift_to_commit_ns": min(
            float(v["last_shift_to_commit_ns"]) for v in budgets.values()
        ),
        "commit_to_next_shift_ns": min(
            float(v["commit_to_next_shift_ns"]) for v in budgets.values()
        ),
        "min_control_delay_minus_hold_ns": max(
            float(v["min_control_delay_minus_hold_ns"])
            for v in budgets.values()
            if "min_control_delay_minus_hold_ns" in v
        ),
        "commit_low_ns": min(
            _DWELL + w["rise"].first_ns - w["fall"].settled_ns for w in commit.values()
        ),
    }


def shift_metrics(
    routes: dict[str, Route], variants: list[si.Signals]
) -> dict[str, float]:
    """Take the tightest 4 MHz constraints over the four serial driver scenarios."""
    budgets = [si.shift_budgets(routes, waves, 250) for waves in variants]
    links = [
        b for row in budgets for net, b in row.items() if net.startswith("PLANE/chain_")
    ]
    return {
        "min_delay_minus_hold_ns": max(v.min_delay_minus_hold_ns for v in links),
        "max_delay_plus_setup_ns": min(v.max_delay_plus_setup_ns for v in links),
        "sdo_setup_ns": min(row["sdo"].max_delay_plus_setup_ns for row in budgets),
        "sdi_setup_ns": min(row["sdi"].max_delay_plus_setup_ns for row in budgets),
        "data_returns": max(
            sum(reversals(w) for n, w in waves.items() if n != "srclk")
            for waves in variants
        ),
    }


def sweep(
    text: str,
    routes: dict[str, Route],
    jobs: int,
    clock_ohms: tuple[int, ...] = (),
    commit_ohms: tuple[int, ...] = (),
) -> list[dict[str, object]]:
    """Cross pad curves and edge assumptions, sharing identical simulations."""
    resistances = tuple(dict.fromkeys((0, *clock_ohms)))
    latch = tuple(dict.fromkeys((0, *commit_ohms))) if commit_ohms else ()
    if min((*resistances, *latch)) < 0:
        raise ValueError("negative source resistance")
    pads = ("sdo",) if latch else ("commit", "sdo")
    obs = ("sdi", "PLANE/chain_obs1")
    serial = set(routes) - set(pads) - set(obs) - {"oe_n", "srclk", "commit"}
    cases: list[dict[str, object]] = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for pf in (4, 8):
            registers = {n: q7(text, routes[n], pf) for n in obs}
            chains = {
                (ohm, ramp): {
                    n: pulse(text, routes[n], pf, Source(0, ramp, flat=False, ohm=ohm))
                    for n in sorted(serial)
                }
                for ohm, ramp in product((20, 50), (1, 5))
            }
            sources = [
                Source(*args)
                for args in product(_DROPS, (1, 2, 3, 4, 5, 10, 20), (True, False))
            ]
            pending = {
                src: {n: pool.submit(pulse, text, routes[n], pf, src) for n in pads}
                for src in sources
            }
            clocks = {
                (src, resistance): pool.submit(
                    pulse, text, routes["srclk"], pf, replace(src, ohm=resistance)
                )
                for resistance, src in product(resistances, sources)
            }
            commits = {
                replace(src, ohm=ohm): pool.submit(
                    pulse,
                    text,
                    routes["commit"],
                    pf,
                    replace(src, ohm=ohm),
                    idle_high=True,
                )
                for ohm, src in product(latch, sources)
            }
            for (src, resistance), clock in clocks.items():
                cpu = {n: f.result() for n, f in pending[src].items()}
                cpu["srclk"] = clock.result()
                if latch:
                    shift = shift_metrics(
                        routes, [cpu | c | registers for c in chains.values()]
                    )
                    for ma, ohm in product(_DROPS, latch):
                        target = replace(src, drive_ma=ma, ohm=ohm)
                        cases.append(
                            {
                                "clock_ma": src.drive_ma,
                                "clock_ohm": resistance,
                                "commit_ma": ma,
                                "commit_ohm": ohm,
                                "ramp_ns": src.ramp_ns,
                                "flat": src.flat,
                                "load_pf": pf,
                                **shift,
                                **pair_metrics(
                                    cpu["srclk"], commits[target].result(), 250
                                ),
                            }
                        )
                    continue
                for (ohm, ramp), chain in chains.items():
                    signals = cpu | chain | registers
                    cases.append(
                        {
                            "pad": {
                                "drive_ma": src.drive_ma,
                                "ramp_ns": src.ramp_ns,
                                "flat": src.flat,
                            },
                            "clock_series_ohm": resistance,
                            "hc595_ohm": ohm,
                            "load_pf": pf,
                            "hc595_ramp_ns": ramp,
                            "signals": signals,
                            "threshold_returns": [
                                f"{n} {p} {d}"
                                for n, values in signals.items()
                                for p, edges in values.items()
                                for d, e in edges.items()
                                if e.reversals
                            ],
                            "timing": [
                                si.timing(routes, signals, period)
                                for period in (1000, 250)
                            ],
                        }
                    )
    return cases


def main() -> None:
    """Emit board-bound scenarios without redistributing the IBIS file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("hc165", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument(
        "--clock-ohms",
        nargs="+",
        type=int,
        default=(),
        help="SRCLK series resistances in ohms (0 automatically included)",
    )
    parser.add_argument(
        "--commit-ohms",
        nargs="+",
        type=int,
        default=(),
        help="pair idle-high COMMIT settings with SRCLK and emit compact 4 MHz budgets",
    )
    args = parser.parse_args()
    text = read_model(args.hc165)
    errors = [
        ibis.verify_fixture(ibis.TableModel(text, c, "HC165_STDOUTN_33"), edge)
        for c in (1, 2, 3)
        for edge in _EDGES
    ]
    path = args.board
    raw = path.read_bytes()
    mapping = json.loads(path.with_name("placement-map.json").read_text())
    routes = scan_routes(pcbnew.LoadBoard(str(path)), mapping)
    if "SUP/RP1" not in mapping.values():
        raise ValueError("expected discrete AC fixture")
    if path.read_bytes() != raw:
        raise ValueError("board changed during extraction")
    results = sweep(
        text, routes, args.jobs, tuple(args.clock_ohms), tuple(args.commit_ohms)
    )
    json.dump(
        {
            "board_sha256": hashlib.sha256(raw).hexdigest(),
            "hc165_sha256": _DIGEST,
            "max_fixture_error_v": max(errors),
            "slew_mapping": "unknown",
            "device_margins": "unchecked",
            "cases": results,
        },
        sys.stdout,
        default=asdict,
        indent=2,
        allow_nan=False,
    )


if __name__ == "__main__":
    main()
