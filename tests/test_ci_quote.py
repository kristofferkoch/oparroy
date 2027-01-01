"""Exercise the CI quote export with KiCad and reject incomplete populations."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.importorskip("pcbnew")

import pcbnew

from design import x035_ac, x035_ac_parts, x035_delay, x035_delay_parts
from design.ci_quote import BOARD, _assembly, _plots, quote, source_for
from oparroy.dsl import KiCadLibraries

_PLACEMENTS = 546
_LINES = 39
_LAUNCH_DIODES = 18
_FAB_FILES = 13


def test_kelvin_lands_share_only_the_fitted_termination() -> None:
    board = pcbnew.LoadBoard(str(BOARD))
    placed = board.FindFootprintByReference("R234")
    library = BOARD.parents[1] / "lib" / "Oparroy.pretty"
    original = pcbnew.FootprintLoad(str(library), "R_0603_1608Metric_Kelvin")
    for fp in (original, placed):
        assert fp.GetDuplicatePadNumbersAreJumpers()
        pads = list(fp.Pads())
        assert sorted(
            (pad.GetNumber(), pcbnew.ToMM(pad.GetFPRelativePosition())) for pad in pads
        ) == [
            ("1", (-0.825, -0.275)),
            ("1", (-0.825, 0.275)),
            ("2", (0.825, -0.275)),
            ("2", (0.825, 0.275)),
        ]
        for pad in pads:
            assert pcbnew.ToMM(pad.GetSize()) == (0.8, 0.35)
            for layer in (pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste):
                assert pad.IsOnLayer(layer)


def test_source_requires_exact_package_and_value() -> None:
    assert source_for("74LVC1G3157", "Package_TO_SOT_SMD:SOT-23-6").lcsc == "C3040658"
    assert source_for("100n", "Capacitor_SMD:C_0603_1608Metric").lcsc == "C14663"
    with pytest.raises(ValueError, match="No unique"):
        source_for("100n", "Resistor_SMD:R_0603_1608Metric")


@pytest.mark.parametrize("count", [0, 2])
def test_placement_coverage(tmp_path: Path, count: int) -> None:
    pos = tmp_path / "pos.csv"
    pos.write_text(
        "Ref,Val,Package,PosX,PosY,Rot,Side\n" + "R1,27,0603,1,-2,0,top\n" * count
    )
    with pytest.raises(ValueError, match=r"Duplicate|Missing"):
        _assembly(pos, tmp_path, {"R1": "C25190"}, [])


def _check_rings(archive: ZipFile) -> None:
    # RV1 mounting tab, signal via and RV1 ground pin on the fixture.
    isolated = (b"X82000000Y-21100000D03*", b"X32725000Y-35100000D03*")
    ground = b"X75000000Y-28000000D03*"
    for layer in ("ci-In1_Cu.g1", "ci-In2_Cu.g2"):
        copper = archive.read(layer)
        assert b"G36*" in copper
        assert all(flash not in copper for flash in isolated)
        assert (ground in copper) == (layer == "ci-In1_Cu.g1")
    for layer in ("ci-F_Cu.gtl", "ci-B_Cu.gbl"):
        copper = archive.read(layer)
        assert all(flash in copper for flash in (*isolated, ground))
    plated = archive.read("ci-PTH.drl")
    assert b"X81.85Y-21.1G85X82.15Y-21.1" in plated
    assert b"X32.725Y-35.1" in plated


@pytest.mark.heavy
@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="needs nix develop")
def test_export_quote(tmp_path: Path) -> None:
    board = tmp_path / "candidate.kicad_pcb"
    before = BOARD.read_bytes()
    board.write_bytes(before)
    shutil.copyfile(BOARD.with_suffix(".kicad_pro"), board.with_suffix(".kicad_pro"))
    out = tmp_path / "package"
    quote(board, out)
    assert board.read_bytes() == before
    with (out / "bom.csv").open() as stream:
        bom = list(csv.DictReader(stream))
    refs = [ref for line in bom for ref in line["Designator"].split(",")]
    with (out / "cpl.csv").open() as stream:
        positions = list(csv.DictReader(stream))
    assert sorted(refs) == sorted(row["Designator"] for row in positions)
    assert len(refs) == len(set(refs)) == _PLACEMENTS
    assert len(bom) == _LINES
    sources = {
        ref: row["LCSC Part #"] for row in bom for ref in row["Designator"].split(",")
    }
    assert sources["R1"] == "C21190"  # 1k enable
    assert sources["R231"] == "C23162"  # 4k7 ADC chip select
    assert [line for line in bom if line["Designator"] == "R234"] == [
        {
            "Comment": "R082",
            "Designator": "R234",
            "Footprint": "R_0603_1608Metric_Kelvin",
            "LCSC Part #": "C56322953",
        }
    ]
    assert "J2" in refs
    assert not {"J1", "J3", "RV1", "TP1", "U87"}.intersection(refs)
    review = (out / "review.txt").read_text()
    assert "Through-via pairs below 0.60 mm pitch" in review
    assert "603 total, 0 undersized before plotting." in review
    assert "Trial foil 120 um, 0 openings for review" in review
    assert "CHECK U28 56 x 0.200 by 0.875 mm R0.05 area 0.558 aspect 1.333" in review
    assert "R234 4 x 0.350 by 0.800 mm R0.0875 area 0.848 aspect 2.333" in review
    assert "U28 4 x 1.290 by 1.290 mm" in review
    assert "Confirm R234 split lands" in review
    assert "Hand fit J1 C22385222" in review
    assert "5 assemblies before attrition" in review
    for line in bom:
        count = len(line["Designator"].split(","))
        code = line["LCSC Part #"]
        assert any(
            row.startswith(f"{code} ") and f" need {5 * count} " in row
            for row in review.splitlines()
        )
    with ZipFile(out / "quote-only.zip") as archive:
        assert len(archive.namelist()) == _FAB_FILES
        for layer in ("ci-F_Cu.gtl", "ci-F_Mask.gts", "ci-F_Paste.gtp"):
            _check_split_flashes(archive.read(layer))
        _check_rings(archive)
        for drill in ("ci-NPTH.drl", "ci-PTH.drl"):
            assert b"M30" in archive.read(drill)
    with pytest.raises(FileExistsError):
        quote(board, out)


def test_export_rejects_unknown_reference(tmp_path: Path) -> None:
    board = tmp_path / "candidate.kicad_pcb"
    board.write_text(
        BOARD.read_text().replace(
            '(property "Reference" "J2"', '(property "Reference" "J999"'
        )
    )
    shutil.copyfile(BOARD.with_suffix(".kicad_pro"), board.with_suffix(".kicad_pro"))
    out = tmp_path / "package"
    with pytest.raises(ValueError, match="reference set"):
        quote(board, out)
    assert not out.exists()


@pytest.mark.parametrize(("reference", "number"), [("J2", "A5"), ("U28", "57")])
def test_export_rejects_missing_paste(
    tmp_path: Path, reference: str, number: str
) -> None:
    source = tmp_path / "candidate.kicad_pcb"
    board = pcbnew.LoadBoard(str(BOARD))
    footprint = next(
        fp for fp in board.GetFootprints() if fp.GetReference() == reference
    )
    removed = 0
    for pad in footprint.Pads():
        if not pad.IsOnLayer(pcbnew.F_Paste):
            continue
        if pad.GetNumber() != number and pad.IsOnLayer(pcbnew.F_Cu):
            continue
        layers = pad.GetLayerSet()
        layers.removeLayer(pcbnew.F_Paste)
        pad.SetLayerSet(layers)
        removed += 1
    assert removed == (4 if reference == "U28" else 1)
    pcbnew.SaveBoard(str(source), board)
    shutil.copyfile(BOARD.with_suffix(".kicad_pro"), source.with_suffix(".kicad_pro"))
    out = tmp_path / "package"
    with pytest.raises(
        ValueError, match=f"Missing solder paste for {reference} pad {number}"
    ):
        quote(source, out)
    assert not out.exists()


def test_export_rejects_empty_plots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from design import ci_quote  # noqa: PLC0415 — only needed to inject a broken export

    monkeypatch.setattr(ci_quote, "_export", lambda *_: None)
    with pytest.raises(ValueError, match="Incomplete"):
        _plots(tmp_path / "board.kicad_pcb", tmp_path)


def _check_split_flashes(plot: bytes) -> None:
    # The capture fixes R234 at (84, 146) mm, rotated 180°. Check actual
    # pad flashes on each plotted layer independently of the footprint.
    for x in (83175000, 84825000):
        for y in (145725000, 146275000):
            assert f"X{x}Y-{y}D03*".encode() in plot


def test_protected_population(kicad_libs: KiCadLibraries) -> None:
    board = x035_delay.capture(kicad_libs)
    ac = x035_ac_parts.fitted(x035_ac.capture(kicad_libs))
    orders = x035_delay_parts.overrides(board, ac)
    assert sum(p.lcsc == "C77298" for p in orders.values()) == _LAUNCH_DIODES
    assert orders["SUP/AC/D5"].value == "BAS70-04"
    assert orders["SUP/AC/D7"].value == "BAT54S"
    assert orders["RovLo"].lcsc == "C2076118"
    assert orders["Ztime"].lcsc == "C1636"
    for bank in ("north", "middle", "south"):
        assert orders["Zd_source_" + bank].lcsc == "C25118"
    for i in range(2):
        assert orders[f"PLANE/OBS{i}/U1"].lcsc == "C2864745"
        for pin in (3, 4, 5, 6, 11, 12, 13, 14):
            assert orders[f"Zobs{i}_{pin}"].lcsc == "C25744"
    board.parts["SUP/AC/D6"].value = "BAT54S"
    with pytest.raises(ValueError, match="SUP/AC/D6"):
        x035_delay_parts.overrides(board, ac)
