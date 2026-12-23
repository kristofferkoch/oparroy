"""Prove physical address order, root gating and clock selector fit."""

import os
from itertools import combinations
from math import dist
from pathlib import Path

import pytest

from design import x035_clock
from oparroy.dsl import KiCadLibraries, check, raise_on_errors, solve

_MAX_BYPASS_SPAN_MM = 2.6


def test_clock_selection(kicad_libs: KiCadLibraries) -> None:
    block = x035_clock.capture(kicad_libs)
    raise_on_errors(check(block, footprints=kicad_libs))
    raise_on_errors(solve(block).issues)
    parts = block.flatten().parts
    assert parts.keys() == x035_clock.placement().keys()
    nets = {
        path: {pin.number: pin.net.name for pin in part.pins if pin.net}
        for path, part in parts.items()
    }
    for key, probe, root in (
        ("D", "swio", "sdi_data_tree"),
        ("C", "sdi_clock", "sdi_clock_tree"),
    ):
        pins = nets[f"CLK_GATE/SW{key}"]
        assert pins == {
            "1": root,
            "2": "GND",
            "3": f"CLK_GATE/open_{key}",
            "4": probe,
            "5": "3V3",
            "6": "sdi_enable",
        }
        assert sum(pins["3"] in pad_map.values() for pad_map in nets.values()) == 1
    assert parts["CLK_GATE/Rdisable"].value == "10k"
    assert nets["CLK_GATE/Rdisable"] == {"1": "sdi_enable", "2": "GND"}
    assert nets["CLK_GATE/TPclk"] == {"1": "sdi_clock"}
    assert nets["CLK_GATE/TPenable"] == {"1": "sdi_enable"}
    # Follow the captured throws by net name and pin number, independent of
    # instance numbering. At S=0 pad 4 connects to pad 3, at S=1 to pad 1.
    switches = {
        pins["4"]: pins for path, pins in nets.items() if path.startswith("CLK/")
    }
    for address in range(8):
        line = "sdi_clock_tree"
        for bit in (2, 1, 0):
            pins = switches[line]
            assert pins["6"] == f"swio_a{bit}"
            assert pins["2"] == "GND"
            assert pins["5"] == "3V3"
            line = pins["1" if address & (1 << bit) else "3"]
        assert line == f"T{address}_sdi_clock"

    for index in range(1, 10):
        cap = f"CLK_GATE/C{index}"
        assert parts[cap].value == "100n"
        assert nets[cap] == {"1": "3V3", "2": "GND"}


def test_clock_courtyards(kicad_libs: KiCadLibraries) -> None:
    pcbnew = pytest.importorskip("pcbnew")
    board = pcbnew.LoadBoard(str(Path("boards/ci/oparroy-ci.kicad_pcb").resolve()))
    root = Path(os.environ["OPARROY_KICAD_FOOTPRINT_DIR"])
    existing = {}
    for fp in board.GetFootprints():
        box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        existing[fp.GetReference()] = box
    parts = x035_clock.capture(kicad_libs).flatten().parts
    boxes = {}
    pads = {}
    for path, (x, y, angle) in x035_clock.placement().items():
        library = parts[path].footprint
        assert library
        group, name = library.split(":")
        fp = pcbnew.FootprintLoad(str(root / f"{group}.pretty"), name)
        fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        fp.SetOrientationDegrees(angle)
        box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        assert pcbnew.FromMM(65) < box.GetTop() < box.GetBottom() < pcbnew.FromMM(115)
        boxes[path] = box
        assert {pad.GetNumber() for pad in fp.Pads()} == {
            pin.number for pin in parts[path].pins
        }
        for pad in fp.Pads():
            pads[path, pad.GetNumber()] = pcbnew.ToMM(pad.GetPosition())
    conflicts = [
        (name, ref)
        for name, box in boxes.items()
        for ref, other in existing.items()
        if box.Intersects(other)
    ]
    assert not conflicts, conflicts
    for a, b in combinations(boxes, 2):
        assert not boxes[a].Intersects(boxes[b]), (a, b)
    switches = [*(f"CLK/SW{i}" for i in range(1, 8)), "CLK_GATE/SWD", "CLK_GATE/SWC"]
    for index, name in enumerate(switches, start=1):
        cap = f"CLK_GATE/C{index}"
        assert dist(pads[name, "5"], pads[cap, "1"]) < _MAX_BYPASS_SPAN_MM
