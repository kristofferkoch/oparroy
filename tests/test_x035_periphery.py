"""Verify all CI peripheral sites against KiCad front courtyards."""

from __future__ import annotations

import json
import os
from itertools import combinations
from math import dist
from pathlib import Path

import pytest

from design.ci_tiles import CI_STATUS_LEDS
from design.x035_node import capture
from oparroy.dsl import KiCadLibraries

pytest.importorskip("pcbnew")
import pcbnew

from design.x035_array import placement as clusters
from design.x035_periphery import placement

_CI = Path(__file__).resolve().parents[1] / "boards" / "ci"
_CENTRE_BAND = (65, 115)
_MAX_SCAN_SUPPLY_MM = 2.6


def test_periphery(kicad_libs: KiCadLibraries) -> None:
    board = pcbnew.LoadBoard(str(_CI / "oparroy-ci.kicad_pcb"))
    mapping = json.loads((_CI / "placement-map.json").read_text())
    replaced = {
        "U1",
        "C1",
        "C2",
        "TP1",
        "TP2",
        "TP3",
        "TP4",
        "PHY1/Rth1",
        "PHY1/Rth2",
        "PHY1/Rfb",
    }
    old = {
        path: ref
        for ref, path in mapping.items()
        if path.startswith(("PLANE/T", "PLANE/R_T"))
        or (
            path.startswith("T")
            and path.split("/", 1)[1] not in replaced
            and "/SL1/" not in path
        )
    }
    peripheral = placement()
    assert peripheral.keys() == old.keys()
    nodes = clusters()
    assert nodes.keys().isdisjoint(peripheral)
    parts = capture(kicad_libs, status_leds=CI_STATUS_LEDS).flatten().parts
    root = Path(os.environ["OPARROY_KICAD_FOOTPRINT_DIR"])
    boxes = {}
    pins = {}
    cache = {}
    for path, (x, y, rotation) in (peripheral | nodes).items():
        if path in old:
            fp = board.FindFootprintByReference(old[path])
        else:
            library = parts[path.split("/", 1)[1]].footprint
            assert library
            if library not in cache:
                group, name = library.split(":")
                cache[library] = pcbnew.FootprintLoad(
                    str(root / f"{group}.pretty"), name
                )
            fp = cache[library]
        fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        fp.SetOrientationDegrees(rotation)
        box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        assert 0 < box.GetLeft() < box.GetRight() < pcbnew.FromMM(240), path
        assert 0 < box.GetTop() < box.GetBottom() < pcbnew.FromMM(180), path
        assert box.GetBottom() < pcbnew.FromMM(
            _CENTRE_BAND[0]
        ) or box.GetTop() > pcbnew.FromMM(_CENTRE_BAND[1]), path
        boxes[path] = box
        for pad in fp.Pads():
            pins[path, pad.GetNumber()] = pcbnew.ToMM(pad.GetPosition())
    for a, b in combinations(boxes, 2):
        assert not boxes[a].Intersects(boxes[b]), (a, b)
    for i in range(8):
        base = f"PLANE/T{i}"
        assert (
            dist(pins[f"{base}/C1", "1"], pins[f"{base}/U1", "16"])
            < _MAX_SCAN_SUPPLY_MM
        )
    assert peripheral["T0/J1"] == (14, 23, 90)
