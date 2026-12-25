"""Read back static programmer and segment paths on the default-off board."""

import argparse
import hashlib
import json
import sys
from itertools import product
from pathlib import Path

import pcbnew

type Parts = dict[str, pcbnew.FOOTPRINT]
type Edge = tuple[str, str]

_SWITCH = "74LVC1G3157"
_RING = ("SUP", *(f"T{i}" for i in range(8)))


def _pins(parts: Parts, path: str, value: str) -> dict[int, str]:
    part = parts[path]
    if part.IsDNP() or part.GetValue() != value:
        raise ValueError(f"expected fitted {path} {value}")
    return {
        int(p.GetNumber()): p.GetNetname()
        for p in part.Pads()
        if p.GetNumber().isdigit()
    }


def _pair(parts: Parts, path: str, value: str) -> Edge:
    p = _pins(parts, path, value)
    return p[1], p[2]


def _reached(start: str, edges: list[Edge]) -> set[str]:
    reached = {start}
    for _ in edges:
        count = len(reached)
        for a, b in edges:
            if a in reached or b in reached:
                reached.update((a, b))
        if count == len(reached):
            break
    return reached


def _links(parts: Parts) -> None:
    # docs/ci-program.md#integrated-link-map
    for key, ref, value, a, b in (
        ("Xclock", "R315", "27", "prog_clock", "sdi_clock"),
        ("Xdata", "R316", "27", "prog_data", "swio"),
        ("Xenable", "R317", "1k", "prog_grant", "sdi_enable"),
        ("Xidle", "R318", "10k", "prog_request", "GND"),
        ("CLK_GATE/Rdisable", "R1", "10k", "sdi_enable", "GND"),
        ("XidleSink4", "R331", "10k", "T2/RESET_ASSERT", "GND"),
        ("XidleSink5", "R332", "10k", "T3/BTN_A", "GND"),
        ("XidleSink6", "R333", "10k", "T3/BTN_B", "GND"),
    ):
        if parts[key].GetReference() != ref or _pair(parts, key, value) != (a, b):
            raise ValueError(f"check recovery map for {ref} ({key})")
    for i, (name, net) in enumerate(
        (("TPclk", "sdi_clock"), ("TPdata", "swio"), ("TPenable", "sdi_enable")), 1
    ):
        fp = parts[f"CLK_GATE/{name}"]
        if fp.GetReference() != f"TP{i}" or fp.FindPadByNumber("1").GetNetname() != net:
            raise ValueError(f"check recovery contact TP{i}")
    sup = _pins(parts, "SUP/U1", "RP2040")
    if (sup[13], sup[14], sup[15], sup[34]) != (
        "prog_request",
        "prog_clock",
        "prog_data",
        "oe_n",
    ):
        raise ValueError("programmer GPIO map changed")
    for i in range(8):
        target = _pins(parts, f"T{i}/CORE/U1", "CH32X035G8R6")
        if (
            target[6] != f"T{i}/3V3N"
            or _pair(parts, f"SWIO/RU{i}", "10k") != (target[28], target[6])
            or _pair(parts, f"Xbleed{i}", "10k") != (target[1], "GND")
        ):
            raise ValueError(f"T{i} debug leaf bias changed")


def _debug(parts: Parts) -> dict[str, int]:
    _links(parts)
    gate = _pins(parts, "Xinhibit", _SWITCH)
    switches = [
        _pins(parts, k, _SWITCH)
        for k in parts
        if k.startswith(("CLK/SW", "SWIO/SW", "CLK_GATE/SW"))
    ]
    targets = [_pins(parts, f"T{i}/CORE/U1", "CH32X035G8R6") for i in range(8)]
    if gate[4] != "prog_grant" or any(
        (s[2], s[5]) != ("GND", "3V3") for s in [gate, *switches]
    ):
        raise ValueError("invalid root drive or switch rails")
    cases = hazards = 0
    for address, oe, request in product(range(8), range(2), range(2)):
        levels = {"GND": 0, "oe_n": oe, "prog_request": request}
        levels.update({f"swio_a{i}": (address >> i) & 1 for i in range(3)})
        levels["sdi_enable"] = levels[gate[1 if levels[gate[6]] else 3]]
        edges = [(s[4], s[1 if levels[s[6]] else 3]) for s in switches]
        connected = set()
        for root, pin in (("sdi_clock", 1), ("swio", 28)):
            nodes = _reached(root, edges)
            found = [
                (i, p) for i, t in enumerate(targets) for p in (1, 28) if t[p] in nodes
            ]
            connected.update(i for i, _ in found)
            if found != ([(address, pin)] if request and not oe else []):
                raise ValueError(
                    f"unexpected {root} reach at {address}, OE {oe}, request {request}"
                )
        # Both roots agree. A requested connection ignores the power mask.
        for mask in range(256):
            cases += 1
            if any(not mask & (1 << i) for i in connected):
                hazards += 1
    return {"combinations": cases, "selected_off": hazards}


def _fault(parts: Parts, unit: str, side: str) -> tuple[Edge, Edge]:
    fi = f"{unit}/FI1/"
    brk = _pins(parts, fi + f"SW{side}B", _SWITCH)
    shv = _pins(parts, fi + f"SW{side}V", _SWITCH)
    if (
        shv[6] != f"{unit}/SHV_{side}"
        or brk[6] != f"{unit}/BRK_{side}"
        or _pair(parts, fi + f"R{side}V", "470") != (shv[1], "3V3")
    ):
        raise ValueError(f"invalid segment switch at {unit} {side}")
    return (brk[3], brk[4]), (shv[6], shv[4])


def _channels(parts: Parts) -> dict[str, str]:
    # Bridge the two cable contacts pin for pin. Break switches pass on zero.
    edges = [
        (
            parts["J0"].FindPadByNumber(p).GetNetname(),
            parts["T0/J1"].FindPadByNumber(p).GetNetname(),
        )
        for p in ("5", "7")
    ]
    drivers = {}
    receivers = {}
    shunts = {}
    for unit in _RING:
        ac = f"{unit}/AC/"
        tx = _pins(parts, ac + "U2", "74LVC2G17GW,125")
        rx = _pins(parts, ac + "U1", "74LVC2G17GW,125")
        rail = "3V3" if unit == "SUP" else f"{unit}/3V3N"
        if (
            tx[5] != rail
            or rx[5] != rail
            or _pair(parts, ac + "D10", "RB751V-40") != (ac + "guard", rail)
        ):
            raise ValueError(f"wrong interface supply or guard diode at {unit}")
        for side, r, pin in (("A", 2, 4), ("B", 1, 6)):
            output, contact = _pair(parts, ac + f"R{r}", "150")
            link = 3 if side == "A" else 4
            far, plate = _pair(parts, ac + f"R{link}", "470")
            cap = _pair(parts, ac + f"C{link + 2}", "2n2")
            if (
                output != tx[pin]
                or cap != (plate, rx[1 if side == "A" else 3])
                or plate == cap[1]
            ):
                raise ValueError(f"broken AC boundary at {unit} {side}")
            drivers[unit, side] = contact
            receivers[unit, side] = far
            if unit == "T6":
                continue
            link_edge, (control, contact) = _fault(parts, unit, side)
            edges.append(link_edge)
            shunts[control] = contact
    hazards = {}
    for (unit, side), net in drivers.items():
        step = 1 if side == "A" else -1
        peer = _RING[(_RING.index(unit) + step) % len(_RING)]
        reached = _reached(net, edges)
        if [k for k, n in receivers.items() if n in reached] != [(peer, side)]:
            raise ValueError(f"wrong neighbour at {unit} {side}")
        for control, contact in shunts.items():
            if contact in reached:
                hazards[control] = f"{unit}/AC/U2.{4 if side == 'A' else 6}"
    return hazards


def audit(board: pcbnew.BOARD, mapping: dict[str, str]) -> dict[str, object]:
    """Use pad nets and ideal switches, without inferring leakage or rail voltage."""
    parts = {mapping[fp.GetReference()]: fp for fp in board.GetFootprints()}
    return {"debug": _debug(parts), "shunt_to_transmitter": _channels(parts)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    path = parser.parse_args().board
    mapping = json.loads(path.with_name("placement-map.json").read_text())
    result = audit(pcbnew.LoadBoard(str(path)), mapping)
    result["board_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
