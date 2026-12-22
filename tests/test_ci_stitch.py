"""Check CI finishing copper against KiCad geometry."""

from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.stitch import stitch  # noqa: E402

_SOURCE = Path(__file__).parents[1] / "boards/ci/oparroy-ci.kicad_pcb"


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
