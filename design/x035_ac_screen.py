"""Two synchronous loopbacks for the AC prototype. See docs/x035-ac-screen.md."""

import math
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from design.x035_ac import capture
from design.x035_ac_parts import fitted
from oparroy.dsl import Circuit, KiCadLibraries
from oparroy.dsl.values import parse_value

_LENGTHS = (0.02, 0.05, 0.1, 0.3, 1.0, 3.0)
# Start both links after DC idle. Exercise the extra mark, sync and long runs.
_BITS = "01" * 40 + "1" * 8 + "0000101111" + "0000111101"
_START_NS = 1000
_END_NS = _START_NS + 1000 * len(_BITS)


@dataclass(frozen=True)
class Protection:
    """Simulation-only D5/D6 overrides. Capacitance is per junction."""

    cable_side: bool = False
    pf: float = 10
    diode: str = "is=22n n=1.09 rs=3.4"
    pad_pf: float = 0


@dataclass(frozen=True)
class Trial:
    """Use independent cable lengths and explicit model assumptions."""

    a: float
    b: float
    source: float = 22
    rise_ns: float = 5
    coupling: float = 1
    reservoir: float = 1
    gate_pf: float = 3.5
    leakage_ua: float = 0
    step_ns: float = 2
    distributed: bool = False
    stop_ns: int = _END_NS
    open_restore: bool = False
    supply: float = 3.0
    # Extra shunt load at each end of both spans (fixture contacts and probes).
    probe_pf: float = 0
    protection: Protection = Protection()


def _stimulus(edge: float, supply: float) -> str:
    levels = [f"0 {supply}"]
    prior = "1"
    for bit, level in enumerate(_BITS):
        if level != prior:
            t = _START_NS + bit * 1000
            levels.append(
                f"{t}n {supply * int(prior)} {t + edge}n {supply * int(level)}"
            )
            prior = level
    return "Vlogic logic 0 pwl(" + "\n+ ".join(levels) + ")"


_SHORT = 0.3


def _span(lines: list[str], side: str, length: float, *, distributed: bool) -> None:
    if length <= _SHORT and not distributed:
        lines.extend(
            (
                f"Cnear_{side} near_{side} 0 {length * 23.75}p",
                f"L{side} near_{side} far_{side} {length * 490}n",
                f"Cfar_{side} far_{side} 0 {length * 23.75}p",
            )
        )
    else:
        lines.append(f"T{side} near_{side} 0 far_{side} 0 z0=102 td={length * 4.86}n")


def _supply(case: Trial, anode: str, ramp_ns: float | None) -> tuple[list[str], str]:
    if ramp_ns is None:
        return [f"Vdd vdd 0 {case.supply}"], anode
    # Sense both the junction and its parallel capacitance.
    return [
        f"Vdd vdd 0 pwl(0 0 {ramp_ns}n {case.supply})",
        f"Vpre {anode} pre_in 0",
    ], "pre_in"


def _add_clamps(
    lines: list[str], pin: Callable[[str, int], str], tx: Protection
) -> None:
    for i in range(1, 5):
        lines.append(f"Ctv{i} {pin(f'D{i}', 1)} {pin(f'D{i}', 2)} 3.5p")
        pair = f"D{i + 4}"
        mid = pin(pair, 3)
        pf, model = 10, "steer"
        if pair in {"D5", "D6"}:
            pf, model = tx.pf, "launch"
            if tx.pad_pf:
                lines.append(f"Cpad{i} {mid} 0 {tx.pad_pf}p")
            if tx.cable_side:
                mid = pin(f"D{i}", 1)
        for j, nodes in enumerate((f"{pin(pair, 1)} {mid}", f"{mid} {pin(pair, 2)}")):
            lines.extend((f"{pair}_{j} {nodes} {model}", f"C{pair}_{j} {nodes} {pf}p"))


def cable_load(
    board: Circuit,
    case: Trial,
    *,
    tx_pf: float | None = None,
    ramp_ns: float | None = None,
) -> list[str]:
    """Return the two-port load without drivers or simulation commands."""
    orders = fitted(board)
    tx = case.protection
    if tx_pf is not None:
        tx = replace(tx, pf=tx_pf)

    def pin(ref: str, n: int) -> str:
        net = board.parts[ref].pin(n).net
        if net is None:
            raise ValueError(f"{ref}.{n} floats")
        return "0" if net.name == "GND" else net.name

    supply, anode = _supply(case, pin("D10", 2), ramp_ns)
    precharge = f"{anode} {pin('D10', 1)}"
    zener = f"{pin('D11', 1)} {pin('D11', 2)}"
    lines = [
        "X035 AC trial",
        *supply,
        ".temp 25",
        ".options tnom=25 method=gear",
        f".model launch d({tx.diode})",
        ".model steer d(is=22n n=1.09 rs=3.4)",
        ".model restore d(is=23n n=1.025 rs=1)",
        ".model pre d(is=8n n=1.2 rs=6)",
        f"Rsense {pin('D9', 3)} sense 1m",
        f"D10 {precharge} pre",
        f"Cd10 {precharge} 2p",
        f"B11 {zener} i=max(0,(v({zener.replace(' ', ',')})-3.45)/90)",
    ]
    scale = {
        "C3": case.reservoir,
        "C4": case.reservoir,
        "C5": case.coupling,
        "C6": case.coupling,
    }
    for ref, part in orders.items():
        if part.symbol in {"Device:R", "Device:C"} and part.value:
            value = parse_value(part.value, family=part.kind)
            value *= scale.get(ref, 1.0)
            lines.append(f"{ref} {pin(ref, 1)} {pin(ref, 2)} {value}")

    _add_clamps(lines, pin, tx)
    for i, (side, length) in enumerate(zip("ab", (case.a, case.b), strict=True), 1):
        gate = pin("D9", i)
        if not case.open_restore:
            lines.extend(
                (f"D9_{side} sense {gate} restore", f"C9_{side} sense {gate} 10p")
            )
        _span(lines, side, length, distributed=case.distributed)
        if case.probe_pf:
            lines.extend(
                f"Cprobe_{port}_{side} {port}_{side} 0 {case.probe_pf}p"
                for port in ("send", "receive")
            )
        lines.extend(
            (
                f"Cin_{side} {gate} 0 {case.gate_pf}p",
                f"Iin_{side} {gate} 0 {case.leakage_ua}u",
                f"Rnear_{side} send_{side} near_{side} {length * 0.107}",
                f"Rfar_{side} far_{side} receive_{side} {length * 0.107}",
            )
        )
    return lines


def _deck(board: Circuit, case: Trial, *, supply: bool = False) -> str:
    lines = cable_load(board, case)
    lines.append(_stimulus(case.rise_ns, case.supply))
    lines.extend(f"Rdriver_{side} logic drive_{side} {case.source}" for side in "ab")
    lines.extend(
        (
            ".control",
            "set wr_singlescale",
            "set numdgt=10",
            f"tran {case.step_ns}n {case.stop_ns}n 0 {case.step_ns}n",
            (
                "wrdata trace v(gate_a) v(gate_b) v(bias) v(guard) "
                "v(bias,sense) v(drive_a) v(drive_b) v(logic)"
                + (" i(vdd)" if supply else "")
            ),
            "quit",
            ".endc",
            ".end",
        )
    )
    return "\n".join(lines) + "\n"


def _simulate(deck: str, columns: int, stop_ns: float) -> list[list[float]]:
    exe = shutil.which("ngspice")
    if exe is None:
        raise FileNotFoundError("ngspice")
    with TemporaryDirectory() as tmp:
        result = subprocess.run(  # noqa: S603 - fixed deck
            [exe, "-n", "-b"],
            cwd=tmp,
            input=deck,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        trace = Path(tmp) / "trace"
        if not trace.exists() or "aborted" in result.stderr:
            raise ValueError(result.stderr)
        rows = [list(map(float, row.split())) for row in trace.read_text().splitlines()]
    if not rows:
        raise ValueError("empty trace")
    for row in rows:
        if len(row) != columns or not all(map(math.isfinite, row)):
            raise ValueError("invalid trace row")
        row[0] *= 1e9
    if rows[-1][0] < stop_ns - 0.01:
        raise ValueError("truncated trace")
    return rows


def inrush_ma(
    board: Circuit,
    slew_mv_us: float,
    *,
    tracking: bool,
    reservoir: float = 1.1,
    steps: int = 1000,
) -> float:
    """Peak forward D10 terminal current during a cold 3.6 V ramp."""
    case = Trial(0.1, 0.1, supply=3.6, reservoir=reservoir)
    ramp_ns = case.supply * 1e6 / slew_mv_us
    stop_ns = ramp_ns + 5_000
    step_ns = min(ramp_ns, 100_000) / steps
    lines = cable_load(board, case, ramp_ns=ramp_ns)
    level = "vdd" if tracking else "0"
    lines.extend(
        (
            f"Rdriver_a {level} drive_a {case.source}",
            f"Rdriver_b {level} drive_b {case.source}",
            ".control",
            "set wr_singlescale",
            "set numdgt=10",
            f"tran {step_ns}n {stop_ns}n 0 {step_ns}n",
            "wrdata trace i(vpre)",
            "quit",
            ".endc",
            ".end",
        )
    )
    rows = _simulate("\n".join(lines) + "\n", 2, stop_ns)
    return 1000 * max(row[1] for row in rows)


def training_supply(board: Circuit, case: Trial) -> list[list[float]]:
    """Keep logic and drive voltages and append signed VDD source current."""
    return _simulate(_deck(board, case, supply=True), 10, case.stop_ns)


def run(board: Circuit, case: Trial) -> list[list[float]]:
    """Return time in ns, both gates, bias, guard, D9 A, drives, peak U2 mA."""
    rows = _simulate(_deck(board, case), 9, case.stop_ns)
    for row in rows:
        row[5] *= 1000
        row[8] = 1e3 * max(abs(row[8] - v) for v in row[6:8]) / case.source
    return rows


@dataclass(frozen=True)
class Screen:
    """Extrema across both links, in V, mA and ns."""

    gate_min: float
    gate_max: float
    bias_min: float
    peak_ma: float
    driver_ma: float
    first_peak: float
    mark_min: float
    spread_ns: float
    calibration_ns: float
    fixed_threshold_ns: float
    shift_100mv_ns: float

    @property
    def capture_reserve_ns(self) -> float:
        """Two ticks less one for quantization, independent thresholds, fast clock."""
        return 1e3 / (48 * 1.022) - self.calibration_ns

    @property
    def exceeds_output_rating(self) -> bool:
        """Compare the imposed drive with the Table 5 output current limit."""
        limit_ma = 50
        return self.driver_ma > limit_ma


def transition(
    samples: list[tuple[float, float]], *, high: bool
) -> tuple[float, float]:
    """Bracket one edge, given time offsets and voltages signed toward the new level."""
    # Reflect falling edges so both scans move upward.
    early, late, opposite = (1.3, 2.2, 1.5) if high else (-1.5, -0.6, -1.3)
    peak = prev = samples[0][1]
    then = samples[0][0]
    crossings = []
    if prev >= early:
        raise ValueError("ambiguous starting level")
    for t, v in samples[1:]:
        peak = max(peak, v)
        if peak >= early and v <= min(opposite, peak - 0.4):
            raise ValueError("possible Schmitt retrigger")
        for level in (early, late):
            if prev < level <= v and (
                not crossings or (level == late and len(crossings) == 1)
            ):
                crossings.append(then + (t - then) * (level - prev) / (v - prev))
        prev, then = v, t
    if len(crossings) != 2 or not 0 <= crossings[0] <= crossings[1] < 500:  # noqa: PLR2004
        raise ValueError("missing or late transition")
    return crossings[0], crossings[1]


type _Samples = list[tuple[float, float]]
_STEP_MV = 10
_WIDTH_MV = 900


def _falling_times(samples: _Samples) -> list[float]:
    # Signed voltages rise as the physical input falls. Keep first crossings
    # even when a reversal stays inside the hysteresis window.
    times = []
    then, prev = samples[0]
    for t, v in samples[1:]:
        while len(times) * _STEP_MV <= _WIDTH_MV:
            level = (-1500 + len(times) * _STEP_MV) / 1000
            if not prev < level <= v:
                break
            times.append(then + (t - then) * (level - prev) / (v - prev))
        then, prev = t, v
    if len(times) * _STEP_MV <= _WIDTH_MV:
        raise ValueError("missing falling threshold")
    return times


def calibration_bound(first: _Samples, last: _Samples, *, shift_mv: int) -> float:
    """Bound interval error in ns for signed falling edges and a threshold shift."""
    if not 0 <= shift_mv <= _WIDTH_MV:
        raise ValueError("invalid threshold shift")
    a, b = _falling_times(first), _falling_times(last)
    # For each bin compare its earliest crossing with the latest possible
    # crossing on the other edge. Round shifts outward in both directions.
    span = 1 + math.ceil(shift_mv / _STEP_MV)
    return max(
        y[min(i + span, len(y) - 1)] - t
        for x, y in ((a, b), (b, a))
        for i, t in enumerate(x[:-1])
    )


@dataclass(frozen=True)
class _Link:
    edges: dict[int, tuple[float, float]]
    first: _Samples
    last: _Samples


def _edges(rows: list[list[float]], channel: int) -> _Link:
    # Discard one training byte for baseline recovery. Check the next seven,
    # the entire extended mark, sync and the payload character.
    bits = [i for i in range(10, len(_BITS)) if _BITS[i] != _BITS[i - 1]]
    edges = {}
    training = {}
    pos = 0
    for i, bit in enumerate(bits):
        start = _START_NS + 1000 * bit
        stop = _START_NS + 1000 * (bits[i + 1] if i + 1 < len(bits) else len(_BITS))
        high = _BITS[bit] == "1"
        while rows[pos + 1][0] < start:
            pos += 1
        samples = []
        while pos < len(rows) and rows[pos][0] < stop:
            t, v = rows[pos][0], rows[pos][channel]
            samples.append((t - start, v if high else -v))
            pos += 1
        pos -= 1
        edges[bit] = transition(samples, high=high)
        if bit in (14, 78):
            training[bit] = samples
    return _Link(edges, training[14], training[78])


def score(rows: list[list[float]]) -> Screen:
    """Check the 3.0 V operating ranges and envelope threshold crossing times."""
    if rows[-1][0] < _END_NS - 0.01:
        raise ValueError("incomplete training and data")
    gates = [x for row in rows for x in row[1:3]]
    drives = [x for row in rows for x in row[6:8]]
    if min(gates) < 0 or max(gates) > 5.5 or min(drives) < 0 or max(drives) > 3:  # noqa: PLR2004
        raise ValueError("outside buffer operating range")
    if max(rows[0][1:3]) > 0.6:  # noqa: PLR2004
        raise ValueError("idle may retain high")
    links = [_edges(rows, channel) for channel in (1, 2)]
    edges = [link.edges for link in links]

    def correlated(shift_mv: int) -> float:
        return max(
            calibration_bound(link.first, link.last, shift_mv=shift_mv)
            for link in links
        )

    delays = [delay for link in edges for pair in link.values() for delay in pair]
    drift = max(abs(a - b) for link in edges for a in link[14] for b in link[78])
    mark = min(min(row[1:3]) for row in rows if 80500 <= row[0] < 89000)  # noqa: PLR2004
    first = max(max(row[1:3]) for row in rows if 2000 <= row[0] < 3000)  # noqa: PLR2004
    return Screen(
        min(gates),
        max(gates),
        min(row[3] for row in rows),
        1000 * max(abs(row[5]) for row in rows),
        max(row[8] for row in rows),
        first,
        mark,
        max(delays) - min(delays),
        drift,
        correlated(0),
        correlated(100),
    )


def sensitivity(m: float) -> tuple[Trial, Trial]:
    """Explore stronger/faster and slower/heavier loads at initial tolerances."""
    return (
        Trial(m, m, rise_ns=1, source=5, coupling=1.1, reservoir=0.9, leakage_ua=-1),
        Trial(m, m, rise_ns=10, coupling=0.9, reservoir=0.9, gate_pf=7, leakage_ua=1),
    )


if __name__ == "__main__":
    board = capture(KiCadLibraries.from_env())
    trials = [Trial(m, m) for m in _LENGTHS]
    trials.append(Trial(0.1, 3))
    for length in (0.02, 0.1, 3):
        trials.extend(sensitivity(length))
    trials.append(Trial(0.1, 0.1, distributed=True, step_ns=0.25))
    for case in trials:
        result = score(run(board, case))
        warning = " OVER IO" if result.exceeds_output_rating else ""
        sys.stdout.write(
            f"{case} {result}{warning} reserve {result.capture_reserve_ns:.2f} ns\n"
        )
    for length in (0.1, 3):
        trace = run(board, Trial(length, length, supply=3.3))
        gates = [v for row in trace for v in row[1:3]]
        sys.stdout.write(
            f"{length} m at 3.3 V, gates {min(gates):.3f} to {max(gates):.3f} V, "
            f"peak U2 {max(row[8] for row in trace):.2f} mA\n"
        )

    for slew in (2.7, 5.4, 300, 3600):
        for tracking in (False, True):
            peak = inrush_ma(board, slew, tracking=tracking)
            sys.stdout.write(f"D10 {slew} mV/us {tracking=} peak {peak:.3f} mA\n")
