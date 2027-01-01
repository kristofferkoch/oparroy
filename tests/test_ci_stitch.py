"""Check CI finishing copper against KiCad geometry."""

from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.stitch import _mesh, _spread, stitch  # noqa: E402

_SOURCE = Path(__file__).parents[1] / "boards/ci/oparroy-ci.kicad_pcb"


@pytest.mark.heavy
def test_outer_pours_and_stitches_avoid_existing_copper() -> None:
    board = pcbnew.LoadBoard(str(_SOURCE))
    # Force even a same-net pad to exclude an otherwise open grid point.
    pad = next(p for p in board.GetPads() if p.GetNetname() == "GND")
    pad.SetPosition(pcbnew.VECTOR2I_MM(2, 2))
    original = {t.m_Uuid.AsString() for t in board.GetTracks()}
    count = stitch(board)
    vias = [t for t in board.GetTracks() if t.m_Uuid.AsString() not in original]
    assert count == len(vias) > 0
    assert all(isinstance(v, pcbnew.PCB_VIA) and v.GetNetname() == "GND" for v in vias)
    points = {pcbnew.ToMM(v.GetPosition()) for v in vias}
    assert (2, 2) not in points
    assert (238, 178) in points
    assert (14, 74) not in points  # Boundary connector via keepout.
    zones = {z.GetZoneName(): z for z in board.Zones()}
    for layer in ("F.Cu", "B.Cu"):
        zone = zones[f"outer-ground-{layer}"]
        assert zone.GetLayer() == board.GetLayerID(layer)
        assert zone.GetNetname() == "GND"
        assert zone.GetIslandRemovalMode() == pcbnew.ISLAND_REMOVAL_MODE_ALWAYS
        assert (
            zone.GetAssignedPriority()
            < zones["regulator-thermal-tab"].GetAssignedPriority()
        )
    with pytest.raises(ValueError, match="already present"):
        stitch(board)


def test_short_gap_requires_a_long_detour() -> None:
    # Two tips 0.4 mm apart, connected only around the end of a slot.
    outline = pcbnew.SHAPE_POLY_SET()
    outline.NewOutline()
    for x, y in ((0, 0), (10, 0), (10, 3), (0, 3), (0, 2), (9, 2), (9, 1), (0, 1)):
        outline.Append(x * 200000, y * 200000)
    distance = dict.fromkeys(_mesh(outline), 100)
    _spread(distance, {(0, 0)})
    assert (0, 1) not in distance
    assert distance[0, 2] == 20  # noqa: PLR2004 — nine across, two down and nine back
    _spread(distance, {(0, 2)})
    assert distance[1, 2] == 1
    assert distance[0, 0] == 0
