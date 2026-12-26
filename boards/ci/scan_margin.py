"""Screen the protected board's measured clocks, storage clear and mux selects."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import scan_damp, scan_paths, scan_si
from boards.ci.scan_paths import Route
from design import x035_efuse
from oparroy.dsl import KiCadLibraries, PinType

_CLOCKS = ("srclk", "commit")
_CONTROL = ("rclr_n", "swio_a0", "swio_a1", "swio_a2")
_SELECTS = (12, 6, 3)
_FITTED_ARM = 68


def routes(board: pcbnew.BOARD, refs: dict[str, str]) -> dict[str, Route]:
    """Check actual pad sets against the protected DSL before extraction."""
    circuit = x035_efuse.capture(KiCadLibraries.from_env())
    result = {n: scan_damp.routed_tree(board, refs, circuit, n) for n in _CLOCKS}
    pads, tracks = scan_paths.geometry(board, frozenset(_CONTROL))
    for net, count in zip(_CONTROL, (12, *_SELECTS), strict=True):
        expected = {f"{refs[p.part.ref]}.{p.number}": p for p in circuit.nets[net].pins}
        if expected.keys() != pads[net].keys():
            raise ValueError(f"{net}: unexpected pad set")
        (driver,) = [k for k, p in expected.items() if p.type == PinType.OUTPUT]
        for pin, p in expected.items():
            fp = board.FindFootprintByReference(pin.split(".")[0])
            if fp.IsDNP() or fp.GetValue() != str(p.part.value):
                raise ValueError(f"{net}: check population at {pin}")
        if net.startswith("swio"):
            (pull,) = [p for pin, p in expected.items() if pin.startswith("R")]
            if (
                pull.part.value != "47k"
                or pull.part.pin(2).net is not circuit.nets["GND"]
            ):
                raise ValueError(f"{net}: check pull-down")
        seg, vias = scan_paths._copper(tracks[net])  # noqa: SLF001
        anchors = scan_damp.grid_anchors(board, pads[net], seg)
        route = scan_paths.measure(driver, anchors, seg, vias)
        if sum(pin.startswith("U") for pin in route.paths) != count:
            raise ValueError(f"{net}: unexpected receiver count")
        result[net] = route
    return result


@dataclass(frozen=True)
class Trial:
    """Resistance in ohms, ramp in ns and input load in pF."""

    net: str
    source: int
    arm: int
    driver: int
    ramp: int
    pf: int
    receiver_ohm: int = 0


def configure(route: Route, net: str, source: int, arm: int) -> Route:
    """Substitute only existing resistor sites in an extracted clock tree."""
    tree = route.tree
    if tree is None or tuple(v for _, v in tree.series) != (33, 68, 68, 68, 68):
        raise ValueError("expected a fitted 33 ohm source and four 68 ohm arms")
    target = {"srclk": 1, "commit": 4}[net]
    links = tuple(
        (ref, source if i == 0 else arm if i == target else fitted)
        for i, (ref, fitted) in enumerate(tree.series)
    )
    return replace(route, tree=replace(tree, series=links))


def reversal(values: list[float], low: float, high: float) -> float:
    """Largest backward excursion across any threshold in the input band."""
    peak = low
    worst = 0.0
    for v in values:
        peak = min(high, max(peak, v))
        worst = max(worst, peak - max(v, low))
    return worst


def simulate(route: Route, case: Trial, *, fine: bool = False) -> dict[str, object]:
    """Use a single rising step. A linear network falls as its DC complement."""
    clock = case.net in _CLOCKS
    address = case.net.startswith("swio")
    if clock:
        route = configure(route, case.net, case.source, case.arm)
    resistance = case.driver + (0 if clock else case.source)
    supply = 3.2 if address else 3.3
    low, high = 0.3 * supply, 2.4 if address else 0.7 * supply
    lines, nodes = scan_si.ladder(route, fine=fine)
    copper = sum(float(line.split()[-1][:-1]) for line in lines if line.startswith("C"))
    pins = [p for p in route.paths if p.startswith("U")]
    outputs = []
    for i, pin in enumerate(pins):
        terminal = nodes[pin]
        if case.receiver_ohm:
            terminal = f"load{i}"
            lines.append(f"Riso{i} {nodes[pin]} {terminal} {case.receiver_ohm}")
        lines.append(f"Cin{i} {terminal} 0 {case.pf}p")
        outputs.append(f"v({terminal})")
    if address:
        (pull,) = [p for p in route.paths if p.startswith("R")]
        lines.append(f"Rpull {nodes[pull]} 0 47k")
    dc = supply * 47000 / (47000 + resistance) if address else supply
    deck = [
        "Scan step",
        f"Vsrc src 0 PWL(0 0 2n 0 {2 + case.ramp}n {supply})",
        f"Rsrc src {nodes[route.driver]} {resistance}",
        *lines,
    ]
    with TemporaryDirectory() as tmp:
        times, *waves = scan_si.transient(
            deck,
            outputs,
            Path(tmp),
            100,
            0.0125 if fine else 0.025,
        )
    ns = [t * 1e9 - 2 for t in times]
    return {
        **asdict(case),
        "copper_pf": copper,
        "inputs": len(pins),
        **metrics(ns, pins, waves, (low, high), dc if address else None),
    }


def slice_slew(ns: list[float], wave: list[float], low: float, high: float) -> float:
    """Bracket each twelfth of the input band, including any dwell or return."""
    count = 12
    step = (high - low) / count
    worst = 0.0
    first = 1
    for i in range(count):
        left = low + i * step
        right = low + (i + 1) * step
        while wave[first] < left:
            first += 1
        last = len(wave) - 2
        while wave[last] > right:
            last -= 1
        worst = max(worst, (ns[last + 1] - ns[first - 1]) / step)
    return worst


def metrics(
    ns: list[float],
    pins: list[str],
    waves: list[list[float]],
    band: tuple[float, float],
    dc: float | None,
) -> dict[str, object]:
    """Use falling-edge complements for the asymmetric switch input band."""
    low, high = band
    worst = 0.0
    witness = ""
    late = 0.0
    limit = 0.0
    slowest = ""
    local = 0.0
    flags = set()
    for pin, wave in zip(pins, waves, strict=True):
        if (
            len(ns) != len(wave)
            or not wave
            or not all(map(math.isfinite, wave))
            or wave[0] >= low
            or wave[-1] <= high
        ):
            raise ValueError(f"{pin}: incomplete step")
        for a, b in (
            {(low, high), (dc - high, dc - low)} if dc is not None else [(low, high)]
        ):
            if dc is not None:
                local = max(local, slice_slew(ns, wave, a, b))
            back = reversal(wave, a, b)
            if back > worst:
                worst, witness = back, pin
            first = next(i for i, v in enumerate(wave) if v >= a)
            last = max(i for i, v in enumerate(wave) if v <= b)
            late = max(late, ns[last + 1])
            slew = (ns[last + 1] - ns[first - 1]) / (b - a)
            if slew > limit:
                limit, slowest = slew, pin
            for threshold in (a, (a + b) / 2, b):
                if any(
                    v < threshold
                    for v in wave[
                        next(i for i, v in enumerate(wave) if v >= threshold) :
                    ]
                ):
                    flags.add(pin)
    return {
        "flagged": sorted(flags),
        "back_v": worst,
        "pin": witness,
        "settled_ns": late,
        "band_ns_per_v": limit,
        "slowest": slowest,
        "select_slice_ns_per_v": local if dc is not None else None,
    }


def trials() -> list[Trial]:
    """Compare fitted and candidate clock branches, clear and selects."""
    clocks = [
        Trial(n, 33, arm, d, t, p)
        for n in _CLOCKS
        for arm, d, t, p in product(
            (_FITTED_ARM, 150 if n == "srclk" else 120),
            (20, 35, 50),
            (1, 5),
            range(4, 11),
        )
    ]
    clear = [
        Trial("rclr_n", s, 0, d, t, p)
        for s, d, t, p in product((0, 33, 68), (20, 50), (1, 5), (4, 8, 10))
    ]
    selects = [
        Trial(n, 0, 0, d, t, p)
        for n, d, t, p in product(_CONTROL[1:], (50, 100, 150), (1, 5), (2, 4, 6))
    ]
    fitted = (
        [c for c in clocks if c.arm == _FITTED_ARM]
        + [c for c in clear if c.source == 0]
        + selects
    )
    isolated = [replace(c, receiver_ohm=150) for c in fitted]
    return clocks + clear + selects + isolated


def main() -> None:
    """Emit per-corner results for a verified protected board."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--fine", action="store_true")
    parser.add_argument(
        "--address-study",
        action="store_true",
        help="sweep address drivers and receiver resistors",
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    path = args.board
    raw = path.read_bytes()
    refs = {v: k for k, v in json.loads(path.with_suffix(".json").read_text()).items()}
    measured = routes(pcbnew.LoadBoard(str(path)), refs)
    if raw != path.read_bytes():
        raise ValueError("board changed during extraction")

    def run(c: Trial) -> dict[str, object]:
        return simulate(measured[c.net], c, fine=args.fine)

    cases = trials()
    if args.address_study:
        cases = [
            Trial("swio_a0", 0, 0, d, t, p, r)
            for r, d, t, p in product(
                (150, 220, 330, 470), (25, 50, 75, 100, 150), (1, 5), (2, 4, 6)
            )
        ]
        cases.extend(
            Trial(n, 0, 0, d, t, p, r)
            for n, r, d, t, p in product(
                _CONTROL[2:], (150, 220), (25, 50), (1, 5), (2, 4, 6)
            )
        )
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, cases))
    sys.stdout.write(
        json.dumps(
            {
                "board_sha256": hashlib.sha256(raw).hexdigest(),
                "fine": args.fine,
                "cases": rows,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
