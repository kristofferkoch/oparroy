"""Review scan and flash bypass pins and oscillator clearance on a filled CI board."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import pcbnew

from boards.ci import address_bypass
from boards.ci.copper import _plane
from boards.ci.return_path import _mm
from design.ci_layout import ci_rules
from oparroy.dsl import (
    Board,
    DecouplingRule,
    LayoutRules,
    Point,
    check_layout,
    decoupling_metrics,
    parse_board,
)
from oparroy.dsl.layout_check import CopperPath, DecouplingMetrics, via_escapes

type Pin = tuple[str, str]
type Escape = tuple[Point, CopperPath] | None


@dataclass(frozen=True)
class Package:
    """Physical IC pins and their assigned capacitor, if present."""

    ref: str
    value: str
    supply: str
    ground: str
    rule: DecouplingRule | None


def packages(mapping: dict[str, str]) -> list[Package]:
    """Constrain every stage to VCC. Ignore power straps on logic inputs."""
    refs = {path: ref for ref, path in mapping.items()}
    if len(refs) != len(mapping):
        raise ValueError("ambiguous placement map")
    if "T0/CORE/U1" in refs:
        # X035 uses a different tile hierarchy and assigns the flash bypass.
        rules = {
            refs[path]: DecouplingRule(
                f"{cap} local bypass",
                refs[cap],
                refs[path],
                "3V3",
                max_distance_mm=5.5,
                max_supply_length_mm=5.5,
                max_supply_squares=11,
                max_supply_vias=0,
            )
            for path, cap in [
                (key, key.removesuffix("U1") + "C1")
                for key in refs
                if key.startswith("PLANE/") and key.endswith("/U1")
            ]
            + [("SUP/U2", "ViaC28")]
        }
    else:
        rules = {rule.target: rule for rule in ci_rules(mapping).decoupling}
    result = []
    observe = "SN74HCS165DR" if "Zobs0_3" in refs else "74HC165"
    control = "74HC594" if "Zguard" in refs else "74HC595"
    for path, ref in sorted(refs.items()):
        if path.startswith("PLANE/") and path.endswith("/U1"):
            value = observe if path.startswith("PLANE/OBS") else control
            rule = replace(rules[ref], target_pin="16")
            result.append(Package(ref, value, "16", "8", rule))
    flash = refs["SUP/U2"]
    rule = rules.get(flash)
    result.append(
        Package(
            flash,
            "W25Q16JVSSIQ",
            "8",
            "4",
            replace(rule, target_pin="8") if rule else None,
        )
    )
    if "SUP/RP1" in refs:
        result.extend(_buffers(refs))
    return result


def _buffers(refs: dict[str, str]) -> list[Package]:
    """Bind both physical supplies per interface, including the switched rails."""
    pairs = [
        (
            f"{unit}/AC/U{i}",
            f"{unit}/AC/C{i}",
            "3V3" if unit == "SUP" else f"{unit}/3V3N",
        )
        for unit in ("SUP", *(f"T{i}" for i in range(8)))
        for i in (1, 2)
    ]
    if "Zd_guard" in refs:
        pairs.extend((f"Zd_buf{i}", f"Zd_bypass{i}", "3V3") for i in range(2))
    parts = []
    for key, cap, rail in pairs:
        rule = DecouplingRule(
            f"{key} local bypass",
            refs[cap],
            refs[key],
            rail,
            target_pin="5",
            max_supply_vias=0,
        )
        parts.append(Package(refs[key], "74LVC2G17GW,125", "5", "2", rule))
    return parts


def pin_escapes(
    board: Board, loaded: pcbnew.BOARD, parts: list[Package]
) -> dict[Pin, Escape]:
    """Identify explicit escapes to the two continuous filled reference planes."""
    pins: dict[str, list[Pin]] = {"3V3": [], "GND": []}
    for part in parts:
        # Switched rails have explicit supply paths and no shared 3V3 plane.
        shared = not part.rule or part.rule.supply_net == "3V3"
        if shared:
            pins["3V3"].append((part.ref, part.supply))
        pins["GND"].append((part.ref, part.ground))
        if part.rule:
            if shared:
                pins["3V3"].append((part.rule.capacitor, "1"))
            pins["GND"].append((part.rule.capacitor, "2"))
    paths = {}
    for net, layer in (("3V3", pcbnew.In2_Cu), ("GND", pcbnew.In1_Cu)):
        fill = _plane(loaded, layer, net)
        contacts = {
            via.at
            for via in board.vias
            if fill.OutlineCount() == 1
            and via.net == net
            and fill.Contains(pcbnew.VECTOR2I_MM(via.at.x, via.at.y))
        }
        paths.update(
            via_escapes(board, net, pins[net], loaded.GetLayerName(layer), contacts)
        )
    return paths


@dataclass(frozen=True)
class Coverage:
    """Lengths in mm. The ground gap is a lower bound between via centers."""

    capacitor: str | None
    explicit: DecouplingMetrics | None
    escapes: dict[str, Escape]
    ground_gap_mm: float | None


def _coverage(
    part: Package,
    paths: dict[Pin, Escape],
    metrics: dict[DecouplingRule, DecouplingMetrics],
) -> Coverage:
    ic = paths[part.ref, part.ground]
    pins = [(part.ref, part.ground)]
    if not part.rule or part.rule.supply_net == "3V3":
        pins.append((part.ref, part.supply))
    rule = part.rule
    gap = None
    if rule:
        pins.append((rule.capacitor, "2"))
        if rule.supply_net == "3V3":
            pins.append((rule.capacitor, "1"))
        cap = paths[rule.capacitor, "2"]
        if cap and ic:
            gap = cap[0].distance(ic[0])
    return Coverage(
        rule.capacitor if rule else None,
        metrics[rule] if rule else None,
        {f"{ref}.{pin}": paths[ref, pin] for ref, pin in pins},
        gap,
    )


_OSC_PADS = {
    "SUP/X1": {"1": "SUP/xin", "2": "GND", "3": "SUP/xosc", "4": "GND"},
    "SUP/C2": {"1": "SUP/xin", "2": "GND"},
    "SUP/C3": {"1": "SUP/xosc", "2": "GND"},
    "SUP/R5": {"1": "SUP/xout", "2": "SUP/xosc"},
    "SUP/U1": {"20": "SUP/xin", "21": "SUP/xout"},
}
_OSC_NETS = {"SUP/xin", "SUP/xosc", "SUP/xout"}
_OSC_MARGIN_MM = 0.5
_CI_LAYERS = 4
_OSC_EXEMPT = _OSC_NETS | {"GND", "3V3", "SUP/dvdd"}


def _oscillator_boxes(
    board: pcbnew.BOARD, mapping: dict[str, str]
) -> list[pcbnew.BOX2I]:
    """Bound the crystal, load network, RP2040 oscillator pins and routes."""
    refs = {path: ref for ref, path in mapping.items()}
    boxes = []
    for path, expected in _OSC_PADS.items():
        part = board.FindFootprintByReference(refs.get(path, ""))
        if not part or part.IsDNP():
            raise ValueError(f"oscillator requires fitted {path}")
        pads = []
        for pin, net in expected.items():
            pad = part.FindPadByNumber(pin)
            if not pad or pad.GetNetname() != net:
                raise ValueError(f"oscillator requires {path}.{pin} on {net}")
            pads.append(pad.GetBoundingBox())
        for other in pads[1:]:
            pads[0].Merge(other)
        boxes.append(pads[0])
    return boxes


def _oscillator_area(board: pcbnew.BOARD, boxes: list[pcbnew.BOX2I]) -> pcbnew.BOX2I:
    area = pcbnew.BOX2I(boxes[0].GetOrigin(), boxes[0].GetSize())
    for box in boxes[1:]:
        area.Merge(box)
    for track in board.GetTracks():
        if track.GetNetname() in _OSC_NETS:
            area.Merge(track.GetBoundingBox())
    area.Inflate(pcbnew.FromMM(_OSC_MARGIN_MM))
    return area


def _nearby_pads(
    board: pcbnew.BOARD,
    area: pcbnew.BOX2I,
    boxes: list[pcbnew.BOX2I],
    routes: list[pcbnew.SHAPE],
) -> list[str]:
    """Include isolated and unconnected lands even when no trace enters the gap."""
    margin = pcbnew.FromMM(_OSC_MARGIN_MM)
    hits = []
    for pad in board.GetPads():
        if (
            pad.GetNetname() in _OSC_EXEMPT
            or pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            or not pad.GetBoundingBox().Intersects(area)
        ):
            continue
        if any(pad.HitTest(box, False) for box in boxes) or any(  # noqa: FBT003
            route.Collide(pad.GetEffectiveShape(pad.GetLayer()), margin)
            for route in routes
        ):
            hits.append(f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}")
    return sorted(hits)


def _shield(board: pcbnew.BOARD, area: pcbnew.BOX2I) -> pcbnew.SHAPE_POLY_SET | None:
    """Use a single saved In1 ground island only for a front-only oscillator."""
    if board.GetCopperLayerCount() != _CI_LAYERS or any(
        isinstance(item, pcbnew.PCB_VIA)
        or not item.IsOnLayer(pcbnew.F_Cu)
        or item.IsOnLayer(pcbnew.B_Cu)
        for items in (board.GetTracks(), board.GetPads())
        for item in items
        if item.GetNetname() in _OSC_NETS
    ):
        return None
    ground = _plane(board, pcbnew.In1_Cu, "GND")
    if ground.OutlineCount() != 1:
        return None
    gaps = pcbnew.SHAPE_POLY_SET()
    gaps.NewOutline()
    for x, y in (
        (area.GetLeft(), area.GetTop()),
        (area.GetRight(), area.GetTop()),
        (area.GetRight(), area.GetBottom()),
        (area.GetLeft(), area.GetBottom()),
    ):
        gaps.Append(x, y)
    gaps.BooleanSubtract(ground)
    return gaps


def _covered(track: pcbnew.PCB_TRACK, gaps: pcbnew.SHAPE_POLY_SET | None) -> bool:
    """Test the full rear trace width inside the window, including end caps."""
    if (
        gaps is None
        or isinstance(track, pcbnew.PCB_VIA)
        or track.GetLayer() != pcbnew.B_Cu
    ):
        return False
    copper = pcbnew.SHAPE_POLY_SET()
    track.TransformShapeToPolygon(
        copper, pcbnew.B_Cu, 0, pcbnew.FromMM(0.001), pcbnew.ERROR_OUTSIDE
    )
    if not copper.OutlineCount():
        return False
    copper.BooleanIntersection(gaps)
    return not copper.OutlineCount()


def oscillator_screen(
    board: pcbnew.BOARD, mapping: dict[str, str]
) -> dict[str, object]:
    """Flag other signals in the oscillator's projected rectangle on any layer."""
    boxes = _oscillator_boxes(board, mapping)
    area = _oscillator_area(board, boxes)
    margin = pcbnew.FromMM(_OSC_MARGIN_MM)
    # Report edge separation to the unexpanded groups. The existing local
    # test uses square corners on the expanded boxes and remains independent.
    targets = [
        (name, pcbnew.SHAPE_RECT(box))
        for name, box in zip(_OSC_PADS, boxes, strict=True)
    ]
    for box in boxes:
        box.Inflate(margin)
    traces = [
        (t.GetNetname(), t.GetEffectiveShape())
        for t in board.GetTracks()
        if t.GetNetname() in _OSC_NETS
    ]
    routes = [shape for _, shape in traces]
    targets.extend(traces)
    hits = []
    shielded = []
    gaps = _shield(board, area)
    for track in board.GetTracks():
        if track.GetNetname() in _OSC_EXEMPT:
            continue
        if track.HitTest(area, False):  # noqa: FBT003 — include partial overlaps
            via = isinstance(track, pcbnew.PCB_VIA)
            copper = track.GetEffectiveShape()
            clearance, nearest = min(
                (shape.GetClearance(copper), name) for name, shape in targets
            )
            close = any(track.HitTest(box, False) for box in boxes) or any(  # noqa: FBT003
                shape.Collide(copper, margin) for shape in routes
            )
            bucket = shielded if _covered(track, gaps) else hits
            bucket.append(
                {
                    "net": track.GetNetname(),
                    "near_pad_group_or_trace": close,
                    "projected_clearance_mm": pcbnew.ToMM(clearance),
                    "nearest_group_or_trace": nearest,
                    "layer": "via" if via else board.GetLayerName(track.GetLayer()),
                    "start_mm": _mm(track.GetStart()),
                    "end_mm": _mm(track.GetEnd()),
                }
            )
    return {
        "min_mm": _mm(area.GetOrigin()),
        "max_mm": _mm(area.GetEnd()),
        "margin_mm": _OSC_MARGIN_MM,
        "intrusions": hits,
        "shielded": shielded,
        "nearby_pads": _nearby_pads(board, area, boxes, routes),
    }


def _check_oscillator(
    loaded: pcbnew.BOARD, mapping: dict[str, str], issues: list[str]
) -> dict[str, object]:
    try:
        oscillator = oscillator_screen(loaded, mapping)
    except ValueError as exc:
        oscillator = {"status": "not checked"}
        issues.append(str(exc))
    else:
        if oscillator["nearby_pads"]:
            issues.append("signal pad near oscillator pads or traces")
        if oscillator["intrusions"]:
            issues.append("signal copper enters the oscillator review area")
    return oscillator


def review(source: Path) -> dict[str, object]:
    """Measure the PCB as saved, without triggering a refill or changing it."""
    raw = source.read_bytes()
    mapping = json.loads(source.with_name("placement-map.json").read_text())
    parts = packages(mapping)
    board = parse_board(raw.decode())
    loaded = pcbnew.LoadBoard(str(source))
    rules = LayoutRules(decoupling=tuple(p.rule for p in parts if p.rule))
    metrics = decoupling_metrics(board, rules)
    paths = pin_escapes(board, loaded, parts)
    issues = [issue.message for issue in check_layout(board, rules)]
    rows = {}
    for part in parts:
        row = _coverage(part, paths, metrics)
        rows[f"{part.ref}.{part.supply}"] = asdict(row)
        expected = {part.ref: part.value}
        if row.capacitor:
            expected[row.capacitor] = "100n"
        else:
            issues.append(f"{part.ref}.{part.supply} has no assigned bypass")
        for ref, value in expected.items():
            footprint = loaded.FindFootprintByReference(ref)
            if not footprint or footprint.IsDNP() or footprint.GetValue() != value:
                issues.append(f"{ref} requires fitted {value}")
        for name, path in row.escapes.items():
            if path is None:
                issues.append(
                    f"{name} lacks a track path to a via on a single filled plane"
                )
    oscillator = _check_oscillator(loaded, mapping, issues)
    loops = {}
    if "Zd_guard" in mapping.values():
        try:
            loops = address_bypass.review(loaded, {v: k for k, v in mapping.items()})
        except ValueError as exc:
            issues.append(str(exc))
    if raw != source.read_bytes():
        raise ValueError("board changed during bypass review")
    return {
        "board_sha256": hashlib.sha256(raw).hexdigest(),
        "pins": rows,
        "address_paths_mm": loops,
        "oscillator": oscillator,
        "issues": issues,
        "plane_current_distribution": "not checked",
    }


def main() -> int:
    """Exit nonzero for missing evidence or a failed physical pin check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    report = review(parser.parse_args().source)
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return int(bool(report["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
