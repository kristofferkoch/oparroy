"""Sweep routed scan edges with ngspice. All device parameters are scenarios.

Run python -m boards.ci.scan_si PATH/TO/oparroy-ci.kicad_pcb in the dev shell.
See docs/scan-plane.md#routed-edge-screen for the assumptions and limits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import pcbnew

from boards.ci.scan_paths import Distance, Route, scan_routes

if TYPE_CHECKING:
    from collections.abc import Iterator

_VDD = 3.3
_START_NS = 2
_DWELL_NS = 125
_STEP_NS = 0.025
_VIA_MM = 1.6
_VIA_PF = 0.5
_Z_OHM = 65
_PS_PER_MM = 6
_MAX_SECTION_MM = 10


@dataclass(frozen=True)
class Scenario:
    """One net, with uniform capacitance or a tuple in route.paths order."""

    driver_ohm: int
    ramp_ns: int
    load_pf: int | tuple[int, ...]
    series_ohm: int


@dataclass(frozen=True)
class Driver:
    """Thevenin resistance and unloaded linear transition duration."""

    ohm: int
    ramp_ns: int


@dataclass(frozen=True)
class Corner:
    """One joint sweep point, with receiver loads independent of drivers."""

    supervisor: Driver
    register: Driver
    rp2040_pf: int
    hc595_pf: int
    hc165_pf: int
    series_ohm: int

    def scenario(self, net: str, route: Route) -> Scenario:
        """Resolve the receiver pin roles before building the SPICE network."""
        parallel = net in {"srclk", "commit"}
        source = self.supervisor if parallel or net == "sdo" else self.register
        if net == "srclk":
            loads = {"11": self.hc595_pf, "2": self.hc165_pf}
        elif net == "commit":
            loads = {"12": self.hc595_pf, "1": self.hc165_pf}
        elif net == "sdi":
            loads = {"31": self.rp2040_pf}
        elif net == "sdo" or net.startswith("PLANE/chain_"):
            loads = {"14": self.hc595_pf, "10": self.hc165_pf}
        else:
            raise ValueError(f"unsupported scan net {net}")
        try:
            caps = tuple(loads[p.rsplit(".", 1)[-1]] for p in route.paths)
        except KeyError as exc:
            raise ValueError(f"unexpected receiver pin on {net}: {exc}") from exc
        return Scenario(
            source.ohm, source.ramp_ns, caps, self.series_ohm if parallel else 0
        )


def corners() -> Iterator[Corner]:
    """Keep uniform cases and cross every source and sink family corner."""
    drivers = [Driver(r, t) for r, t in product((20, 50), (1, 5))]
    loads = (4, 8)
    for args in product(drivers, drivers, loads, loads, loads, (0, 33, 68)):
        yield Corner(*args)


@dataclass(frozen=True)
class Edge:
    """Arrival envelope and threshold reversals for a single normalized step."""

    first_ns: float
    settled_ns: float
    reversals: int
    peak_v: float
    trough_v: float
    midpoint_ns: float
    reference: str = "source_start"


def midpoint(times: list[float], levels: list[float]) -> float:
    """Interpolate the first upward 50% crossing on a normalized edge."""
    half = _VDD / 2
    for i, (a, b) in enumerate(pairwise(levels)):
        if a < half <= b:
            return times[i] + (times[i + 1] - times[i]) * (half - a) / (b - a)
    raise ValueError("missing upward midpoint crossing")


def edge(times: list[float], levels: list[float], *, upper: float = 0.7) -> Edge:
    """Bracket the rising edge and count returns at both limits and 50%."""
    if len(times) != len(levels) or not times or not all(map(math.isfinite, levels)):
        raise ValueError("missing or invalid samples")
    low, high = 0.3 * _VDD, upper * _VDD
    if levels[0] >= low or levels[-1] <= high:
        raise ValueError("edge does not span the input band")
    # Round out to the bracketing sample, preserving the full timing window.
    first = next(i for i, v in enumerate(levels) if v >= low)
    last = max(i for i, v in enumerate(levels) if v <= high)
    returns = sum(
        a >= threshold > b
        for a, b in pairwise(levels)
        for threshold in (low, _VDD / 2, high)
    )
    return Edge(
        times[first - 1],
        times[last + 1],
        returns,
        max(levels),
        min(levels),
        midpoint(times, levels),
    )


def _network(route: Route, case: Scenario) -> tuple[list[str], list[str]]:
    lines, pins = ladder(route)
    lines.insert(
        0, f"Rsrc src {pins[route.driver]} {case.driver_ohm + case.series_ohm}"
    )
    outputs = []
    caps = case.load_pf
    if isinstance(caps, int):
        caps = (caps,) * len(route.paths)
    for pin, load in zip(route.paths, caps, strict=True):
        lines.append(f"Cin{len(outputs)} {pins[pin]} 0 {load}p")
        outputs.append(f"v({pins[pin]})")
    return lines, outputs


def ladder(
    route: Route, *, ohm_per_mm: float = 0, fine: bool = False, extra_via_nh: float = 0
) -> tuple[list[str], dict[str, str]]:
    """Build an LC pi ladder on the measured tree including dangling stubs."""
    if route.tree is None:
        raise ValueError("route has no measured tree")
    anchors = route.tree.anchors
    nodes = {
        p: i for i, p in enumerate(sorted({p for e in route.tree.edges for p in e}))
    }
    lines: list[str] = []
    index = 0
    for a, b in route.tree.edges:
        via = a[2] != b[2]
        length = _VIA_MM if via else Distance().along(a, b).length_mm
        count = math.ceil(length / (_MAX_SECTION_MM / 2 if fine else _MAX_SECTION_MM))
        delay_ps = _PS_PER_MM * length / count
        half_pf = (delay_ps / _Z_OHM + (_VIA_PF if via else 0)) / 2
        start = f"p{nodes[a]}"
        for k in range(count):
            end = f"p{nodes[b]}" if k == count - 1 else f"x{index}"
            terminal = end
            if ohm_per_mm and not via:
                terminal = f"r{index}"
                lines.append(
                    f"Rline{index} {terminal} {end} {length * ohm_per_mm / count}"
                )
            inductance_ph = delay_ps * _Z_OHM
            if via:
                inductance_ph += extra_via_nh * 1000 / count
            lines.extend(
                [
                    f"Ca{index} {start} 0 {half_pf}p",
                    f"L{index} {start} {terminal} {inductance_ph}p",
                    f"Cb{index} {end} 0 {half_pf}p",
                ]
            )
            start = end
            index += 1
    pins = {pin: f"p{nodes[node]}" for pin, node in anchors.items()}
    for i, (ref, ohm) in enumerate(route.tree.series):
        lines.append(f"Rlink{i} {pins[ref + '.1']} {pins[ref + '.2']} {ohm}")
    return lines, pins


def _waves(route: Route, case: Scenario, directory: Path) -> list[list[float]]:
    lines, outputs = _network(route, case)
    width = _DWELL_NS - case.ramp_ns
    end = _START_NS + 2 * _DWELL_NS
    deck = [
        "Single scan pulse",
        (
            f"Vsrc src 0 pulse(0 {_VDD} {_START_NS}n "
            f"{case.ramp_ns}n {case.ramp_ns}n {width}n 1u)"
        ),
        *lines,
    ]
    return transient(deck, outputs, directory, end, _STEP_NS)


def transient(
    circuit: list[str], outputs: list[str], directory: Path, end: float, step: float
) -> list[list[float]]:
    """Run a generated ngspice deck with times in ns and verify completion."""
    template = Path(__file__).resolve().parents[2] / "circuits/scan-plane/transient.cir"
    deck = template.read_text().format(
        circuit="\n".join(circuit),
        step=step,
        end=end,
        outputs=" ".join(outputs),
    )
    spice = shutil.which("ngspice")
    if not spice:
        raise FileNotFoundError("ngspice")
    (directory / "scan.cir").write_text(deck)
    run = subprocess.run(  # noqa: S603 — resolved ngspice and generated numeric deck
        [spice, "-n", "-b", "scan.cir"],
        cwd=directory,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    path = directory / "waves"
    if not path.exists():
        raise ValueError(f"missing ngspice results: {run.stderr}")
    rows = [list(map(float, line.split())) for line in path.read_text().splitlines()]
    if not rows or rows[-1][0] * 1e9 < end - step:
        raise ValueError(f"incomplete ngspice results: {run.stderr}")
    return [list(v) for v in zip(*rows, strict=True)]


type Pulse = dict[str, Edge]


def simulate(route: Route, case: Scenario) -> dict[str, Pulse]:
    """Record rise and fall at every receiver in one switching cycle."""
    with TemporaryDirectory() as tmp:
        time, *waves = _waves(route, case, Path(tmp))
    ns = [s * 1e9 - _START_NS for s in time]
    split = next(i for i, t in enumerate(ns) if t >= _DWELL_NS)
    return {
        pin: {
            "rise": edge(ns[:split], wave[:split]),
            "fall": edge(
                [t - _DWELL_NS for t in ns[split:]], [_VDD - v for v in wave[split:]]
            ),
        }
        for pin, wave in zip(route.paths, waves, strict=True)
    }


type Signals = dict[str, dict[str, Pulse]]


@dataclass(frozen=True)
class HoldTerms:
    """Signed contributions in ns for the earliest data polarity."""

    clock_skew_ns: float
    launch_early_ns: float
    capture_late_ns: float
    data_midpoint_advance_ns: float
    data_early_ns: float
    data_direction: str
    data_reference: str
    has_recrossing: bool


@dataclass(frozen=True)
class Budget:
    """Allowed device delays after subtracting simulated interconnect windows."""

    launch: str
    capture: str
    max_delay_plus_setup_ns: float
    min_delay_minus_hold_ns: float
    hold_terms: HoldTerms


def _budget(
    launch: tuple[str, Edge],
    capture: tuple[str, Edge],
    data: Pulse,
    period: int,
) -> Budget:
    a, clk_a = launch
    b, clk_b = capture
    direction = min(data, key=lambda d: data[d].first_ns)
    change = data[direction]
    earliest = change.first_ns
    latest = max(edge.settled_ns for edge in data.values())
    return Budget(
        a,
        b,
        period + clk_b.first_ns - clk_a.settled_ns - latest,
        clk_b.settled_ns - clk_a.first_ns - earliest,
        HoldTerms(
            clock_skew_ns=clk_b.midpoint_ns - clk_a.midpoint_ns,
            launch_early_ns=clk_a.midpoint_ns - clk_a.first_ns,
            capture_late_ns=clk_b.settled_ns - clk_b.midpoint_ns,
            data_midpoint_advance_ns=-change.midpoint_ns,
            data_early_ns=change.midpoint_ns - earliest,
            data_direction=direction,
            data_reference=change.reference,
            has_recrossing=any(e.reversals for e in (clk_a, clk_b, *data.values())),
        ),
    )


def shift_budgets(
    routes: dict[str, Route], signals: Signals, period: int
) -> dict[str, Budget]:
    """Use half-period SDO setup and sample SDI at 80% of each period."""
    clocks = {
        p.split(".")[0]: (p, wave["rise"]) for p, wave in signals["srclk"].items()
    }
    budgets = {}
    for net, route in routes.items():
        if net in {"srclk", "commit", "oe_n"}:
            continue
        (pin,) = route.paths
        if net == "sdo":
            t = period / 2
            launch = (route.driver, Edge(t, t, 0, 0, 0, t))
        else:
            launch = clocks[route.driver.split(".")[0]]
        if net == "sdi":
            # Receiver sample just before the *next* shift, relative to it.
            t = -0.2 * period
            capture = (pin, Edge(t, t, 0, 0, 0, t))
        else:
            capture = clocks[pin.split(".")[0]]
        budgets[net] = _budget(launch, capture, signals[net][pin], period)
    return budgets


def commit_budgets(signals: Signals, period: int) -> dict[str, dict[str, float | str]]:
    """Bound separation at each latch and the earliest possible observe change."""
    clocks = {p.split(".")[0]: wave["rise"] for p, wave in signals["srclk"].items()}
    commits = {pin: pulse["rise"] for pin, pulse in signals["commit"].items()}
    controls = {pin: e for pin, e in commits.items() if pin.endswith(".12")}
    observes = {pin: e for pin, e in commits.items() if pin.endswith(".1")}
    if not controls or not observes or len(controls) + len(observes) != len(commits):
        raise ValueError("unexpected COMMIT pins")
    # Proposed transaction schedule leaves one full idle period on each side.
    first = min(controls, key=lambda p: controls[p].first_ns)
    return {
        pin: {
            "last_shift_to_commit_ns": period
            + e.first_ns
            - clocks[pin.split(".")[0]].settled_ns,
            "commit_to_next_shift_ns": period
            + clocks[pin.split(".")[0]].first_ns
            - e.settled_ns,
            **(
                {
                    "earliest_control": first,
                    "min_control_delay_minus_hold_ns": e.settled_ns
                    - controls[first].first_ns,
                }
                if pin in observes
                else {}
            ),
        }
        for pin, e in commits.items()
    }


def timing(
    routes: dict[str, Route], signals: Signals, period: int
) -> dict[str, object]:
    """Report each requirement and the limiting adjacent stages separately."""
    shifts = shift_budgets(routes, signals, period)
    links = {n: b for n, b in shifts.items() if n.startswith("PLANE/chain_")}
    setup = {n: b.max_delay_plus_setup_ns for n, b in links.items()}
    hold = {n: b.min_delay_minus_hold_ns for n, b in links.items()}
    return {
        "period_ns": period,
        "shift": shifts,
        "tightest_setup_link": min(setup, key=setup.__getitem__),
        "tightest_hold_link": max(hold, key=hold.__getitem__),
        "commit": commit_budgets(signals, period),
    }


def main() -> None:
    """Write the routed edge sweep with board identity."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    args = parser.parse_args()
    digest = hashlib.sha256(args.board.read_bytes()).hexdigest()
    mapping = json.loads(args.board.with_name("placement-map.json").read_text())
    routes = scan_routes(pcbnew.LoadBoard(str(args.board)), mapping)
    if hashlib.sha256(args.board.read_bytes()).hexdigest() != digest:
        parser.exit(1, "board changed during extraction\n")

    @cache
    def waveform(net: str, scenario: Scenario) -> dict[str, Pulse]:
        return simulate(routes[net], scenario)

    cases = []
    for case in corners():
        signals = {
            name: waveform(name, case.scenario(name, route))
            for name, route in routes.items()
            if name != "oe_n"
        }
        cases.append(
            {
                "case": case,
                "signals": signals,
                "threshold_returns": [
                    f"{net} {pin} {direction}"
                    for net, pins in signals.items()
                    for pin, pulse in pins.items()
                    for direction, e in pulse.items()
                    if e.reversals
                ],
                "timing": [timing(routes, signals, period) for period in (1000, 250)],
            }
        )
    report = {
        "board_sha256": digest,
        "device_margin": "unchecked",
        "model": {
            "line_ohm": _Z_OHM,
            "ps_per_mm": _PS_PER_MM,
            "via_mm": _VIA_MM,
            "via_pf": _VIA_PF,
            "max_section_mm": _MAX_SECTION_MM,
            "max_step_ns": _STEP_NS,
            "vdd": _VDD,
            "dwell_ns": _DWELL_NS,
        },
        "scenarios": cases,
    }
    json.dump(report, sys.stdout, default=asdict, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
