"""Stage a quote-only JLCPCB assembly package for the CI board."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import pcbnew

from boards.ci import x035_ac_search, x035_integrated_route
from design import x035_ac, x035_ac_parts, x035_delay, x035_delay_parts
from design.ci_dfm import fabrication_review
from design.parts_db import PARTS
from oparroy.dsl import KiCadLibraries, PartRecord, Tier, ValueSource, annotate
from oparroy.dsl.ir import natural_key
from oparroy.dsl.parts_db import STOCK_MAX_AGE_DAYS

_ASSEMBLIES = 5
BOARD = Path(__file__).resolve().parents[1] / "boards/ci/oparroy-ci.kicad_pcb"
_LAYERS = (
    "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,"
    "F.Silkscreen,B.Silkscreen,F.Paste,B.Paste,Edge.Cuts"
)
_PLOTS = {
    ".gtl",
    ".g1",
    ".g2",
    ".gbl",
    ".gts",
    ".gbs",
    ".gto",
    ".gbo",
    ".gtp",
    ".gbp",
    ".gm1",
}


def source_for(value: str, footprint: str) -> PartRecord | ValueSource:
    """Resolve one population line, including the captured UMW switch choice."""
    matches: list[PartRecord | ValueSource] = []
    for record in PARTS.records:
        if record.footprint != footprint:
            continue
        if record.value == value:
            matches.append(record)
        matches.extend(s for s in record.value_sources if s.value == value)
    if value == "74LVC1G3157" and PARTS.find("sn74lvc1g3157-umw") in matches:
        return PARTS.find("sn74lvc1g3157-umw")
    if len(matches) != 1 or not matches[0].lcsc:
        raise ValueError(f"No unique LCSC source for {value} in {footprint}")
    return matches[0]


def _inventory(fitted: dict[str, str], review: list[str]) -> None:
    today = datetime.now(UTC).date()
    review.append(
        f"Committed stock snapshots for {_ASSEMBLIES} assemblies before attrition"
    )
    for code, count in sorted(Counter(fitted.values()).items()):
        source = next(
            item
            for part in (
                *PARTS.records,
                *x035_ac_parts.PARTS.records,
                *x035_delay_parts.RECORDS,
            )
            for item in (part, *part.value_sources)
            if item.lcsc == code
        )
        stock = source.stock
        required = _ASSEMBLIES * count
        line = f"{code} {source.tier or 'CHECK tier'} need {required}"
        if stock is None:
            line += " CHECK unknown stock"
        else:
            line += f" available {stock.count} on {stock.as_of}"
            if stock.count < required:
                line += " CHECK shortage"
            if stock.age_days(today) > STOCK_MAX_AGE_DAYS:
                line += " CHECK stale"
        review.append(line)


def check_paste(footprint: pcbnew.FOOTPRINT) -> None:
    """Require a paste opening on each SMT land of an assembled part."""
    copper, paste = (
        (pcbnew.B_Cu, pcbnew.B_Paste)
        if footprint.IsFlipped()
        else (pcbnew.F_Cu, pcbnew.F_Paste)
    )
    pads = list(footprint.Pads())
    # A windowed exposed pad uses separate paste-only apertures.
    apertures = [
        pad.GetPosition()
        for pad in pads
        if pad.IsOnLayer(paste) and not pad.IsOnLayer(copper)
    ]
    for pad in pads:
        if (
            pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD
            or not pad.IsOnLayer(copper)
            or pad.IsOnLayer(paste)
        ):
            continue
        shape = pad.GetEffectiveShape(copper)
        if not any(shape.Collide(position, 0) for position in apertures):
            raise ValueError(
                f"Missing solder paste for {footprint.GetReference()} "
                f"pad {pad.GetNumber()}"
            )


def integrated_parts(
    board: pcbnew.BOARD, *, delay: bool = False
) -> tuple[dict[str, str], dict[str, PartRecord]]:
    """Bind order-specific AC parts to their own capture paths only."""
    libs = KiCadLibraries.from_env()
    capture = (
        x035_delay.capture(libs) if delay else x035_integrated_route.placement(libs)[0]
    )
    mapping = {ref: key for key, ref in annotate(capture).refs.items()}
    ac = x035_ac_parts.fitted(x035_ac.capture(libs))
    overrides = x035_delay_parts.overrides(capture, ac) if delay else {}
    orders = {}
    x035_ac_search.verify_pads(board, mapping, capture)
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        key = mapping[ref]
        part = capture.parts[key]
        if (fp.GetValue(), fp.GetFPIDAsString(), fp.IsDNP()) != (
            part.value,
            part.footprint,
            part.dnp,
        ):
            raise ValueError(f"{ref} differs from {key}")
        if key in overrides:
            orders[ref] = overrides[key]
        elif "/AC/" in key:
            orders[ref] = ac[key.split("/")[-1]]
    return mapping, orders


def _trim_inner_rings(board: pcbnew.BOARD) -> None:
    """Let KiCad omit unconnected inner lands when it refills and plots."""
    mode = pcbnew.UNCONNECTED_LAYER_MODE_REMOVE_EXCEPT_START_AND_END
    for pad in board.GetPads():
        if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            pad.Padstack().SetUnconnectedLayerMode(mode)
    for via in board.GetTracks():
        if (
            isinstance(via, pcbnew.PCB_VIA)
            and via.GetViaType() == pcbnew.VIATYPE_THROUGH
        ):
            via.Padstack().SetUnconnectedLayerMode(mode)


def _stage(
    source: Path,
    target: Path,
    review: list[str],
    *,
    integrated: bool = False,
    delay: bool = False,
) -> dict[str, str]:
    shutil.copyfile(source.with_suffix(".kicad_pro"), target.with_suffix(".kicad_pro"))
    shutil.copyfile(source, target)
    review.append(
        f"Input board SHA256 {hashlib.sha256(target.read_bytes()).hexdigest()}"
    )
    board = pcbnew.LoadBoard(str(target))
    layers = board.GetEnabledLayers()
    layers.addLayer(pcbnew.F_Paste)
    layers.addLayer(pcbnew.B_Paste)
    board.SetEnabledLayers(layers)
    if integrated and delay:
        raise ValueError("Select only one population")
    if integrated or delay:
        expected, orders = integrated_parts(board, delay=delay)
    else:
        expected = json.loads(BOARD.with_name("placement-map.json").read_text())
        orders = {}
    refs_by_key = {key: ref for ref, key in expected.items()}
    shunt = refs_by_key["T6/FI1/RSH"]
    review.append(
        f"Confirm {shunt} split lands with the assembler. Check both joints on "
        "each 0603 termination, mask web, paste and one placement."
    )
    footprints = sorted(
        board.GetFootprints(), key=lambda fp: natural_key(fp.GetReference())
    )
    refs = {fp.GetReference() for fp in footprints}
    if refs != set(expected) or len(refs) != len(footprints):
        raise ValueError("Board reference set differs from CI placement map")
    fitted = {}
    for fp in footprints:
        ref = fp.GetReference()
        name = fp.GetFPIDAsString()
        if fp.IsDNP() or fp.IsExcludedFromBOM() or name.startswith("TestPoint:"):
            review.append(f"Excluded {ref} {fp.GetValue()} {name}")
        else:
            source_part = orders.get(ref) or source_for(fp.GetValue(), name)
            if source_part.tier != Tier.NONE and source_part.lcsc:
                check_paste(fp)
                fitted[ref] = source_part.lcsc
                continue
            review.append(f"Hand fit {ref} {source_part.lcsc} {name}")
        for pad in fp.Pads():
            mask = pad.GetLayerSet()
            mask.removeLayer(pcbnew.F_Paste)
            mask.removeLayer(pcbnew.B_Paste)
            pad.SetLayerSet(mask)
    _trim_inner_rings(board)
    if not pcbnew.SaveBoard(str(target), board):
        raise OSError(f"Cannot save staged board {target}")
    return fitted


def _export(board: Path, kind: str, output: Path, *args: str) -> None:
    cli = shutil.which("kicad-cli")
    if not cli:
        raise FileNotFoundError("Run in nix develop for kicad-cli")
    subprocess.run(  # noqa: S603 — KiCad from the project shell
        [cli, "pcb", "export", kind, *args, "-o", str(output), str(board)], check=True
    )


def _assembly(pos: Path, out: Path, fitted: dict[str, str], review: list[str]) -> None:
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    seen: set[str] = set()
    with pos.open(newline="") as stream, (out / "cpl.csv").open("w", newline="") as cpl:
        writer = csv.writer(cpl)
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in csv.DictReader(stream):
            ref = row["Ref"]
            if ref not in fitted:
                continue
            if ref in seen:
                raise ValueError(f"Duplicate placement {ref}")
            seen.add(ref)
            groups[row["Val"], row["Package"], fitted[ref]].append(ref)
            writer.writerow(
                [
                    ref,
                    row["PosX"] + "mm",
                    row["PosY"] + "mm",
                    row["Side"].capitalize(),
                    float(row["Rot"]) % 360,
                ]
            )
    if seen != fitted.keys() or not seen:
        raise ValueError(f"Missing fitted placements {sorted(fitted.keys() - seen)}")
    with (out / "bom.csv").open("w", newline="") as bom:
        writer = csv.writer(bom)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (value, package, code), refs in groups.items():
            writer.writerow([value, ",".join(refs), package, code])
    review.append(f"{len(seen)} placements in {len(groups)} BOM lines per board")


def _plots(board: Path, out: Path) -> None:
    plots = board.parent / "plots"
    plots.mkdir()
    _export(
        board,
        "gerbers",
        plots,
        "--layers",
        _LAYERS,
        "--no-x2",
        "--subtract-soldermask",
        "--check-zones",
    )
    _export(board, "drill", plots, "--excellon-separate-th")
    files = [p for p in plots.iterdir() if p.suffix != ".gbrjob"]
    if (
        {p.suffix for p in files} != _PLOTS | {".drl"}
        or {p.name for p in files if p.suffix == ".drl"}
        != {"ci-PTH.drl", "ci-NPTH.drl"}
        or any(not p.stat().st_size for p in files)
    ):
        raise ValueError("Incomplete Gerber/drill export")
    with ZipFile(out / "quote-only.zip", "w", ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, path.name)


def quote(
    source: Path, output: Path, *, integrated: bool = False, delay: bool = False
) -> None:
    """Publish a complete package to a new directory, leaving the input untouched."""
    if output.exists():
        raise FileExistsError(output)
    review = [
        "QUOTE ONLY. Do not fabricate. Routing and release checks outstanding.",
        "Confirm J2 orientation, mating clearance and plated shell-slot soldering.",
        "Verify placement rotations, live stock, minimum quantities and substitutions.",
    ]
    if delay:
        review.extend(
            [
                "Check U20/U21 HCS165 and all 16 series resistors.",
                "Review clamp current and discharge in docs/x035-electrical.md.",
                "Request 100 um foil and merged U128 corners.",
                "Confirm eight short plated slots. See docs/x035-dfm.md.",
            ]
        )
    with TemporaryDirectory(dir=output.parent) as staging:
        root = Path(staging)
        board = root / "ci.kicad_pcb"
        out = root / "package"
        out.mkdir()
        fitted = _stage(source, board, review, integrated=integrated, delay=delay)
        _inventory(fitted, review)
        pos = root / "positions.csv"
        _export(board, "pos", pos, "--units", "mm", "--format", "csv", "--exclude-dnp")
        _assembly(pos, out, fitted, review)
        _plots(board, out)
        review.extend(fabrication_review(board, root / "plots"))
        (out / "review.txt").write_text("\n".join(review) + "\n")
        out.rename(output)


def main() -> None:
    """Write Gerbers, drills, BOM, CPL and review notes for price estimation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--board", type=Path, default=BOARD)
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument(
        "--delay", action="store_true", help="use the protected 1 MHz X035 capture"
    )
    variant.add_argument(
        "--integrated",
        action="store_true",
        help="use the integrated X035 capture and AC order records",
    )
    args = parser.parse_args()
    quote(args.board, args.output, integrated=args.integrated, delay=args.delay)


if __name__ == "__main__":
    main()
