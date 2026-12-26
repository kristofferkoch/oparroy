"""Exercise the split damping trees without a private IBIS file."""

import pytest

from oparroy.dsl import Circuit, KiCadLibraries, annotate

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import scan_damp, scan_si  # noqa: E402
from design import x035_damp, x035_efuse  # noqa: E402


def _fixture(
    circuit: Circuit, refs: dict[str, str], signal: str = "srclk"
) -> pcbnew.BOARD:
    # A separate straight track for each net, with all its pins on that line.
    board = pcbnew.BOARD()
    nets = [signal + "_src", signal, *(f"{signal}_{i}" for i in range(1, 5))]
    for y, name in enumerate(nets):
        net = pcbnew.NETINFO_ITEM(board, name)
        board.Add(net)
        pins = circuit.nets[name].pins
        for x, pin in enumerate(pins):
            ref = refs[pin.part.ref]
            fp = board.FindFootprintByReference(ref)
            if not fp:
                fp = pcbnew.FOOTPRINT(board)
                fp.SetReference(ref)
                fp.SetValue(str(pin.part.value))
                board.Add(fp)
            pad = pcbnew.PAD(fp)
            pad.SetNumber(pin.number)
            pad.SetNet(net)
            layers = pcbnew.LSET()
            layers.AddLayer(pcbnew.F_Cu)
            pad.SetLayerSet(layers)
            pad.SetPosition(pcbnew.VECTOR2I_MM(x * 8, y * 3))
            fp.Add(pad)
        track = pcbnew.PCB_TRACK(board)
        track.SetLayer(pcbnew.F_Cu)
        track.SetNet(net)
        track.SetStart(pcbnew.VECTOR2I_MM(0, y * 3))
        track.SetEnd(pcbnew.VECTOR2I_MM((len(pins) - 1) * 8, y * 3))
        board.Add(track)
    return board


def test_damping_on_measured_pads(kicad_libs: KiCadLibraries) -> None:
    circuit = x035_damp.capture(kicad_libs)
    refs = dict(annotate(circuit).refs)
    refs["Y0"] = "R600"
    board = _fixture(circuit, refs)
    tree = scan_damp.routed_tree(board, refs, circuit, "srclk")
    assert len(tree.paths) == 13  # noqa: PLR2004 — eleven controls and two observers
    assert all(pin.startswith("U") for pin in tree.paths)
    deck, pads = scan_si.ladder(tree)
    for i, ohm in enumerate((33, 68, 68, 68, 68)):
        ref = refs[f"Y{i}"]
        assert f"Rlink{i} {pads[ref + '.1']} {pads[ref + '.2']} {ohm}" in deck
    fine, _ = scan_si.ladder(tree, fine=True)
    assert len(fine) > len(deck)
    source = board.FindFootprintByReference("R600")
    source.SetValue("68")
    with pytest.raises(ValueError, match="expected fitted 33"):
        scan_damp.routed_tree(board, refs, circuit, "srclk")
    source.SetValue("33")
    source.SetDNP(True)  # noqa: FBT003 — KiCad positional API
    with pytest.raises(ValueError, match="expected fitted 33"):
        scan_damp.routed_tree(board, refs, circuit, "srclk")
    source.SetDNP(False)  # noqa: FBT003 — KiCad positional API
    source.FindPadByNumber("2").SetNet(board.FindNet("srclk_src"))
    with pytest.raises(ValueError, match="wrong scan pads"):
        scan_damp.routed_tree(board, refs, circuit, "srclk")


def test_guarded_commit(kicad_libs: KiCadLibraries) -> None:
    circuit = x035_efuse.capture(kicad_libs)
    refs = dict(annotate(circuit).refs)
    board = _fixture(circuit, refs, "commit")
    guard = board.FindFootprintByReference(refs["Zguard"])
    tree = scan_damp.routed_tree(board, refs, circuit, "commit")
    assert tree.driver == refs["Zguard"] + ".6"
    assert len(tree.paths) == 13  # noqa: PLR2004 — eleven registers and two observers
    guard.SetDNP(True)  # noqa: FBT003 — KiCad positional API
    with pytest.raises(ValueError, match="expected fitted COMMIT guard"):
        scan_damp.routed_tree(board, refs, circuit, "commit")


def test_grid_anchor_requires_a_unique_endpoint_inside_copper() -> None:
    board = pcbnew.BOARD()
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference("U1")
    board.Add(fp)
    pad = pcbnew.PAD(fp)
    pad.SetNumber("6")
    pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
    pad.SetDrillSize(pcbnew.VECTOR2I(0, 0))
    pad.SetPosition(pcbnew.VECTOR2I(0, 0))
    pad.SetSize(pcbnew.VECTOR2I_MM(0.3, 0.3))
    fp.Add(pad)
    pads = {"U1.6": (0, 0, pcbnew.F_Cu)}
    near = (50000, 0, pcbnew.F_Cu)
    far = (100000, 0, pcbnew.F_Cu)
    assert scan_damp.grid_anchors(board, pads, [(near, far)]) == {"U1.6": near}
    assert (
        scan_damp.grid_anchors(board, pads, [(near, (-50000, 0, pcbnew.F_Cu))]) == pads
    )
    assert (
        scan_damp.grid_anchors(board, pads, [(far, (200000, 0, pcbnew.F_Cu))]) == pads
    )
    pad.SetSize(pcbnew.VECTOR2I_MM(0.05, 0.05))
    assert scan_damp.grid_anchors(board, pads, [(near, far)]) == pads
