"""Re-read the placement sketch independently of pcbnew."""

from pathlib import Path

import pytest

from oparroy.dsl import KiCadLibraries, annotate, annotation_from_pcb, parse_board

pytest.importorskip("pcbnew")
from design import x035_array

pytestmark = pytest.mark.heavy


def test_ci_clusters(tmp_path: Path, kicad_libs: KiCadLibraries) -> None:
    array = x035_array.capture(kicad_libs)
    flat = array.flatten()
    refs = annotate(array).refs
    text = x035_array.generate(tmp_path).read_text()
    assert annotation_from_pcb(array, text).refs == refs
    board = parse_board(text)
    assert board.copper_layers == ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
    assert not board.segments
    assert not board.vias
    placed = {fp.ref: fp for fp in board.footprints}
    assert len(placed) == len(board.footprints) == 8 * 18
    for path, part in flat.parts.items():
        fp = placed[refs[path]]
        assert fp.layer == "F.Cu"
        assert fp.lib == part.footprint
        assert {pad.number: pad.net for pad in fp.pads} == {
            pin.number: pin.net.name if pin.net else None for pin in part.pins
        }, path
    for tile, column in enumerate((0, 1, 2, 3, 3, 2, 1, 0)):
        fp = placed[refs[f"T{tile}/CORE/U1"]]
        assert fp.at.x == 37.5 + 55 * column
        assert fp.at.y == (37.5 if tile in range(4) else 142.5)
        nets = {pad.number: pad.net for pad in fp.pads}
        assert nets["6"] == f"T{tile}_VDD"
        assert nets["7"] == "GND"
        assert nets["1"] == f"T{tile}_sdi_clock"
        assert nets["28"] == f"T{tile}_sdi_data"
    for net in flat.nets.values():
        if net.name != "GND":
            assert len({p.part.ref.split("/")[0] for p in net.pins}) == 1


def test_extra_slot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slots = x035_array.placement()
    slots["T8/CORE/U1"] = (0, 0, 0)
    monkeypatch.setattr(x035_array, "placement", lambda: slots)
    with pytest.raises(ValueError, match="placement differs"):
        x035_array.generate(tmp_path)
