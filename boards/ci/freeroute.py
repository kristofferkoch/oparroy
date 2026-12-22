"""Route a KiCad board through headless Freerouting without editing the input.

Run inside the nix dev shell::

    python boards/ci/freeroute.py

The default input is the sibling ``oparroy-ci.kicad_pcb`` and the candidate is
``oparroy-ci-autorouted.kicad_pcb``. DSN and SES files live in a temporary
directory beside the candidate. The command imports the session into a separate
board, atomically replaces the candidate, reloads it, and reports its unconnected
pad pairs. A router failure leaves the candidate untouched; an incomplete route
keeps the candidate for inspection and exits nonzero.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew


class RouteError(RuntimeError):
    """An external tool or verified round-trip artifact failed."""


def _check_source(source: Path, expected: bytes) -> None:
    if source.read_bytes() != expected:
        msg = f"input changed during autorouting: {source}"
        raise RouteError(msg)


def _check_output(source: Path, output: Path) -> None:
    same_path = source.resolve() == output.resolve()
    try:
        same_file = output.samefile(source)
    except FileNotFoundError:
        same_file = False
    if same_path or same_file:
        msg = "output must differ from input"
        raise RouteError(msg)


_LARGE = '"Via[0-3]_600:300_um"'
_SMALL = '"Via[0-3]_450:200_um"'


class ConservativeRouting:
    """Restrict only new CI routing; record each verified DSN rule change."""

    def __init__(self, *, outer_only: bool = False) -> None:
        self.outer_only = outer_only
        self.edits: list[dict[str, str]] = []

    @staticmethod
    def _reserve_planes(rules: str, edits: list[dict[str, str]]) -> str:
        """Route only outside. The front regulator pour is local to the tab."""
        for layer, net in (("In1.Cu", "GND"), ("In2.Cu", "3V3")):
            before = f"(layer {layer}\n      (type signal)"
            after = before.replace("signal", "power")
            plane = f"(plane {net} (polygon {layer} "
            if rules.count(before) != 1 or rules.count(plane) != 1:
                raise RouteError(f"expected one {layer} layer and {net} plane")
            rules = rules.replace(before, after)
            edits.append({"scope": layer, "before": before, "after": after})
        # A local pour cannot provide 3V3 connectivity across F.Cu. Omit it
        # only for the router. KiCad fills the original zone on import.
        tabs = re.findall(r"    \(plane 3V3 \(polygon F\.Cu [\d.\s-]+\)\)\n", rules)
        if len(tabs) != 1:
            raise RouteError("expected one local 3V3 tab pour")
        edits.append({"scope": "F.Cu", "before": tabs[0], "after": ""})
        return rules.replace(tabs[0], "")

    def apply(self, dsn: Path) -> None:
        """Require the KiCad CI class map before changing the temporary DSN."""
        original = dsn.read_text()
        rules, marker, wiring = original.partition("  (wiring\n")
        if not marker or "(type fix)" not in wiring or "(type route)" in wiring:
            raise RouteError("expected fixed CI wiring")
        if rules.count(f"(padstack {_SMALL}") != 1:
            raise RouteError("missing CI small via padstack")
        expected = {
            "structure": f"(via {_LARGE} {_SMALL})",
            "LocalPower": f"(use_via {_SMALL})",
            "Tap": f"(use_via {_SMALL})",
            "Power": f"(use_via {_LARGE})",
            "kicad_default": f"(use_via {_LARGE})",
            "USB": f"(use_via {_LARGE})",
        }
        scope = "structure"
        lines = rules.splitlines(keepends=True)
        edits = []
        for index, line in enumerate(lines):
            value = line.strip()
            if value.startswith("(class "):
                scope = value.split()[1]
            if not value.startswith(("(via ", "(use_via ")):
                continue
            if value != expected.pop(scope, None):
                raise RouteError(f"unexpected CI via rule for {scope}: {value}")
            if _SMALL in value:
                new = (
                    f"(via {_LARGE})" if scope == "structure" else f"(use_via {_LARGE})"
                )
                lines[index] = line.replace(value, new)
                edits.append({"scope": scope, "before": value, "after": new})
        if expected:
            raise RouteError(f"missing CI via rules for {sorted(expected)}")
        updated = "".join(lines)
        if self.outer_only:
            updated = self._reserve_planes(updated, edits)
        dsn.write_text(updated + marker + wiring)
        self.edits = edits


def _check_layers(board: pcbnew.BOARD, policy: ConservativeRouting | None) -> None:
    """Verify imported copper independently of Freerouting's settings."""
    if (
        policy
        and policy.outer_only
        and any(
            track.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu)
            for track in board.GetTracks()
            if not isinstance(track, pcbnew.PCB_VIA)
        )
    ):
        raise RouteError("outer-only route contains inner-layer tracks")


def router_options(
    passes: int,
    max_items: int | None = None,
    *,
    conservative: bool = False,
    outer_only: bool = False,
) -> list[str]:
    """Return the exact options used for a routing run."""
    options = [
        f"--router.autorouter.max_passes={passes}",
        "--router.max_threads=1",
        "--router.fanout.max_passes=1",
        "--router.optimizer.enabled=false",
    ]
    if max_items is not None:
        options.append(f"--router.autorouter.max_items={max_items}")
    if conservative or outer_only:
        options.extend(
            (
                "--router.automatic_neckdown=false",
                "--router.strict_drc=true",
                "--router.autorouter.start_necked=false",
                "--router.autorouter.via_in_pad=false",
                "--router.autorouter.via_touching_pad=false",
            )
        )
    if outer_only:
        options.append("--router.fanout.enabled=false")
    return options


def _run_router(
    router: str,
    dsn: Path,
    ses: Path,
    *,
    options: list[str],
    timeout: float,
) -> str:
    executable = shutil.which(router)
    if executable is None:
        msg = f"router executable not found: {router}"
        raise RouteError(msg)
    command = [
        executable,
        "--gui.enabled=false",
        "-de",
        str(dsn),
        "-do",
        str(ses),
        *options,
    ]
    try:
        result = subprocess.run(  # noqa: S603 — explicit, resolved router executable
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={
                **os.environ,
                # Freerouting reads and writes user defaults on each launch.
                "XDG_CONFIG_HOME": str(dsn.parent.resolve() / "config"),
                "XDG_STATE_HOME": str(dsn.parent.resolve() / "state"),
                "JAVA_TOOL_OPTIONS": "-Djava.awt.headless=true",
                "DISPLAY": "",
                "WAYLAND_DISPLAY": "",
            },
        )
    except subprocess.TimeoutExpired as error:
        msg = f"router exceeded the {timeout:g} second timeout"
        raise RouteError(msg) from error
    output = "\n".join(
        part.strip() for part in (result.stdout, result.stderr) if part.strip()
    )
    if result.returncode != 0:
        msg = f"router exited {result.returncode}"
        if output:
            msg = f"{msg}:\n{output}"
        raise RouteError(msg)
    if not ses.is_file() or ses.stat().st_size == 0:
        msg = f"router exited 0 but did not create a nonempty session: {ses}"
        raise RouteError(msg)
    return output


def _unconnected_count(board: pcbnew.BOARD) -> int:
    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    return connectivity.GetUnconnectedCount(False)  # noqa: FBT003 — pcbnew API


def route(  # noqa: PLR0913 — independent router settings and paths
    source: Path,
    output: Path,
    *,
    router: str,
    passes: int,
    timeout: float,
    lock_existing: bool = False,
    log: Path | None = None,
    max_items: int | None = None,
    conservative: ConservativeRouting | None = None,
) -> int:
    """Route source into output and return its reloaded unconnected-pair count."""
    _check_output(source, output)
    source_bytes = source.read_bytes()
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".freeroute-", dir=output.parent) as tmp:
        workspace = Path(tmp)
        dsn = workspace / f"{source.stem}.dsn"
        ses = workspace / f"{source.stem}.ses"
        staged = workspace / "candidate.kicad_pcb"

        board = pcbnew.LoadBoard(str(source))
        if lock_existing:
            for track in board.GetTracks():
                track.SetLocked(True)  # noqa: FBT003 — export as fixed DSN wiring
        if not pcbnew.ExportSpecctraDSN(board, str(dsn)):
            msg = f"KiCad failed to export Specctra DSN: {dsn}"
            raise RouteError(msg)
        if not dsn.is_file() or dsn.stat().st_size == 0:
            msg = f"KiCad reported DSN export success without a nonempty file: {dsn}"
            raise RouteError(msg)
        _check_source(source, source_bytes)

        if conservative is not None:
            conservative.apply(dsn)
        transcript = _run_router(
            router,
            dsn,
            ses,
            options=router_options(
                passes,
                max_items,
                conservative=conservative is not None,
                outer_only=bool(conservative and conservative.outer_only),
            ),
            timeout=timeout,
        )
        if log is not None:
            with log.open("x") as stream:
                stream.write(transcript + "\n")
        if not pcbnew.ImportSpecctraSES(board, str(ses)):
            msg = f"KiCad failed to import Specctra SES: {ses}"
            raise RouteError(msg)
        if not pcbnew.SaveBoard(str(staged), board):
            msg = f"KiCad failed to save candidate: {staged}"
            raise RouteError(msg)
        if not staged.is_file() or staged.stat().st_size == 0:
            msg = f"KiCad reported save success without a nonempty candidate: {staged}"
            raise RouteError(msg)

        candidate = pcbnew.LoadBoard(str(staged))
        _check_layers(candidate, conservative)
        unconnected = _unconnected_count(candidate)
        _check_source(source, source_bytes)
        staged.replace(output)

    _check_source(source, source_bytes)
    sys.stdout.write(f"candidate: {output}\nunconnected pad pairs: {unconnected}\n")
    return unconnected


def main() -> int:
    """Run the round trip and return nonzero for tool failures or open pads."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", nargs="?", type=Path, help="input .kicad_pcb")
    parser.add_argument("--output", type=Path, help="candidate .kicad_pcb")
    parser.add_argument("--router", default="freerouting", help="router executable")
    parser.add_argument("--passes", type=int, default=8, help="maximum routing passes")
    parser.add_argument(
        "--timeout", type=float, default=600.0, help="router timeout in seconds"
    )
    args = parser.parse_args()
    if args.passes < 1:
        parser.error("--passes must be at least 1")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    source = args.board or Path(__file__).with_name("oparroy-ci.kicad_pcb")
    output = args.output or source.with_name(f"{source.stem}-autorouted.kicad_pcb")
    try:
        unconnected = route(
            source,
            output,
            router=args.router,
            passes=args.passes,
            timeout=args.timeout,
        )
    except (OSError, RouteError) as error:
        sys.stderr.write(f"error: {error}\n")
        return 1
    if unconnected:
        noun = "pair" if unconnected == 1 else "pairs"
        sys.stderr.write(f"error: candidate has {unconnected} unconnected pad {noun}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
