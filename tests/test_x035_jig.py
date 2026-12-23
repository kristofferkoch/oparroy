"""Synthetic X035 drawing pairs and a pitch control from the saved V003 board."""

from dataclasses import replace
from pathlib import Path

import pytest

from design.x035_jig import Land, Probe, margin_um, registration
from oparroy.dsl import Point, parse_board

_LANDS = {
    "clock": Land(0, 0, 400, 350),
    "data": Land(1600, 0, 400, 350),
    "ground": Land(0, 1200, 400, 350),
    "target_ref": Land(1600, 1200, 400, 350),
}
_TIPS = {
    "clock": Probe(0, 0, 100, 50),
    "data": Probe(1700, 0, 100, 50),
    "ground": Probe(0, 1250, 100, 50),
    "target_ref": Probe(1600, 1001, 100, 50),
}


def test_keyed_registration() -> None:
    assert registration(_LANDS, _TIPS) == {
        "clock": 200,
        "data": 150,
        "ground": 150,
        "target_ref": 1,
    }
    at_edge = replace(_TIPS["target_ref"], error=51)
    with pytest.raises(ValueError, match="target_ref landing margin 0"):
        registration(_LANDS, {**_TIPS, "target_ref": at_edge})
    mirrored = {k: replace(t, x=1600 - t.x) for k, t in _TIPS.items()}
    with pytest.raises(ValueError, match="clock landing margin -1350"):
        registration(_LANDS, mirrored)


def test_missing_signal_and_coincident_lands() -> None:
    incomplete = _TIPS.copy()
    del incomplete["data"]
    with pytest.raises(ValueError, match="both drawings"):
        registration(_LANDS, incomplete)
    with pytest.raises(ValueError, match="both drawings"):
        registration({**_LANDS, "swio": _LANDS["data"]}, _TIPS)
    with pytest.raises(ValueError, match="touch or overlap"):
        registration(
            {**_LANDS, "data": _LANDS["clock"]}, {**_TIPS, "data": _TIPS["clock"]}
        )


def test_reject_invalid_dimensions() -> None:
    with pytest.raises(ValueError, match="landing area"):
        replace(_LANDS["ground"], half_height=0)
    with pytest.raises(ValueError, match="contact radius"):
        replace(_TIPS["ground"], radius=0)
    with pytest.raises(ValueError, match="nonnegative"):
        replace(_TIPS["ground"], error=-1)
    with pytest.raises(TypeError, match="integer"):
        replace(_TIPS["ground"], error=True)


def test_v003_pitch_control() -> None:
    # Use the actual copper centres and give the contact the entire pad.
    path = Path(__file__).parents[1] / "boards/node/oparroy-node.kicad_pcb"
    board = parse_board(path.read_text(encoding="utf-8"))
    lands = []
    for ref, net in (("TP1", "swio"), ("TP2", "3V3"), ("TP3", "GND")):
        (fp,) = (fp for fp in board.footprints if fp.ref == ref)
        (pad,) = fp.pads
        assert pad.net == net
        assert pad.shape == "rect"
        assert pad.size == Point(1.5, 1.5)
        assert pad.rotation_deg == 0
        pos = fp.board_position(pad.at)
        half_side = round(pad.size.x * 500)
        lands.append(
            Land(round(pos.x * 1000), round(pos.y * 1000), half_side, half_side)
        )
    first, middle, last = lands
    assert first.y == middle.y == last.y
    assert (middle.x - first.x, last.x - middle.x) == (3810, 3810)
    # docs/node-layout.md#placement. Centre the nominal fixture at TP2.
    # Add the artificial radius back to get the point-contact upper bound.
    gaps = []
    for offset, land in zip((-2540, 0, 2540), lands, strict=True):
        tip = Probe(middle.x + offset, middle.y, 1, 0)
        gaps.append(margin_um(land, tip) + tip.radius)
    assert gaps == [-520, 750, -520]
