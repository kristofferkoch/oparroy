"""Model OE release and assertion at the X035 interlock and every 595."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci.scan_paths import Route, scan_routes
from boards.ci.scan_si import edge, ladder, transient

_VDD = 3.3
_START = 5
_ASSERT = 505


@dataclass(frozen=True)
class Case:
    """Conditional GPIO, receiver, probe and optional source damping."""

    sink_ohm: int
    ramp_ns: int
    input_pf: int
    jig_pf: int
    series_ohm: int = 0
    milliohm_per_mm: float = 0


def simulate(route: Route, pull: str, probe: str, case: Case) -> dict[str, float | int]:
    """Release a low line to its remote pull-up, then sink it again."""
    lines, pins = ladder(route, ohm_per_mm=case.milliohm_per_mm / 1000)
    receivers = sorted(set(route.paths) - {pull, probe})
    if not receivers or any(not pin.endswith(".13") for pin in receivers):
        raise ValueError("expected 595 OE pins")
    src = pins[route.driver]
    ramp = case.ramp_ns
    pin = "gpio" if case.series_ohm else src
    deck = [
        "X035 active-low output enable",
        f"Vcc vcc 0 {_VDD}",
        f"Rpull vcc {pins[pull]} 1k",
        (
            f"Vgate gate 0 pwl(0 1 {_START}n 1 {_START + ramp}n 0 "
            f"{_ASSERT}n 0 {_ASSERT + ramp}n 1)"
        ),
        f"Bsink {pin} 0 I=V({pin})*V(gate)/{case.sink_ohm}",
        f"Cgpio {pin} 0 4p",
        f"Cprobe {pins[probe]} 0 {case.jig_pf}p",
        *lines,
        *(
            f"Cin{i} {pins[name]} 0 {case.input_pf}p"
            for i, name in enumerate(receivers)
        ),
    ]
    if case.series_ohm:
        deck.append(f"Rdamp {pin} {src} {case.series_ohm}")
    outputs = [f"v({pins[p]})" for p in [probe, *receivers]]
    with TemporaryDirectory() as tmp:
        times, *waves = transient(deck, outputs, Path(tmp), _ASSERT + 125, 0.05)
    ns = [t * 1e9 for t in times]
    split = next(i for i, t in enumerate(ns) if t >= _ASSERT)
    rise = [edge(ns[:split], w[:split]) for w in waves]
    fall = [edge(ns[split:], [_VDD - v for v in w[split:]]) for w in waves]
    return {
        "jig_high_ns": rise[0].settled_ns - _START,
        "last_high_ns": max(e.settled_ns for e in rise[1:]) - _START,
        "jig_low_ns": fall[0].settled_ns - _ASSERT,
        "last_low_ns": max(e.settled_ns for e in fall[1:]) - _ASSERT,
        "rise_reversals": sum(e.reversals for e in rise),
        "fall_reversals": sum(e.reversals for e in fall),
        "min_v": min(map(min, waves)),
        "max_v": max(map(max, waves)),
    }


def check_pull(board: pcbnew.BOARD, pull: str) -> None:
    """Check the supply side and value independently of OE tree extraction."""
    resistor = board.FindFootprintByReference(pull)
    if (
        not resistor
        or resistor.IsDNP()
        or resistor.GetValue() != "1k"
        or not (pad := resistor.FindPadByNumber("2"))
        or pad.GetNetname() != "3V3"
    ):
        raise ValueError("need a fitted 1k OE pull-up to 3V3")


def main() -> None:
    """Write a board-identified sweep without altering the input copper."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    path = parser.parse_args().board
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    mapping = json.loads(path.with_name("placement-map.json").read_text())
    refs = {v: k for k, v in mapping.items()}
    board = pcbnew.LoadBoard(str(path))
    route = scan_routes(board, mapping)["oe_n"]
    pull = refs["PLANE/R_OE"]
    check_pull(board, pull)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("board changed during extraction")
    cases = []
    for point in product((20, 50), (1, 5), (4, 8), (1, 20), (0, 33, 68), (0, 3.3)):
        case = Case(*point)
        result = simulate(route, f"{pull}.1", refs["TPwatchOE"] + ".1", case)
        cases.append(asdict(case) | result)
    json.dump({"board_sha256": digest, "cases": cases}, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
