"""Read the power frame and damping network back from the routed fixture."""

import csv
import json
import re
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import measurement, x035_integrated_route  # noqa: E402
from design import ci_quote  # noqa: E402

type Parts = dict[str, pcbnew.FOOTPRINT]


def _legend(board: pcbnew.BOARD) -> None:
    silk = [item for item in board.GetDrawings() if item.GetLayer() == pcbnew.F_SilkS]
    labels = {item.GetText() for item in silk if isinstance(item, pcbnew.PCB_TEXT)}
    assert {"v1", "S/N", "BOOTSEL", "scratch and sniff"} <= labels
    assert "oparroy CI board" not in labels
    (name,) = [
        item
        for item in board.GetDrawings()
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetText() == "oparroy CI board"
    ]
    assert name.GetLayer() == pcbnew.F_Cu
    (opening,) = [
        item
        for item in board.GetDrawings()
        if isinstance(item, pcbnew.PCB_SHAPE)
        and item.GetLayer() == pcbnew.F_Mask
        and item.GetShape() == pcbnew.SHAPE_T_RECT
        and item.IsSolidFill()
    ]
    window = opening.GetBoundingBox()
    assert window.Contains(name.GetBoundingBox())
    (keep,) = [z for z in board.Zones() if z.GetZoneName() == "Name window"]
    assert keep.GetIsRuleArea()
    assert keep.GetDoNotAllowZoneFills()
    assert keep.IsOnLayer(pcbnew.F_Cu)
    assert keep.GetBoundingBox().Contains(window)
    assert not any(
        t.HitTest(window, False, 0)  # noqa: FBT003
        for t in board.GetTracks()
        if t.GetLayer() == pcbnew.F_Cu
    )
    assert not any(
        window.Intersects(item.GetBoundingBox())
        for item in board.GetDrawings()
        if item.GetLayer() == pcbnew.F_Paste
    )
    patch, panel = sorted(
        (
            item.GetBoundingBox()
            for item in silk
            if isinstance(item, pcbnew.PCB_SHAPE)
            and item.GetShape() == pcbnew.SHAPE_T_RECT
            and item.IsSolidFill()
        ),
        key=lambda box: box.GetWidth(),
    )
    assert panel.GetWidth() >= pcbnew.FromMM(28)
    assert panel.GetHeight() >= pcbnew.FromMM(6)
    assert patch.GetWidth() >= pcbnew.FromMM(22)
    caption = next(
        item
        for item in silk
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetText() == "scratch and sniff"
    )
    assert caption.GetPosition().y > patch.GetBottom()
    boxes = (patch, panel, window)
    assert not any(
        box.Intersects(t.GetBoundingBox())
        for t in board.GetTracks()
        if isinstance(t, pcbnew.PCB_VIA)
        for box in boxes
    )
    for fp in board.GetFootprints():
        bounds = fp.GetBoundingBox(False, False)  # noqa: FBT003
        assert not any(box.Intersects(bounds) for box in boxes), fp.GetReference()
        for graphic in fp.GraphicalItems():
            if (
                isinstance(graphic, pcbnew.PCB_SHAPE)
                and graphic.GetLayer() == pcbnew.F_SilkS
            ):
                assert graphic.GetWidth() >= pcbnew.FromMM(0.15), fp.GetReference()


def _front(board: pcbnew.BOARD, mapping: dict[str, str]) -> Parts:
    parts = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        assert fp.GetLayer() == pcbnew.F_Cu, ref
        parts[mapping[ref]] = fp
    assert len(parts) == len(mapping)
    return parts


def _pins(part: pcbnew.FOOTPRINT, value: str) -> dict[int, str]:
    assert not part.IsDNP(), part.GetReference()
    assert part.GetValue() == value, part.GetReference()
    return {
        int(p.GetNumber()): p.GetNetname()
        for p in part.Pads()
        if p.GetNumber().isdigit()
    }


def _damping(parts: Parts) -> None:
    """Check both series chains through to all 13 receivers."""
    arms = (
        ("AUX0", "AUX2", "T0", "T7"),
        ("T1",),
        ("AUX1", "OBS0", "T2", "T3"),
        ("OBS1", "T4", "T5", "T6"),
    )
    sup = _pins(parts["SUP/U1"], "RP2040")
    for net, pin, offset, shift, observe in (
        ("srclk", 29, 0, 11, 2),
        ("commit", 32, 5, 12, 1),
    ):
        assert sup[pin] == f"{net}_src"
        assert _pins(parts[f"Y{offset}"], "33") == {1: sup[pin], 2: net}
        for i, group in enumerate(arms, 1):
            arm = f"{net}_{i}"
            assert _pins(parts[f"Y{offset + i}"], "68") == {1: net, 2: arm}
            for name in group:
                stage = parts[f"PLANE/{name}/U1"]
                if name.startswith("OBS"):
                    assert _pins(stage, "74HC165")[observe] == arm
                else:
                    assert _pins(stage, "74HC595")[shift] == arm


def _controls(parts: Parts) -> list[str]:
    """Follow the fitted 595s from the RP2040 serial output to the 165s."""
    sup = _pins(parts["SUP/U1"], "RP2040")
    assert sup[34] == "oe_n"
    assert _pins(parts["PLANE/R_OE"], "1k") == {1: sup[34], 2: "3V3"}
    wire = sup[30]
    stages = [
        _pins(fp, "74HC595") for fp in parts.values() if fp.GetValue() == "74HC595"
    ]
    outputs = []
    while stages:
        (stage,) = [pins for pins in stages if pins[14] == wire]
        stages.remove(stage)
        assert stage[13] == sup[34]
        assert stage[10] == "3V3"
        outputs.extend(stage[p] for p in (15, 1, 2, 3, 4, 5, 6, 7))
        wire = stage[9]
    assert len(outputs) == len(set(outputs)) == 88  # noqa: PLR2004
    assert wire == _pins(parts["PLANE/OBS1/U1"], "74HC165")[10]
    return outputs


def _masks(parts: Parts, indices: list[int]) -> None:
    """Drive power bits only. With OE high, use the physical bias on each ON pin."""
    outputs = _controls(parts)
    switches = {}
    for i in range(8):
        enable = f"T{i}/POWER_ON"
        load = f"T{i}/F8_sns" if i == 6 else f"T{i}/3V3N"  # noqa: PLR2004
        assert _pins(parts[f"Xswitch{i}"], "TPS22919DCKR") == {
            1: "3V3",
            2: "GND",
            3: enable,
            4: "",
            5: load,
            6: load,
        }
        assert _pins(parts[f"Xcin{i}"], "1u") == {1: "3V3", 2: "GND"}
        bias = _pins(parts[f"XidlePower{i}"], "10k")
        assert bias[1] == enable
        switches[enable] = {"GND": False, "3V3": True}[bias[2]]
    assert _pins(parts["T6/FI1/RSH"], "R082") == {1: "T6/F8_sns", 2: "T6/3V3N"}
    for mask in range(256):
        frame = [False] * 104
        for i, bit in enumerate(indices):
            frame[bit] = bool(mask & (1 << i))
        latch = dict(zip(outputs, frame[::-1][: len(outputs)], strict=True))
        for disabled in (False, True):
            enabled = {
                net
                for net, idle in switches.items()
                if (idle if disabled else latch[net])
            }
            expected = {f"T{i}/POWER_ON" for i in range(8) if mask & (1 << i)}
            assert enabled == (set() if disabled else expected), (mask, disabled)


def _cut_paths(parts: Parts, tx: str) -> None:
    """Bind the five override hazards and the always-selected UART to copper."""
    sup = _pins(parts["SUP/U1"], "RP2040")
    outputs = _controls(parts)
    for i, gpio in ((0, None), (1, 17), (3, 18), (5, 27), (7, 28)):
        tile = f"T{i}"
        core = _pins(parts[f"{tile}/CORE/U1"], "CH32X035G8R6")
        assert core[6] == f"{tile}/3V3N"
        path = f"{tile}/FI1/"
        if gpio is None:
            gate, pull = "T0/WD_DEFEAT", "WD_DEFEAT"
            mux = _pins(parts[path + "SWWD"], "74LVC1G3157")
            assert mux[4] == core[22] == "T0/sel"
            assert mux[3] == ""
            assert _pins(parts[path + "RWD"], "470") == {1: mux[1], 2: core[6]}
        else:
            gate, pull = f"{tile}/POT_SEL", f"POT_SEL{i}"
            mux = _pins(parts[path + "SWPOT"], "74LVC1G3157")
            assert _pins(parts[path + "RPF"], "10k") == {1: sup[gpio], 2: mux[1]}
            assert _pins(parts[path + "CPF"], "100n") == {1: mux[1], 2: "GND"}
            assert _pins(parts[f"{tile}/RSP"], "1k") == {1: mux[4], 2: core[10]}
            assert mux[3] == f"{tile}/pot_w#a"
        assert (mux[2], mux[5], mux[6]) == ("GND", "3V3", gate)
        assert _pins(parts[f"PLANE/R_{pull}"], "47k") == {1: gate, 2: "GND"}
        bit = 103 - outputs.index(gate)
        name = gate.lower().replace("/", "_")
        assert f"unsigned {name} = {bit}U;" in tx

    wire = sup[16]
    for index, level in ((1, 2), (2, 1), (4, 0)):
        mux = _pins(parts[f"DBG/SW{index}"], "74LVC1G3157")
        address = f"swio_a{level}"
        assert address in outputs
        assert (mux[4], mux[5], mux[6]) == (wire, "3V3", address)
        assert _pins(parts[f"PLANE/R_SWIO_A{level}"], "47k") == {1: address, 2: "GND"}
        wire = mux[3]
    assert wire == _pins(parts["T0/CORE/U1"], "CH32X035G8R6")[25]


def check_population(path: Path) -> None:
    """Validate a saved board with its adjacent placement map and header."""
    folder = path.parent
    board = pcbnew.LoadBoard(str(path))
    mapping = json.loads((folder / "placement-map.json").read_text())
    _legend(board)
    parts = _front(board, mapping)
    _damping(parts)
    refs = {key: ref for ref, key in mapping.items()}
    assert not measurement.measurement_issues(board, refs)
    # Disconnect the force leg in memory. The pickup can still be intact.
    out = parts["Xswitch6"].FindPadByNumber("5").GetPosition()
    (trace,) = (
        t
        for t in board.GetTracks()
        if out in (t.GetStart(), t.GetEnd()) and t.GetStart().y == t.GetEnd().y
    )
    # RemoveNative avoids Remove's thisown=1 capsule drain:
    # https://github.com/swig/swig/issues/3600
    board.RemoveNative(trace)
    assert any(
        f"force land does not reach {refs['Xswitch6']}.5" in issue
        for issue in measurement.measurement_issues(board, refs)
    )
    header = (folder / "x035_scan.hpp").read_text()
    assert "unsigned clocks = 104U;" in header
    tx = header.split("namespace tx {")[1].split("}")[0]
    assert not re.search(r"\bt\d_pwr\b", tx)
    indices = [
        int(re.findall(rf"unsigned t{i}_power_on = (\d+)U;", tx)[0]) for i in range(8)
    ]
    _cut_paths(parts, tx)
    with pytest.raises(AssertionError):
        _cut_paths(parts, tx.replace("t0_wd_defeat", "other"))
    feed = parts["T0/FI1/RWD"].FindPadByNumber("2")
    feed.SetNet(board.FindNet("3V3"))
    with pytest.raises(AssertionError):
        _cut_paths(parts, tx)
    feed.SetNet(board.FindNet("T0/3V3N"))
    uart = parts["DBG/SW1"].FindPadByNumber("3")
    saved = uart.GetNet()
    uart.SetNet(board.FindNet("GND"))
    with pytest.raises(AssertionError):
        _cut_paths(parts, tx)
    uart.SetNet(saved)
    _masks(parts, indices)
    with pytest.raises(AssertionError):
        _masks(parts, indices[::-1])
    bias = parts["XidlePower0"]
    bias.FindPadByNumber("2").SetNet(board.FindNet("3V3"))
    with pytest.raises(AssertionError):
        _masks(parts, indices)
    parts["Y9"].SetDNP(True)  # noqa: FBT003
    with pytest.raises(AssertionError):
        _damping(parts)
    parts["Y9"].SetDNP(False)  # noqa: FBT003
    parts["Y9"].SetLayer(pcbnew.B_Cu)
    with pytest.raises(AssertionError):
        _front(board, mapping)


def _check_quote(out: Path) -> None:
    with (out / "bom.csv").open() as stream:
        orders = {
            ref: row["LCSC Part #"]
            for row in csv.DictReader(stream)
            for ref in row["Designator"].split(",")
        }
    # Equal markings and packages, distinct order records.
    assert orders["D5"] == "C7420333"
    assert orders["D23"] == "C369929"
    assert orders["R267"] == "C56322953"
    assert orders["J2"] == "C2894897"
    assert not any(ref.startswith("RV") for ref in orders)
    assert orders["U135"] == "C2149796"
    with (out / "cpl.csv").open() as stream:
        positions = list(csv.DictReader(stream))
    assert sorted(orders) == sorted(row["Designator"] for row in positions)
    assert all(row["Layer"] == "Top" for row in positions)
    with ZipFile(out / "quote-only.zip") as archive:
        assert b"G36*\nX165500000Y-87800000D02*" in archive.read("ci-F_Mask.gts")
        assert b"G36*\nX175500000Y-105500000D02*" in archive.read("ci-F_Silkscreen.gto")
        for name in ("ci-F_Cu.gtl", "ci-F_Mask.gts", "ci-F_Paste.gtp"):
            plot = archive.read(name)
            for x in (80175000, 81825000):
                for y in (145725000, 146275000):
                    assert f"X{x}Y-{y}D03*".encode() in plot
    review = (out / "review.txt").read_text()
    assert "R267 4 x 0.350 by 0.800 mm" in review
    assert "U39 56 x 0.200 by 0.875 mm" in review


@pytest.mark.heavy
def test_integrated(tmp_path: Path) -> None:
    path = x035_integrated_route.generate(tmp_path)
    check_population(path)
    cli = shutil.which("kicad-cli")
    assert cli
    report = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603
        [cli, "pcb", "drc", "--format", "json", "-o", str(report), str(path)],
        check=True,
    )
    result = json.loads(report.read_text())
    assert not result["violations"]
    assert not result["unconnected_items"]
    out = tmp_path / "quote"
    ci_quote.quote(path, out, integrated=True)
    _check_quote(out)
    # Reject a package with a substituted TVS value before export.
    board = pcbnew.LoadBoard(str(path))
    board.FindFootprintByReference("D1").SetValue("BAT54S")
    with pytest.raises(ValueError, match="D1 differs from SUP/AC/D1"):
        ci_quote.integrated_parts(board)
