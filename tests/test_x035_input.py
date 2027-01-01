"""Exercise the two input-tile BOMs, the actual scan map and KiCad readback."""

import json
from pathlib import Path

import pytest

from oparroy.dsl import KiCadLibraries, annotation_from_pcb

pcbnew = pytest.importorskip("pcbnew")
from design import x035_input_layout as study  # noqa: E402
from design.x035_input import capture  # noqa: E402

pytestmark = pytest.mark.heavy

_MAX_BYPASS_MM = 2.5
_MAX_CLAMP_MM = 3.5


def test_input_study(tmp_path: Path, kicad_libs: KiCadLibraries) -> None:
    study.generate(tmp_path)
    results = json.loads((tmp_path / "comparison.json").read_text())
    assert set(results) == {
        f"{phy}-{array}-{payload}"
        for phy in ("west", "south", "split")
        for array in ("west", "east")
        for payload in ("singles", "filter", "buttons")
    }
    variants = {flag: capture(kicad_libs, packed=flag) for flag in (False, True)}
    for name, metrics in results.items():
        path = tmp_path / name / "x035-input.kicad_pcb"
        refs = json.loads(path.with_suffix(".json").read_text())["refs"]
        board = pcbnew.LoadBoard(str(path))
        assert len(board.GetFootprints()) == len(refs)
        assert study.measure(board, refs) == pytest.approx(metrics)
        circuit = variants[not name.endswith("singles")]
        assert refs.keys() == circuit.parts.keys()
        assert annotation_from_pcb(circuit, path.read_text()).refs == refs
        for key, ref in refs.items():
            expected = {
                pin.number: pin.net.name for pin in circuit.parts[key].pins if pin.net
            }
            fp = board.FindFootprintByReference(ref)
            assert {
                p.GetNumber(): p.GetNetname() for p in fp.Pads() if p.GetNetname()
            } == expected
        assert metrics["bypass"] < _MAX_BYPASS_MM
        assert metrics["clamp"] < _MAX_CLAMP_MM
        assert refs["AC/RN1"] == "RN1"
        assert ("RN2" in refs) == (not name.endswith("singles"))
    baseline = results["west-west-singles"]
    assert baseline["uart"] < results["west-east-singles"]["uart"]
    assert baseline["guard"] < results["split-west-singles"]["guard"]
    assert results["west-west-filter"]["sites"] == baseline["sites"] - 2
    assert (
        results["west-west-filter"]["filter"] < results["west-west-buttons"]["filter"]
    )
    # Exercise both guards on real shapes, independent of the candidate metrics.
    pack = board.FindFootprintByReference(refs["AC/RN1"])
    pack.SetPosition(board.FindFootprintByReference(refs["T1/CORE/U1"]).GetPosition())
    with pytest.raises(ValueError, match="overlaps"):
        study.measure(board, refs)
    pack.SetPosition(pcbnew.VECTOR2I_MM(0, 0))
    with pytest.raises(ValueError, match="outside cell"):
        study.measure(board, refs)


@pytest.mark.parametrize("packed", [False, True])
def test_input_wiring(kicad_libs: KiCadLibraries, *, packed: bool) -> None:

    b = capture(kicad_libs, packed=packed)

    def net(ref: str, *pins: int) -> list[str | None]:
        return [
            pad.net.name if pad.net else None
            for pad in (b.parts[ref].pin(i) for i in pins)
        ]

    assert not any("PHY1" in k for k in b.parts)
    assert net("T1/CORE/U1", 11, 12, 18, 19) == ["tx_b", "rx_a", "tx_a", "rx_b"]
    assert net("AC/U1", 1, 3, 6, 4, 5) == [
        "AC/gate_a",
        "AC/gate_b",
        "rx_a",
        "rx_b",
        "3V3N",
    ]
    assert net("AC/U2", 1, 3, 6, 4, 5) == [
        "tx_b",
        "tx_a",
        "AC/drive_b",
        "AC/drive_a",
        "3V3N",
    ]
    assert net("AC/R1", 1, 2) == ["AC/drive_b", "SEG1_B"]
    assert net("AC/R2", 1, 2) == ["AC/drive_a", "TX_A#a"]
    assert net("AC/R3", 1, 2) == ["SEG1_A", "AC/plate_a"]
    assert net("AC/R4", 1, 2) == ["RX_B#a", "AC/plate_b"]
    assert net("AC/C5", 1, 2) == ["AC/plate_a", "AC/gate_a"]
    assert net("AC/C6", 1, 2) == ["AC/plate_b", "AC/gate_b"]
    assert net("T1/FI1/SWAB", 3, 4, 5, 6) == ["SEG2_A", "TX_A#a", "3V3", "BRK_A"]
    assert net("T1/FI1/SWBB", 3, 4, 5, 6) == ["SEG2_B", "RX_B#a", "3V3", "BRK_B"]
    assert net("T1/FI1/QPW", 1, 2, 3) == ["PWR", "3V3", "3V3N"]
    assert net("PLANE/T1/U1", 5, 9, 14) == [
        "T0_KA_CUT",
        "PLANE_chain_t1",
        "PLANE_chain_t0",
    ]
    assert {
        "T0_KA_CUT",
        "BTN_B",
        "POT_SEL",
        "SHV_B",
        "KA_CUT",
        "3V3N",
        "sel",
    } <= b.ports.keys()
    assert net("T1/CORE/U1", 10, 13, 17, 21, 22) == [
        "pot",
        "button_a",
        "button_b",
        "ka#a",
        "sel",
    ]
    assert net("AC/RN1", *range(1, 9)) == [
        "tx_b",
        "tx_a",
        "rx_a",
        "rx_b",
        "GND",
        "GND",
        "3V3N",
        "3V3N",
    ]
    singles = ["T1/FI1/RPF", "T1/RPA", "T1/RPB"]
    if packed:
        assert b.parts.keys().isdisjoint(singles)
        assert net("RN2", *range(1, 9)) == [
            "H1_filt",
            "btn_a",
            "btn_b",
            None,
            None,
            "3V3N",
            "3V3N",
            "POT_PWM",
        ]
    else:
        assert "RN2" not in b.parts
        assert [net(key, 1, 2) for key in singles] == [
            ["POT_PWM", "H1_filt"],
            ["btn_a", "3V3N"],
            ["btn_b", "3V3N"],
        ]
