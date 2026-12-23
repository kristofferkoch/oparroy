"""Trace scan observe inputs. See docs/scan-plane.md#observe-input-screen."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

import pcbnew

from boards.ci.emc import _incomplete
from design.ci_board import TILE_COUNT, capture
from design.ci_tiles import MEASUREMENT_TILE
from oparroy.dsl import KiCadLibraries, parse_value, raise_on_errors, solve

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

# Illustrative band only. No fitted-part thresholds or timing inferred.
_LOW = 0.3 * 3.3
_HIGH = 0.7 * 3.3


def discharge_s(cap_f: float, sink_a: float, backfeed_a: float) -> float | None:
    """Time from 70% to 30% with constant loads. None means no low crossing."""
    if sink_a <= backfeed_a:
        return None
    return cap_f * (_HIGH - _LOW) / (sink_a - backfeed_a)


def _check_pads(
    board: pcbnew.BOARD, flat: Circuit, refs: dict[str, str], nets: set[str]
) -> None:
    actual = defaultdict(set)
    for pad in board.GetPads():
        if (name := pad.GetNetname()) in nets:
            actual[name].add((pad.GetParentFootprint().GetReference(), pad.GetNumber()))
    for name in sorted(nets):
        # The measurement shunt has two physical lands per logical pin.
        expected = {(refs[p.part.ref], p.number) for p in flat.nets[name].pins}
        if mismatch := expected ^ actual[name]:
            raise ValueError(f"{name}: pad mismatch {sorted(mismatch)}")
        for pin in flat.nets[name].pins:
            part = pin.part
            ref = refs[part.ref]
            fp = board.FindFootprintByReference(ref)
            if fp.IsDNP() != part.dnp or fp.GetValue() != part.value:
                raise ValueError(f"{name}: recheck {ref} value or population")


def _tile(flat: Circuit, refs: dict[str, str], i: int) -> dict[str, object]:
    tile = f"T{i}"
    stage = flat.parts[f"PLANE/OBS{i // 4}/U1"]
    sel = f"{tile}/sel"
    rail = f"{tile}/3V3N"
    switch = f"{tile}/PHY1/sel_sw"
    if stage.value != "74HC165" or stage.dnp:
        raise ValueError(f"recheck observe register {stage.ref}")

    def endpoint(bit: int, net: str) -> str:
        (pin,) = (p for p in stage.pins if p.name == f"D{bit}")
        if pin.net is not flat.nets[net]:
            raise ValueError(f"{net}: wrong observe input")
        return f"{refs[stage.ref]}.{pin.number}"

    def part(name: str, connections: dict[int, str]) -> str:
        path = f"{tile}/{name}"
        device = flat.parts[path]
        if device.dnp != (name == "PHY1/BUF1") or any(
            device.pin(n).net is not flat.nets[net] for n, net in connections.items()
        ):
            raise ValueError(f"{path}: unexpected observe wiring")
        return refs[path]

    def passive(name: str, net: str) -> float:
        path = f"{tile}/{name}"
        device = flat.parts[path]
        if (
            device.dnp
            or not isinstance(device.value, str)
            or {p.net for p in device.pins} != {flat.nets[net], flat.nets["GND"]}
        ):
            raise ValueError(f"recheck {path}")
        family = "resistor" if name == "WD1/Rb" else "capacitor"
        return parse_value(device.value, family=family)

    bridge = part("PHY1/Rsel", {1: sel, 2: switch})
    buffer = part("PHY1/BUF1", {2: sel, 4: switch})
    selector = part("PHY1/SW1", {6: switch})
    drain = rail
    feed = []
    if i == MEASUREMENT_TILE:
        drain = f"{tile}/F8_sns"
        feed.append(part("FI1/RSH", {1: drain, 2: rail}))
    feed.insert(0, part("FI1/QPW", {2: "3V3", 3: drain}))
    tau = passive("WD1/Rb", sel) * passive("WD1/Cs", sel)
    capacitance = passive("C1", rail) + passive("C2", rail)
    bit = 2 * (i % 4)
    return {
        "sel": sel,
        "sel_pin": endpoint(bit, sel),
        "decay_band_s": tau * math.log(_HIGH / _LOW),
        "selector": f"{selector}.6",
        "bridge_path": [f"{bridge}.1", f"{bridge}.2"],
        "schmitt_path": [f"{buffer}.2", f"{buffer}.4"],
        "rail": rail,
        "rail_pin": endpoint(bit + 1, rail),
        "rail_feed": feed,
        "rail_f": capacitance,
        "band_s_at_1ma": discharge_s(capacitance, 0.001, 0),
        "band_s_balanced": discharge_s(capacitance, 0.001, 0.001),
    }


def inspect(
    board: pcbnew.BOARD, mapping: dict[str, str], flat: Circuit
) -> dict[str, object]:
    """Compare measured pads and copper islands with the solved scan capture."""
    refs = {path: ref for ref, path in mapping.items()}
    nets = {
        f"T{i}/{signal}"
        for i in range(TILE_COUNT)
        for signal in ("sel", "3V3N", "PHY1/sel_sw")
    }
    nets.add(f"T{MEASUREMENT_TILE}/F8_sns")
    _check_pads(board, flat, refs, nets)
    return {
        "incomplete_nets": _incomplete(board, nets),
        "trial_band_v": [_LOW, _HIGH],
        "tiles": [_tile(flat, refs, i) for i in range(TILE_COUNT)],
        "fitted_transition_limits": "not checked",
    }


def main() -> int:
    """Report partial copper separately from the topology and transition model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    path = parser.parse_args().board
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    mapping = json.loads(path.with_name("placement-map.json").read_text())
    board = pcbnew.LoadBoard(str(path))
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        parser.exit(1, "board changed during extraction\n")
    circuit = capture(KiCadLibraries.from_env())
    raise_on_errors(solve(circuit).issues)
    report = inspect(board, mapping, circuit.flatten())
    json.dump({"board_sha256": digest, **report}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return int(bool(report["incomplete_nets"]))


if __name__ == "__main__":
    sys.exit(main())
