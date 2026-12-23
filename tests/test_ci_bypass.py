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
    assert any(i.startswith("U11.8 lacks") for i in report["issues"])
    assert report["pins"]["U11.16"]["escapes"]["U11.8"] is None
