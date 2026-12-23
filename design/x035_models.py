"""Make the X035 CI assembly portable when the PCB is copied on its own."""

import base64
import hashlib
import os
import re
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

_LOCAL = Path(__file__).resolve().parents[1] / "boards/ci/models"
# scripts/ci-models builds these in the stock footprints' local coordinates.
_ASSEMBLIES = {
    "HC-TYPE-C-16P-01A": "HC-TYPE-C-16P-01A",
    "SW_Push_1P1T_XKB_TS-1187A": "TS-1187A-B-A-B",
    "Buzzer_Murata_PKLCS1212E": "PKLCS1212E4001-R1",
    "Potentiometer_Alps_RK09K_Single_Vertical": "RK09K1130A6S",
}


def _source(link: str) -> Path:
    stem = Path(link).stem
    if stem in _ASSEMBLIES:
        return _LOCAL / (_ASSEMBLIES[stem] + ".stpZ")
    path = Path(link).relative_to("${KICAD10_3DMODEL_DIR}")
    # The library calls the matching 28-lead body SSOP, the footprint QSOP.
    if stem == "QSOP-28_3.9x9.9mm_P0.635mm":
        path = path.with_name("SSOP-28_3.9x9.9mm_P0.635mm.stpZ")
    return Path(os.environ["OPARROY_KICAD_MODEL_DIR"]) / path


def _record(source: Path) -> str:
    with ZipFile(source) as archive:
        step = archive.read(source.with_suffix(".step").name)
    # KiCad reads a zstd frame in a base64 block and accepts SHA-256 on
    # import. pcbnew converts the checksum to its native format on save.
    data = base64.encodebytes(zstd.compress(step)).decode("ascii").strip()
    checksum = hashlib.sha256(step).hexdigest()
    return (
        f'(file (name "{source.stem}.step") (type model)\n'
        f'(data |{data}|) (checksum "{checksum}"))'
    )


def embed_models(path: Path) -> None:
    """Attach one copy per STEP file to a freshly emitted pcbnew board."""
    # pcbnew's Python bindings expose no embedded-file writer. Preserve
    # transforms, group membership and all electrical data verbatim.
    files: dict[str, Path] = {}

    def reference(match: re.Match[str]) -> str:
        source = _source(match[1])
        name = source.with_suffix(".step").name
        if files.setdefault(name, source) != source:
            raise ValueError(f"ambiguous embedded model {name}")
        return f'(model "kicad-embed://{name}"'

    text = re.sub(r'\(model "([^"]+)"', reference, path.read_text())
    body, end, tail = text.rpartition(")")
    if not files or not end or tail.strip() or "(embedded_files" in body:
        raise ValueError("expected a fresh CI board with external models")
    records = "\n".join(_record(source) for source in files.values())
    path.write_text(f"{body}(embedded_files\n{records}\n)\n)\n")
