"""Route and score a CI board in a fresh directory, retaining incomplete results.

For each bypass, report pad-center separation and shortest explicit track
paths from supply pad to target and ground pad to via. Squares sum trace
length / width, a DC resistance proxy for uniform foil thickness. Via
counts track layer changes separately. RF impedance and plane return
paths are outside this model. Missing paths appear as JSON null.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pcbnew

from boards.ci.copper import copper_issues, stitching_issues
from boards.ci.coupling import coupling_issues
from boards.ci.emc import screen
from boards.ci.freeroute import ConservativeRouting, RouteError, route, router_options
from boards.ci.measurement import measurement_issues
from design.ci_layout import ci_rules
from oparroy.dsl import check_layout, decoupling_metrics, parse_board, parse_project

if TYPE_CHECKING:
    from boards.ci.emc import ReturnReport
    from oparroy.dsl import Board, LayoutRules

_SOURCE = Path(__file__).with_name("oparroy-ci.kicad_pcb")


def _geometry(board: Board) -> Counter[tuple[object, ...]]:
    """Compare physical copper independently of segment endpoint order."""
    items: Counter[tuple[object, ...]] = Counter()
    for track in (*board.segments, *board.arcs):
        ends = frozenset((track.start, track.end))
        mid = getattr(track, "mid", None)
        items[track.net, track.layer, track.width, ends, mid] += 1
    for via in board.vias:
        items[via.net, via.at, via.size, via.drill, via.layers] += 1
    return items


def _copy_library(reference: Path, directory: Path) -> None:
    """Keep KIPRJMOD-relative Oparroy footprints resolvable outside boards/ci."""
    table = reference.with_name("fp-lib-table")
    if not table.is_file():
        table = _SOURCE.with_name("fp-lib-table")
    content = table.read_text()
    location = "Oparroy.pretty"
    source = table.parent / location
    if "${KIPRJMOD}/../lib/Oparroy.pretty" in content:
        source = table.parent.parent / "lib" / location
        content = content.replace("${KIPRJMOD}/../lib/", "${KIPRJMOD}/")
    shutil.copytree(source, directory / location)
    models = reference.with_name("models")
    if not models.is_dir():
        models = _SOURCE.with_name("models")
    shutil.copytree(models, directory / "models")
    (directory / table.name).write_text(content)


def _kicad_env(config_home: Path) -> dict[str, str]:
    """Isolate kicad-cli from the host's global footprint library table."""
    root = os.environ.get("OPARROY_KICAD_FOOTPRINT_DIR") or os.environ.get(
        "KICAD10_FOOTPRINT_DIR"
    )
    if not root or not Path(root).is_dir():
        raise RouteError("OPARROY_KICAD_FOOTPRINT_DIR not set to a directory")
    version = ".".join(pcbnew.GetBuildVersion().split(".")[:2])
    table_dir = config_home / version
    table_dir.mkdir(parents=True)
    lines = ["(fp_lib_table", "  (version 7)"]
    for library in sorted(Path(root).glob("*.pretty")):
        name = library.name[: -len(".pretty")]
        lines.append(
            f'  (lib (name "{name}") (type "KiCad") '
            f'(uri "{library}") (options "") (descr ""))'
        )
    (table_dir / "fp-lib-table").write_text("\n".join((*lines, ")")) + "\n")
    return dict(os.environ, KICAD_CONFIG_HOME=str(config_home))


def _render_and_check(output: Path) -> None:
    cli = shutil.which("kicad-cli")
    if not cli:
        raise RouteError("kicad-cli not found")
    with tempfile.TemporaryDirectory() as config_home:
        env = _kicad_env(Path(config_home))
        subprocess.run(  # noqa: S603 — resolved KiCad executable
            [
                cli,
                "pcb",
                "drc",
                "--refill-zones",
                "--save-board",
                "--severity-all",
                "--format",
                "json",
                "--output",
                str(output.parent / "drc.json"),
                str(output),
            ],
            check=True,
            env=env,
        )
        for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
            svg = output.with_name(f"{layer}.svg")
            subprocess.run(  # noqa: S603 — resolved KiCad executable
                [
                    cli,
                    "pcb",
                    "export",
                    "svg",
                    "--mode-single",
                    "--page-size-mode",
                    "2",
                    "--layers",
                    f"{layer},Edge.Cuts",
                    "--output",
                    str(svg),
                    str(output),
                ],
                check=True,
                env=env,
            )
            if svg.stat().st_size == 0:
                raise RouteError(f"empty plot: {svg}")


def via_land_conflicts(board: pcbnew.BOARD) -> list[str]:
    """Return SMT lands touched by via drills, including same-net holes."""
    pads = []
    for pad in board.GetPads():
        if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
            box = pad.GetBoundingBox()
            pads.append(
                (pad, box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom())
            )
    conflicts = []
    for via in board.GetTracks():
        if not isinstance(via, pcbnew.PCB_VIA):
            continue
        position = via.GetPosition()
        x, y = position.x, position.y
        radius = via.GetDrillValue() // 2
        for pad, left, top, right, bottom in pads:
            if (
                left - radius <= x <= right + radius
                and top - radius <= y <= bottom + radius
                and pad.HitTest(position, radius)
            ):
                ref = pad.GetParentFootprint().GetReference()
                conflicts.append(
                    f"{ref}.{pad.GetNumber()} at "
                    f"({pcbnew.ToMM(x):g}, {pcbnew.ToMM(y):g}) mm"
                )
    return sorted(conflicts)


def plane_checks(
    board: pcbnew.BOARD, rules: LayoutRules
) -> tuple[dict[str, float], list[str]]:
    """Measure actual pours and check the return under each USB centerline."""
    fills = {}
    areas = {}
    issues = []
    for rule in rules.copper_zones:
        layer = board.GetLayerID(rule.layer)
        fill = pcbnew.SHAPE_POLY_SET()
        for zone in board.Zones():
            if (
                not zone.GetIsRuleArea()
                and zone.GetNetname() == rule.net
                and zone.IsOnLayer(layer)
            ):
                fill.BooleanAdd(zone.GetFilledPolysList(layer))
        fills[rule.net, rule.layer] = fill
        area = fill.Area() / pcbnew.FromMM(1) ** 2
        areas[rule.name] = round(area, 6)
        if area < rule.min_area_mm2:
            issues.append(
                f"{rule.name}: {area:.3f} mm² filled on {rule.layer}, "
                f"requires {rule.min_area_mm2:g} mm²"
            )

    for pair in rules.differential_pairs:
        gaps = pcbnew.SHAPE_POLY_SET()
        if not board.GetBoardPolygonOutlines(gaps, False):  # noqa: FBT003
            raise RouteError("invalid board outline for plane checks")
        gaps.BooleanSubtract(fills[pair.reference_net, pair.reference_layer])
        for track in board.GetTracks():
            net = track.GetNetname()
            if net not in (pair.positive, pair.negative) or isinstance(
                track, pcbnew.PCB_VIA
            ):
                continue
            # A one-internal-unit radius preserves arcs and detects voids
            # between endpoints without sampling at a fixed pitch.
            center = track.Duplicate()
            center.SetWidth(2)
            if gaps.Collide(center.GetEffectiveShape()):
                start = track.GetStart()
                issues.append(
                    f"{net} from ({pcbnew.ToMM(start.x):g}, "
                    f"{pcbnew.ToMM(start.y):g}) mm crosses a gap in "
                    f"{pair.reference_net} on {pair.reference_layer}"
                )
    return areas, sorted(issues)


def _score(output: Path, source: Path) -> dict[str, object]:
    drc = json.loads(output.with_name("drc.json").read_text())
    board = parse_board(output.read_text())
    project = parse_project(output.with_suffix(".kicad_pro").read_text())
    rules = ci_rules(json.loads(output.with_name("placement-map.json").read_text()))
    issues = check_layout(board, rules, project)
    lengths: defaultdict[str, float] = defaultdict(float)
    for track in (*board.segments, *board.arcs):
        lengths[track.net] += track.length
    skew = {
        pair.name: round(abs(lengths[pair.positive] - lengths[pair.negative]), 6)
        if pair.positive in lengths and pair.negative in lengths
        else None
        for pair in rules.differential_pairs
    }
    for footprint in board.footprints:
        for pad in footprint.pads:
            if pad.net:
                lengths.setdefault(pad.net, 0.0)
    original = parse_board(source.read_text())
    missing = _geometry(original) - _geometry(board)
    loaded = pcbnew.LoadBoard(str(output))
    zones = [zone for zone in loaded.Zones() if not zone.GetIsRuleArea()]
    if not zones or not all(zone.IsFilled() for zone in zones):
        raise RouteError("missing or unfilled copper zones")
    areas, plane_issues = plane_checks(loaded, rules)
    # DRC truncates large lists. Always recount from the saved board.
    connectivity = loaded.GetConnectivity()
    connectivity.RecalculateRatsnest()
    return {
        "board_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "unconnected_pairs": connectivity.GetUnconnectedCount(False),  # noqa: FBT003
        "drc_unconnected_items": len(drc["unconnected_items"]),
        "violations": Counter(issue["type"] for issue in drc["violations"]),
        "severity": Counter(issue["severity"] for issue in drc["violations"]),
        "decoupling": {
            rule.name: {
                "target": rule.target,
                "pin": rule.target_pin,
                **asdict(metrics),
            }
            for rule, metrics in decoupling_metrics(board, rules).items()
        },
        "layout_issues": [issue.message for issue in issues],
        "missing_source_tracks_or_vias": missing.total(),
        "filled_zones": len(zones),
        "filled_area_mm2": areas,
        "plane_issues": plane_issues,
        "return_paths": screen(loaded, rules),
        "copper_issues": copper_issues(loaded)
        + stitching_issues(loaded, rules.stitching_capacitors),
        "coupling_issues": coupling_issues(loaded),
        "measurement_issues": measurement_issues(loaded),
        "vias": len(board.vias),
        "via_land_conflicts": via_land_conflicts(loaded),
        "copper_mm": {k: round(v, 6) for k, v in lengths.items()},
        "total_copper_mm": round(sum(lengths.values()), 6),
        "usb_skew_mm": skew,
    }


def main() -> int:
    """Save diagnostics even when a candidate has open connections or violations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--conservative",
        action="store_true",
        help="restrict new vias and disable automatic trace narrowing",
    )
    mode.add_argument(
        "--outer-only",
        action="store_true",
        help="use conservative rules, reserve both planes and skip automatic fanout",
    )
    mode.add_argument(
        "--candidate", type=Path, help="score an existing CI board instead of routing"
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=_SOURCE,
        help="CI source with sibling project and placement map",
    )
    parser.add_argument("--passes", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=1200)
    parser.add_argument(
        "--max-items", type=int, help="cap attempted items for a partial run"
    )
    args = parser.parse_args()
    if args.max_items is not None and args.max_items < 1:
        parser.error("--max-items must be positive")
    if args.passes < 1 or args.timeout <= 0:
        parser.error("passes and timeout must be positive")
    directory: Path = args.directory.resolve()
    output = directory / _SOURCE.name
    try:
        directory.mkdir(parents=True)
        reference: Path = args.source.resolve()
        project = reference.with_suffix(".kicad_pro")
        mapping = reference.with_name("placement-map.json")
        shutil.copyfile(project, output.with_suffix(".kicad_pro"))
        shutil.copyfile(mapping, directory / mapping.name)
        _copy_library(reference, directory)
        source = args.candidate or reference
        policy = (
            ConservativeRouting(outer_only=args.outer_only)
            if args.conservative or args.outer_only
            else None
        )
        metadata = {
            "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "source_sha256": hashlib.sha256(reference.read_bytes()).hexdigest(),
            "map_sha256": hashlib.sha256(mapping.read_bytes()).hexdigest(),
            "project_sha256": hashlib.sha256(project.read_bytes()).hexdigest(),
            "kicad": pcbnew.GetBuildVersion(),
            "router": None
            if args.candidate
            else {
                "executable": "freerouting",
                "options": router_options(
                    args.passes,
                    args.max_items,
                    conservative=args.conservative,
                    outer_only=args.outer_only,
                ),
                "timeout_seconds": args.timeout,
                "lock_existing": True,
            },
        }
        if args.candidate:
            shutil.copyfile(source, output)
        else:
            route(
                reference,
                output,
                router="freerouting",
                passes=args.passes,
                max_items=args.max_items,
                timeout=args.timeout,
                lock_existing=True,
                conservative=policy,
                log=directory / "router.log",
            )
        _render_and_check(output)
        score = _score(output, reference)
        if policy is not None:
            score["dsn_edits"] = policy.edits
        report = directory / "score.json"
        report.write_text(
            json.dumps({**metadata, **score}, sort_keys=True, indent=2) + "\n"
        )
        paths = cast("ReturnReport", score["return_paths"])
        sys.stdout.write(
            f"score: {report}\n"
            f"unconnected pairs after fill: {score['unconnected_pairs']}\n"
            f"return paths: {paths['violations']} findings, "
            f"{len(paths['incomplete'])} incomplete nets\n"
        )
    except (OSError, RouteError, subprocess.CalledProcessError) as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    return int(
        bool(paths["incomplete"] or paths["violations"])
        or any(
            score[key]
            for key in (
                "unconnected_pairs",
                "drc_unconnected_items",
                "violations",
                "layout_issues",
                "plane_issues",
                "missing_source_tracks_or_vias",
                "via_land_conflicts",
                "measurement_issues",
                "coupling_issues",
                "copper_issues",
            )
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
