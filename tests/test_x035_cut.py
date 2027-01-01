"""Challenge cut-state reach on the integrated netlist."""

import itertools

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import x035_cut, x035_integrated_route  # noqa: E402
from design import x035_array  # noqa: E402
from oparroy.dsl import KiCadLibraries, annotate  # noqa: E402


@pytest.mark.heavy
def test_cut_paths(kicad_libs: KiCadLibraries) -> None:
    circuit, sites = x035_integrated_route.placement(kicad_libs)
    refs = dict(annotate(circuit).refs)
    mapping = {ref: key for key, ref in refs.items()}
    board = pcbnew.BOARD()
    x035_array.populate(board, circuit, refs, sites)
    report = x035_cut.audit(board, mapping)
    assert report["debug"] == {"combinations": 8192, "selected_off": 1024}
    # A goes clockwise, B goes back to the previous injector. T6 has none.
    ring = ("SUP", *(f"T{i}" for i in range(8)), "SUP")
    expected = {}
    for unit, peer in itertools.pairwise(ring):
        if unit != "T6":
            expected[f"{unit}/SHV_A"] = f"{unit}/AC/U2.4"
            expected[f"{unit}/SHV_B"] = f"{peer}/AC/U2.6"
    assert report["shunt_to_transmitter"] == expected

    for key, pin, net, error in (
        ("Xclock", "2", "swio", "recovery map"),
        ("Xinhibit", "1", "prog_request", "unexpected"),
        ("SWIO/RU5", "2", "3V3", "leaf bias"),
        ("T6/AC/D10", "2", "3V3", "guard diode"),
        ("T5/AC/C5", "2", "T5/AC/plate_a", "AC boundary"),
        ("T5/FI1/SWBB", "3", "SEG5_B", "wrong neighbour"),
    ):
        pad = board.FindFootprintByReference(refs[key]).FindPadByNumber(pin)
        original = pad.GetNet()
        pad.SetNet(board.FindNet(net))
        with pytest.raises(ValueError, match=error):
            x035_cut.audit(board, mapping)
        pad.SetNet(original)
