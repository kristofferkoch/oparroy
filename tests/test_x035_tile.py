"""Measure both rows with KiCad's transformed lands and front courtyards."""

from __future__ import annotations

import os
from itertools import combinations, pairwise
from math import dist
from pathlib import Path

import pytest

from design.ci_tiles import CI_STATUS_LEDS
from design.x035_node import capture
from design.x035_tile import CELL_MM, placement
from oparroy.dsl import KiCadLibraries, check, raise_on_errors, solve

pcbnew = pytest.importorskip("pcbnew")
_BYPASS_MM = 2.3
_BULK_MM = 4.3


@pytest.mark.parametrize("bottom", [False, True])
def test_tile(kicad_libs: KiCadLibraries, *, bottom: bool) -> None:
    node = capture(kicad_libs, status_leds=CI_STATUS_LEDS)
    raise_on_errors(solve(node).issues)
    raise_on_errors(check(node, footprints=kicad_libs))
    parts = node.flatten().parts
    poses = placement(bottom=bottom)
    assert poses.keys() == parts.keys()
    root = Path(os.environ["OPARROY_KICAD_FOOTPRINT_DIR"])
    boxes = {}
    pads = {}
    for path, (x, y, angle) in poses.items():
        library = parts[path].footprint
        assert library
        if path.startswith("SL1/D"):
            assert library == "LED_SMD:LED_1206_3216Metric"
        group, name = library.split(":")
        fp = pcbnew.FootprintLoad(str(root / f"{group}.pretty"), name)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        fp.SetOrientationDegrees(angle)
        box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        assert 0 < box.GetLeft() < box.GetRight() < pcbnew.FromMM(CELL_MM), path
        assert 0 < box.GetTop() < box.GetBottom() < pcbnew.FromMM(CELL_MM), path
        boxes[path] = box
        for pad in fp.Pads():
            pads[path, pad.GetNumber()] = pcbnew.ToMM(pad.GetPosition())
    for a, b in combinations(boxes, 2):
        assert not boxes[a].Intersects(boxes[b]), (a, b)

    for pin, land in (("6", "1"), ("7", "2")):
        target = pads["CORE/U1", pin]
        bypass = dist(target, pads["C1", land])
        bulk = dist(target, pads["C2", land])
        assert bypass < _BYPASS_MM
        assert bulk < _BULK_MM
        assert bypass < dist(target, pads["C1", "2" if land == "1" else "1"])
    # The return row rotates the contact sequence along with the package.
    contacts = [pads[f"TP{i}", "1"] for i in (1, 2, 3, 4)]
    for (x, y), (u, v) in pairwise(contacts):
        assert y == v
        assert u - x == (-3 if bottom else 3)
