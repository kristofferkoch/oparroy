"""Reject a short route to the clear strap and evidence from absent fills."""

import hashlib
import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import bypass  # noqa: E402
from oparroy.dsl import LayoutRules, decoupling_metrics, parse_board  # noqa: E402

_ROOT = Path(__file__).parents[1] / "boards/ci"
_MAP = _ROOT / "placement-map.json"


def test_strap_cannot_substitute_for_vcc() -> None:
    parts = bypass.packages(json.loads(_MAP.read_text()))
    control = next(p for p in parts if p.ref == "U14")
    observe = next(p for p in parts if p.ref == "U11")
    assert observe.rule is not None
    assert (observe.rule.target_pin, observe.ground) == ("16", "8")
    rule = control.rule
    assert rule is not None
    board = parse_board(
        """(kicad_pcb (layers (0 "F.Cu" signal)) (net 1 "3V3")
          (footprint "Lib:U" (layer "F.Cu") (at 0 0)
            (property "Reference" "U14" (at 0 0) (layer "F.SilkS"))
            (pad "10" smd rect (at 1 0) (size 1 1) (layers "F.Cu") (net "3V3"))
            (pad "16" smd rect (at 4 0) (size 1 1) (layers "F.Cu") (net "3V3")))
          (footprint "Lib:C" (layer "F.Cu") (at 0 0)
            (property "Reference" "C7" (at 0 0) (layer "F.SilkS"))
            (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "3V3")))
          (segment (start 0 0) (end 1 0) (width 0.5) (layer "F.Cu") (net 1)))"""
    )
    generic = replace(rule, target_pin=None)
    metrics = decoupling_metrics(board, LayoutRules(decoupling=(generic, rule)))
    assert metrics[generic].supply is not None
    assert metrics[rule].supply is None
    assert metrics[rule].distance_mm == pytest.approx(4)


@pytest.mark.heavy
def test_review_requires_real_fill_and_assigned_capacitor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    board = pcbnew.LoadBoard(str(_ROOT / "oparroy-ci.kicad_pcb"))
    board.FindFootprintByReference("C4").SetDNP(True)  # noqa: FBT003 — pcbnew API
    for zone in board.Zones():
        zone.UnFill()
    path = tmp_path / "unfilled.kicad_pcb"
    assert pcbnew.SaveBoard(str(path), board, aSkipSettings=True)
    shutil.copy(_MAP, tmp_path)
    parts = bypass.packages(json.loads(_MAP.read_text()))
    # Also simulate removal after the flash receives a dedicated bypass.
    monkeypatch.setattr(
        bypass,
        "packages",
        lambda _: [replace(p, rule=None) if p.ref == "U29" else p for p in parts],
    )
    monkeypatch.setattr(sys, "argv", ["bypass", str(path)])
    before = path.read_bytes()
    assert bypass.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert path.read_bytes() == before
    assert report["board_sha256"] == hashlib.sha256(before).hexdigest()
    assert "U29.8 has no assigned bypass" in report["issues"]
    assert "C4 requires fitted 100n" in report["issues"]
    assert bool(report["oscillator"]["intrusions"]) == (
        "signal copper enters the oscillator review area" in report["issues"]
    )
    assert any(i.startswith("U11.8 lacks") for i in report["issues"])
    assert report["pins"]["U11.16"]["escapes"]["U11.8"] is None


def test_oscillator_crossing_and_via_rim() -> None:
    board = pcbnew.LoadBoard(str(_ROOT / "oparroy-ci.kicad_pcb"))
    mapping = json.loads(_MAP.read_text())
    original = bypass.oscillator_screen(board, mapping)["intrusions"]
    board.Add(pcbnew.NETINFO_ITEM(board, "probe"))
    trace = pcbnew.PCB_TRACK(board)
    trace.SetNet(board.FindNet("probe"))
    trace.SetWidth(pcbnew.FromMM(0.2))
    trace.SetLayer(pcbnew.B_Cu)
    trace.SetStart(pcbnew.VECTOR2I_MM(30, 50))
    trace.SetEnd(pcbnew.VECTOR2I_MM(45, 50))
    board.Add(trace)
    via = pcbnew.PCB_VIA(board)
    via.SetNet(board.FindNet("probe"))
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetPosition(pcbnew.VECTOR2I_MM(36.1034, 47.546))
    board.Add(via)
    outside = pcbnew.PCB_TRACK(board)
    outside.SetNet(board.FindNet("probe"))
    outside.SetWidth(pcbnew.FromMM(0.2))
    outside.SetLayer(pcbnew.F_Cu)
    outside.SetStart(pcbnew.VECTOR2I_MM(30, 44))
    outside.SetEnd(pcbnew.VECTOR2I_MM(45, 44))
    board.Add(outside)
    report = bypass.oscillator_screen(board, mapping)
    hits = report["intrusions"]
    assert isinstance(hits, list)
    assert isinstance(original, list)
    assert sorted((r["net"], r["layer"]) for r in hits if r not in original) == [
        ("probe", "B.Cu"),
        ("probe", "via"),
    ]
    probe = {r["layer"]: r for r in hits if r["net"] == "probe"}
    assert probe["B.Cu"]["projected_clearance_mm"] == 0
    # The probe centre lies just outside the expanded crystal box.
    # Its rim is 48.05 - 47.546 - 0.3 mm from the unexpanded group.
    assert probe["via"]["nearest_group_or_trace"] == "SUP/X1"
    assert probe["via"]["projected_clearance_mm"] == pytest.approx(0.204)


def test_oscillator_requires_load_network() -> None:
    board = pcbnew.LoadBoard(str(_ROOT / "oparroy-ci.kicad_pcb"))
    mapping = json.loads(_MAP.read_text())
    board.FindFootprintByReference("C16").SetDNP(True)  # noqa: FBT003
    with pytest.raises(ValueError, match="requires fitted SUP/C2"):
        bypass.oscillator_screen(board, mapping)


def test_oscillator_shield_requires_full_width_ground(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    board = pcbnew.LoadBoard(str(_ROOT / "oparroy-ci.kicad_pcb"))
    mapping = json.loads(_MAP.read_text())
    board.Add(pcbnew.NETINFO_ITEM(board, "shield_probe"))
    trace = pcbnew.PCB_TRACK(board)
    trace.SetNet(board.FindNet("shield_probe"))
    trace.SetWidth(pcbnew.FromMM(0.2))
    trace.SetLayer(pcbnew.B_Cu)
    trace.SetStart(pcbnew.VECTOR2I_MM(30, 50))
    trace.SetEnd(pcbnew.VECTOR2I_MM(45, 50))
    board.Add(trace)

    def rectangle(x: float, y: float, w: float, h: float) -> pcbnew.SHAPE_POLY_SET:
        poly = pcbnew.SHAPE_POLY_SET()
        poly.NewOutline()
        for u, v in ((x, y), (x + w, y), (x + w, y + h), (x, y + h)):
            poly.Append(pcbnew.FromMM(u), pcbnew.FromMM(v))
        return poly

    ground = rectangle(28, 40, 20, 20)

    def plane(_board: pcbnew.BOARD, layer: int, net: str) -> pcbnew.SHAPE_POLY_SET:
        assert (layer, net) == (pcbnew.In1_Cu, "GND")
        return ground

    monkeypatch.setattr(bypass, "_plane", plane)

    def check(*, shielded: bool) -> None:
        report = bypass.oscillator_screen(board, mapping)
        for group in ("intrusions", "shielded"):
            rows = report[group]
            assert isinstance(rows, list)
            assert any(row["net"] == "shield_probe" for row in rows) == (
                (group == "shielded") == shielded
            )

    check(shielded=True)
    trace.SetLayer(pcbnew.F_Cu)
    check(shielded=False)
    trace.SetLayer(pcbnew.B_Cu)
    # A slot touches only the edge of the trace. Its centreline remains covered.
    ground.BooleanSubtract(rectangle(37, 50.06, 0.2, 1))
    check(shielded=False)
    ground = pcbnew.SHAPE_POLY_SET()
    check(shielded=False)


def test_ac_buffers_use_their_own_rails() -> None:
    units = ("SUP", *(f"T{i}" for i in range(8)))
    refs = {
        f"{u}/AC/{part}{i}": f"{part}{2 * index + i}"
        for index, u in enumerate(units)
        for part in "UC"
        for i in (1, 2)
    }
    parts = bypass._buffers(refs)  # noqa: SLF001
    assert len(parts) == 2 * len(units)
    for index, part in enumerate(parts):
        assert part.rule
        assert part.rule.supply_net == (
            "3V3" if units[index // 2] == "SUP" else f"{units[index // 2]}/3V3N"
        )
        assert part.rule.target_pin == "5"
        assert part.rule.capacitor == f"C{index + 1}"
        assert part.rule.max_supply_vias == 0

    refs.update(
        Zd_guard="R1", Zd_buf0="U19", Zd_buf1="U20", Zd_bypass0="C21", Zd_bypass1="C22"
    )
    delayed = bypass._buffers(refs)  # noqa: SLF001
    assert delayed[: len(parts)] == parts
    assert [
        (part.ref, part.supply, part.ground, part.rule.capacitor, part.rule.supply_net)
        for part in delayed[len(parts) :]
        if part.rule
    ] == [("U19", "5", "2", "C21", "3V3"), ("U20", "5", "2", "C22", "3V3")]
    del refs["Zd_bypass1"]
    with pytest.raises(KeyError, match="Zd_bypass1"):
        bypass._buffers(refs)  # noqa: SLF001


def test_saved_plane_must_cover_address_return_width() -> None:
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    fill = pcbnew.SHAPE_POLY_SET()
    fill.NewOutline()
    mm = pcbnew.FromMM
    for x, y in ((0, 0), (5, 0), (5, 1), (0, 1)):
        fill.Append(mm(x), mm(y))

    def check(y: float) -> float:
        return bypass.address_bypass._corridor(  # noqa: SLF001
            board, fill, pcbnew.In1_Cu, [(mm(1), mm(y)), (mm(4), mm(y))]
        )

    assert check(0.5) == pytest.approx(3)
    # The centerline remains on ground when one edge leaves it.
    with pytest.raises(ValueError, match="plane gap"):
        check(0.9)
