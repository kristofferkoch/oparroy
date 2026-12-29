"""Screen CI quote paste artwork and plated slots against JLCPCB guidance."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pcbnew

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

# docs/ci-quote.md#stencil-and-plated-slot-screen
_MIN_AREA = 0.66
_MIN_ASPECT = 1.5
_MIN_SLOT_MM = 0.35
_MIN_SLOT_RATIO = 2

# docs/ci-quote.md#fabrication-and-assembly-review
_VIA_PITCH_MM = 0.60
_MIN_HEIGHT_MM = 1.0
_MIN_STROKE_MM = 0.15


@dataclass(frozen=True, order=True)
class Aperture:
    """Rectangular opening with four equal corner radii, in mm."""

    width: float
    length: float
    radius: float

    def ratios(self, foil_mm: float) -> tuple[float, float]:
        """Compute opening area / wall area and short side / foil thickness."""
        area = self.width * self.length - (4 - math.pi) * self.radius**2
        perimeter = 2 * (self.width + self.length) - (8 - 2 * math.pi) * self.radius
        return area / (perimeter * foil_mm), self.width / foil_mm


def aperture(definition: str) -> Aperture:
    """Decode KiCad's R and RoundRect flashes, including rotated footprints."""
    kind, params = definition.split(",")
    match kind, [float(v) for v in params.split("X")]:
        case "R", [a, b]:
            radius = 0.0
        # KiCad encodes the four arc centres in order around the opening.
        case "RoundRect", [radius, x, y, u, v, _, _, w, z, 0]:
            a = math.hypot(u - x, v - y) + 2 * radius
            b = math.hypot(w - x, z - y) + 2 * radius
        case _:
            raise ValueError(f"Unsupported paste aperture {definition}")
    if (
        not all(math.isfinite(v) for v in (a, b, radius))
        or min(a, b) <= 0
        or radius < 0
    ):
        raise ValueError(f"Invalid paste dimensions {definition}")
    return Aperture(min(a, b), max(a, b), radius)


def flashes(artwork: str) -> Iterator[tuple[str, Aperture]]:
    """Read only KiCad's metric flash-only paste plots with component tags."""
    header, marker, data = artwork.partition("G04 APERTURE END LIST*")
    if not marker or "%MOMM*%" not in header or not data.rstrip().endswith("M02*"):
        raise ValueError("Incomplete or nonmetric paste plot")
    tools = {
        number: aperture(spec)
        for number, spec in re.findall(r"%ADD(\d+)([^*]+)\*%", header)
    }
    ref = ""
    tool = ""
    for line in data.strip().splitlines():
        if select := re.fullmatch(r"D(\d+)\*", line):
            tool = select[1]
        elif component := re.fullmatch(r"G04 #@! TO\.C,([^*]+)\*", line):
            ref = component[1]
        elif line == "G04 #@! TD*":
            ref = ""
        elif ref and tool in tools and re.fullmatch(r"X-?\d+Y-?\d+D03\*", line):
            yield ref, tools[tool]
        elif line != "M02*":
            raise ValueError(f"Unsupported paste operation {line}")


def stencil_review(
    artwork: str, expected: Counter[str], *, detail: tuple[str, ...] = ()
) -> list[str]:
    """Check staged counts and report release risks on three trial foils."""
    counts = Counter(flashes(artwork))
    observed: Counter[str] = Counter()
    for (ref, _), count in counts.items():
        observed[ref] += count
    if observed != expected:
        raise ValueError(
            f"Paste count mismatch. Missing {expected - observed}, "
            f"extra {observed - expected}"
        )
    lines = [
        (
            f"Stencil trial on {counts.total()} plotted openings. "
            f"Review area < {_MIN_AREA} or aspect <= {_MIN_ASPECT}."
        )
    ]
    for um in (100, 120, 150):
        flagged = 0
        details = []
        for (ref, shape), count in sorted(counts.items()):
            area, aspect = shape.ratios(um / 1000)
            issue = area < _MIN_AREA or aspect <= _MIN_ASPECT
            if issue:
                flagged += count
            if issue or ref in detail:
                details.append(
                    f"  {'CHECK ' if issue else ''}{ref} {count} x "
                    f"{shape.width:.3f} by {shape.length:.3f} mm R{shape.radius:g} "
                    f"area {area:.3f} aspect {aspect:.3f}"
                )
        lines.append(f"Trial foil {um} um, {flagged} openings for review")
        lines.extend(details)
    return lines


def slot_review(board: pcbnew.BOARD) -> list[str]:
    """Group plated slots by footprint and finished nominal drill geometry."""
    slots = Counter(
        (fp.GetReference(), *sorted(pcbnew.ToMM(p.GetDrillSize())))
        for fp in board.GetFootprints()
        for p in fp.Pads()
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
        and p.GetDrillSize().x != p.GetDrillSize().y
    )
    lines = [
        (
            f"Plated slots on staged PCB, {slots.total()} total. "
            f"Review width < {_MIN_SLOT_MM} mm or length < {_MIN_SLOT_RATIO}x width."
        )
    ]
    for (ref, width, length), count in sorted(slots.items()):
        issue = width < _MIN_SLOT_MM or length < _MIN_SLOT_RATIO * width
        lines.append(
            f"  {'CHECK ' if issue else ''}{ref} {count} x "
            f"{width:.2f} by {length:.2f} mm"
        )
    return lines


def legend_review(board: pcbnew.BOARD) -> list[str]:
    """Check visible silkscreen fields before mask clipping in the plotter."""
    issues = []
    count = 0
    for fp in board.GetFootprints():
        for field in fp.GetFields():
            if not field.IsVisible() or field.GetLayer() not in (
                pcbnew.F_SilkS,
                pcbnew.B_SilkS,
            ):
                continue
            count += 1
            height = pcbnew.ToMM(field.GetTextHeight())
            stroke = pcbnew.ToMM(field.GetTextThickness())
            if height < _MIN_HEIGHT_MM or stroke < _MIN_STROKE_MM:
                issues.append(
                    f"  CHECK {fp.GetReference()} {field.GetName()} "
                    f"height {height:g} mm stroke {stroke:g} mm"
                )
    return [
        (
            f"Visible silk fields on staged PCB, {count} total, "
            f"{len(issues)} undersized before plotting."
        ),
        *sorted(issues),
    ]


def board_text_review(board: pcbnew.BOARD) -> list[str]:
    """Screen standalone legends such as POWER separately from footprint fields."""
    issues = []
    for label in board.GetDrawings():
        if not isinstance(label, pcbnew.PCB_TEXT) or label.GetLayer() not in (
            pcbnew.F_SilkS,
            pcbnew.B_SilkS,
        ):
            continue
        height = pcbnew.ToMM(label.GetTextHeight())
        stroke = pcbnew.ToMM(label.GetTextThickness())
        if height < _MIN_HEIGHT_MM or stroke < _MIN_STROKE_MM:
            issues.append(
                f"  CHECK {label.GetLayerName()} {label.GetText()} "
                f"height {height:g} mm stroke {stroke:g} mm"
            )
    return sorted(issues)


def patch_review(board: pcbnew.BOARD) -> list[str]:
    """Flag via bounding boxes that intersect a solid front silk rectangle."""
    vias = [item for item in board.GetTracks() if isinstance(item, pcbnew.PCB_VIA)]
    issues = []
    for item in board.GetDrawings():
        if (
            item.GetLayer() != pcbnew.F_SilkS
            or not isinstance(item, pcbnew.PCB_SHAPE)
            or item.GetShape() != pcbnew.SHAPE_T_RECT
            or not item.IsSolidFill()
        ):
            continue
        box = item.GetBoundingBox()
        start = pcbnew.ToMM(item.GetStart())
        issues.extend(
            f"  CHECK front silk rectangle at {start} mm "
            f"near via {pcbnew.ToMM(via.GetPosition())} mm"
            for via in vias
            if box.Intersects(via.GetBoundingBox())
        )
    return sorted(issues)


def via_pitch_review(board: pcbnew.BOARD) -> list[str]:
    """Report close through drills, including same-net pairs that pass DRC."""
    points = sorted(
        (via.GetPosition().x, via.GetPosition().y, via.GetNetname())
        for via in board.GetTracks()
        if isinstance(via, pcbnew.PCB_VIA)
        and via.GetViaType() == pcbnew.VIATYPE_THROUGH
    )
    limit = pcbnew.FromMM(_VIA_PITCH_MM)
    issues = []
    for i, (x, y, net) in enumerate(points):
        for j in range(i + 1, len(points)):
            u, v, other = points[j]
            if u - x >= limit:
                break
            distance = math.hypot(u - x, v - y)
            if distance < limit:
                issues.append(
                    f"  CHECK via pitch {distance / pcbnew.FromMM(1):.4f} mm "
                    f"{net} ({pcbnew.ToMM(x):g}, {pcbnew.ToMM(y):g}) to "
                    f"{other} ({pcbnew.ToMM(u):g}, {pcbnew.ToMM(v):g}) mm"
                )
    return [
        f"Through-via pairs below {_VIA_PITCH_MM:.2f} mm pitch: {len(issues)}",
        *issues,
    ]


def fabrication_review(board: Path, plots: Path) -> list[str]:
    """Compare both paste layers with the board after assembly exclusions."""
    staged = pcbnew.LoadBoard(str(board))
    detail = tuple(
        fp.GetReference()
        for fp in staged.GetFootprints()
        if fp.GetValue() in {"RP2040", "R082", "TPS259470LRPWR"}
    )
    report = (
        slot_review(staged)
        + via_pitch_review(staged)
        + legend_review(staged)
        + board_text_review(staged)
        + patch_review(staged)
    )
    for layer, name in (
        (pcbnew.F_Paste, "ci-F_Paste.gtp"),
        (pcbnew.B_Paste, "ci-B_Paste.gbp"),
    ):
        expected = Counter(
            fp.GetReference()
            for fp in staged.GetFootprints()
            for pad in fp.Pads()
            if pad.IsOnLayer(layer)
        )
        lines = stencil_review((plots / name).read_text(), expected, detail=detail)
        if expected:
            report.extend([name, *lines])
    return report
