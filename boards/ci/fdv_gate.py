"""Screen routed FDV301N gates with Nexperia HC595 output and pin models."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pcbnew

from boards.ci import scan_paths as paths
from boards.ci import scan_si as si
from design.x035_ac_ibis import TableModel

_OPTIONS = ".options method=gear reltol=0.001 itl4=100 chgtol=1e-14"
_HC = "bbe9d5cba0fabdb5dfccc6dda719552a7568075e4a7fce6b3cce9d39aeef011e"
_IBIS = "bf142e35940276627a82d6cc272373e2021a8ed5f39e3139a5cada496463d23d"
_NETS = frozenset(
    [f"T{i}/RESET_ASSERT" for i in range(8)]
    + [f"T{i}/BTN_{k}" for i in (1, 3, 5, 7) for k in "AB"]
)
_SNAP_NM = 71000
_LIMIT = -0.3
type Pins = dict[int, tuple[float, float, float]]


def models(archive: Path, ibis: Path) -> tuple[dict[str, str], Pins]:
    """Bind the executable SPICE decks to the reviewed vendor archive."""
    for path, digest in ((archive, _HC), (ibis, _IBIS)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"unexpected model digest: {path}")
    with ZipFile(archive) as z:
        libs = {
            c: z.read(f"hc_t{c}.cir").decode("ascii") for c in ("fast", "nomi", "slow")
        }
    block = (
        ibis.read_text().split("[Component]      74HC595_xx")[1].split("[Component]")[0]
    )
    pins = {}
    for line in block.splitlines():
        row = line.split()
        if row and row[0].isdigit():
            r, inductance, c = map(float, row[-3:])
            pins[int(row[0])] = (r, inductance, c)
    return libs, pins


def anchor(pad: paths.Node, ends: set[paths.Node]) -> paths.Node:
    """Use the unique nearest endpoint within the 0.1 mm board routing grid."""
    hits = [p for p in ends if p[2] == pad[2] and math.dist(p[:2], pad[:2]) <= _SNAP_NM]
    hits.sort(key=lambda p: math.dist(p[:2], pad[:2]))
    if not hits or (
        len(hits) > 1
        and math.dist(hits[0][:2], pad[:2]) == math.dist(hits[1][:2], pad[:2])
    ):
        raise ValueError("missing or ambiguous gate pad endpoint")
    return hits[0]


@dataclass(frozen=True)
class Gate:
    """One routed 595 output, gate and pull-down."""

    net: str
    fet: str
    pull: str
    route: paths.Route


def extract(board: pcbnew.BOARD, *, integrated: bool = False) -> list[Gate]:
    """Trace all 16 populated gate nets including the resistor stubs."""
    pads = paths._board_pads(board, _NETS)  # noqa: SLF001
    tracks = list(board.GetTracks())
    gates = []
    sink, pull_value = ("2SK3018", "10k") if integrated else ("2N7002", "47k")
    for net in sorted(_NETS):
        source, fet, pull = (
            [k for k in pads[net] if k.startswith(prefix)] for prefix in "UQR"
        )
        (driver,) = source
        (gate,) = fet
        (bias,) = pull
        for pin, value in ((driver, "74HC595"), (gate, sink), (bias, pull_value)):
            fp = board.FindFootprintByReference(pin.split(".")[0])
            if fp.IsDNP() or fp.GetValue() != value:
                raise ValueError(f"unexpected baseline population at {pin}")
            if pin != driver and (
                not pin.endswith(".1") or fp.FindPadByNumber("2").GetNetname() != "GND"
            ):
                raise ValueError(f"unexpected terminal at {pin}")
        if int(driver.split(".")[1]) not in (15, *range(1, 8)) or len(pads[net]) != 3:  # noqa: PLR2004
            raise ValueError(f"unexpected gate net {net}")
        segments, vias = paths._copper([t for t in tracks if t.GetNetname() == net])  # noqa: SLF001
        ends = {v for e in segments for v in e}
        snapped = {k: anchor(v, ends) for k, v in pads[net].items()}
        gates.append(
            Gate(net, gate, bias, paths.measure(driver, snapped, segments, vias))
        )
    return gates


def package(pins: Pins, pin: int) -> list[str]:
    """Replace the fixed Q0 in HC595pck with the routed Q pin, once."""
    lines = []
    for k, a, b in ((pin, "q", "out"), (8, "0", "ref"), (16, "vdd", "power")):
        r, inductance, c = pins[k]
        lines.extend([f"Rpin{k} {a} pad{k} {r}", f"Lpin{k} pad{k} {b} {inductance}"])
        if a != "0":
            lines.append(f"Cpin{k} {a} 0 {c}")
    return lines


@dataclass(frozen=True)
class Case:
    """Process, operating point, load and stimulus."""

    process: str
    supply: float
    temp: int
    ramp: int
    pf: float
    ohm: int
    event: str = "fall"
    charge: bool = False


def cases() -> list[Case]:
    """Scenario grid. Stress fast silicon separately at nominal supply."""
    base = [
        ("nomi", 3.3, 25),
        ("slow", 3.0, 85),
        ("fast", 3.3, 25),
        ("fast", 3.3, -40),
        ("fast", 3.6, -40),
    ]
    return (
        [
            Case(*corner, r, c, 0)
            for corner, r, c in product(base, (1, 6), (9.5, 22, 100))
        ]
        + [
            Case("fast", 3.6, -40, 1, c, r)
            for c, r in product((9.5, 22, 100), (22, 27, 33, 47, 68))
        ]
        + [
            Case("fast", voltage, -40, 1, 22, r, charge=True)
            for voltage, r in product((3.3, 3.6), (0, 33))
        ]
        + [
            Case("fast", 3.6, -40, 1, c, r, "enable")
            for c, r in product((9.5, 22, 100), (0, 33))
        ]
    )


def simulate(
    gate: Gate, case: Case, libs: dict[str, str], pins: Pins, step: float = 0.025
) -> dict[str, object]:
    """Return terminal extrema relative to an ideal local ground."""
    tree = gate.route
    lines, nodes = si.ladder(tree, ohm_per_mm=0.0033)
    target = nodes[gate.fet]
    v = case.supply
    stimulus = f"pulse({v} 0 2n {case.ramp}n {case.ramp}n 200n 400n)"
    deck = [
        "FDV301N gate screen",
        libs[case.process],
        _OPTIONS,
        f".temp {case.temp}",
        f"Vdd vdd 0 {v}",
        f"Vin data 0 {stimulus if case.event == 'fall' else v}",
        f"Voe enable 0 {0 if case.event == 'fall' else stimulus}",
        "Xdriver data enable out power ref NINV3",
        *package(pins, int(tree.driver.split(".")[1])),
        f"Rs q {nodes[tree.driver]} {case.ohm or 0.001}",
        *lines,
        f"Rpull {nodes[gate.pull]} 0 47k",
        f"Cgate {target} 0 {case.pf}p",
    ]
    if case.charge:
        # A sensitivity case only. C varies from 22 pF to 100 pF around threshold.
        deck.extend(
            [
                (
                    f"Bcharge qc 0 V=0.5*(v({target})-0.85"
                    f"+sqrt((v({target})-0.85)^2+0.01))"
                ),
                "Vcharge qc qs 0",
                "Cextra qs 0 78p",
                f"Fcharge {target} 0 Vcharge 1",
            ]
        )
    for dt in (step, step * 0.8, step / 2, step * 0.4, step / 4):
        try:
            with TemporaryDirectory() as folder:
                t, w = si.transient(deck, [f"v({target})"], Path(folder), 100, dt)
        except ValueError as exc:
            if "Timestep too small" not in str(exc) or dt == step / 4:
                raise
        else:
            break
    return dict(
        net=gate.net,
        **asdict(case),
        minimum=min(w),
        maximum=max(w),
        step_ns=dt,
        final_v=w[-1],
        initial_v=w[0],
        below_ns=sum(
            (t[i] - t[i - 1]) * 1e9 for i in range(1, len(t)) if w[i] < _LIMIT
        ),
    )


def swing(t: list[float], w: list[float]) -> tuple[float, float]:
    """Compare the swing and 80-20% time independently of absolute launch time."""

    def crossing(fraction: float) -> float:
        value = w[-1] + fraction * (w[0] - w[-1])
        i = next(i for i, x in enumerate(w) if x < value)
        return t[i - 1] + (t[i] - t[i - 1]) * (value - w[i - 1]) / (w[i] - w[i - 1])

    return w[0] - w[-1], (crossing(0.2) - crossing(0.8)) * 1e9


def fixtures(libs: dict[str, str], text: str) -> list[dict[str, object]]:
    """Compare the HC core with 100 ohm IBIS fixtures at native rails."""
    rows: list[dict[str, object]] = []
    for col, proc, v, temp in [
        (1, "nomi", 5, 35),
        (2, "slow", 4.5, 95),
        (3, "fast", 5.5, -30),
    ]:
        model = TableModel(text, col, "HC595_TRISTN_50")
        for i, ref in enumerate(("0", "vdd"), 1):
            ibis = swing(*model.curve("Falling Waveform", i))
            lines = [
                "595 fixture",
                libs[proc],
                _OPTIONS,
                f".temp {temp}",
                f"Vdd vdd 0 {v}",
                f"Vin data 0 pulse({v} 0 2n 6n 6n 80n 160n)",
                "Xdriver data 0 q vdd 0 NINV3",
                f"Rtest q {ref} 100",
            ]
            with TemporaryDirectory() as folder:
                t, w = si.transient(lines, ["v(q)"], Path(folder), 60, 0.025)
            rows.append(
                {
                    "process": proc,
                    "supply": v,
                    "reference": ref,
                    "ibis_v_ns": ibis,
                    "spice_v_ns": swing(t, w),
                }
            )
    return rows


def main() -> None:
    """Run the screen and emit one complete JSON report."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("board", "archive", "ibis"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    libs, pins = models(args.archive, args.ibis)
    gates = extract(pcbnew.LoadBoard(str(args.board)))

    def run(pair: tuple[Gate, Case]) -> dict[str, object]:
        try:
            return simulate(*pair, libs, pins)
        except ValueError as exc:
            raise ValueError((pair[0].net, pair[1])) from exc

    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, product(gates, cases())))
    sys.stdout.write(
        json.dumps(
            {
                "sha256": hashlib.sha256(args.board.read_bytes()).hexdigest(),
                "fixtures": fixtures(libs, args.ibis.read_text()),
                "routes": {
                    g.net: [g.route.driver, g.fet, asdict(g.route.paths[g.fet])]
                    for g in gates
                },
                "cases": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
