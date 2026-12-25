"""PicoDVI differential fixture sensitivity. See docs/scan-dvi.md."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import pairwise, product
from pathlib import Path
from tempfile import TemporaryDirectory

import pcbnew

from boards.ci import scan_drive as scan

# Envelope of eight reported modal times, not measurement uncertainty.
MIN_NS = 1.0882
MAX_NS = 1.1482


def crossing(times: list[float], wave: list[float], threshold: float) -> float:
    """Interpolate an upward crossing of the differential waveform."""
    for i, (a, b) in enumerate(pairwise(wave)):
        if a < threshold <= b:
            return times[i] + (times[i + 1] - times[i]) * (threshold - a) / (b - a)
    raise ValueError("missing differential crossing")


def fixture(
    ramp_ns: float,
    pad_pf: float,
    sink_pf: float,
    *,
    flat: bool = True,
    step_ns: float = 0.005,
) -> tuple[float, float]:
    """Return differential 20-80% time in ns and settled peak-to-peak volts."""
    deck = ["PicoDVI isolated complementary transition", "Vdd vdd 0 3.3"]
    table = scan.pad_table(2, flat=flat)
    for leg, start, end in (("p", 0, 3.3), ("m", 3.3, 0)):
        deck.extend(
            [
                f"V{leg} c{leg} 0 pwl(0 {start} 1n {start} {1 + ramp_ns}n {end})",
                f"B{leg} g{leg} 0 I=pwl(v(g{leg},c{leg}),{table})",
                f"Rs{leg} g{leg} {leg} 270",
                f"Rt{leg} {leg} vdd 50",
            ]
        )
        if pad_pf:
            deck.append(f"Cg{leg} g{leg} 0 {pad_pf}p")
        if sink_pf:
            deck.append(f"Ct{leg} {leg} 0 {sink_pf}p")
    with TemporaryDirectory() as tmp:
        times, diff = scan.si.transient(deck, ["v(p,m)"], Path(tmp), 16, step_ns)
    swing = diff[-1] - diff[0]
    t20 = crossing(times, diff, diff[0] + 0.2 * swing)
    t80 = crossing(times, diff, diff[0] + 0.8 * swing)
    return (t80 - t20) * 1e9, swing


def sample(
    values: tuple[int, int, int], *, flat: bool = True
) -> tuple[int, int, int, float, float, bool]:
    """Sweep full command duration in ps."""
    pad, sink, ps = values
    edge, swing = fixture(ps / 1000, pad, sink, flat=flat)
    return pad, sink, ps, edge, swing, MIN_NS <= edge <= MAX_NS


def fitted_commands() -> list[tuple[int, int, int, bool]]:
    """Check each command against the PicoDVI fixture before projection."""
    # Preserve the tail model when projecting the fitted command.
    cases = [
        (0, 0, 1875, 1875),
        (5, 2, 1775, 1775),
        (8, 2, 1625, 1625),
        (10, 2, 1225, 1450),
        (10, 5, 500, 1300),
    ]
    fits = []
    for pad, sink, limit_ps, linear_ps in cases:
        for flat, ps in ((True, limit_ps), (False, linear_ps)):
            if not sample((pad, sink, ps), flat=flat)[-1]:
                raise ValueError(f"outside DVI envelope: {pad}, {sink}, {ps}, {flat}")
            fits.append((pad, sink, ps, flat))

    return fits


def project(board: Path, hc165: Path) -> None:
    """Carry assumed pad C and command together into the routed scan screen."""
    text = scan.read_model(hc165)
    raw = board.read_bytes()
    mapping = json.loads(board.with_name("placement-map.json").read_text())
    routes = scan.scan_routes(pcbnew.LoadBoard(str(board)), mapping)
    if raw != board.read_bytes() or "SUP/RP1" not in mapping.values():
        raise ValueError("expected unchanged discrete AC fixture")
    digest = hashlib.sha256(raw).hexdigest()
    fits = fitted_commands()
    type Job = tuple[tuple[int, int, int, bool], int, tuple[int, int], int]

    def run(job: Job) -> list[tuple[object, ...]]:
        (pad, sink, ps, flat), ma, resistors, load = job
        rows = []
        for net, resistance in zip(("srclk", "commit"), resistors, strict=True):
            source = scan.Source(ma, ps / 1000, flat, resistance, pad_pf=pad)
            wave = scan.pulse(
                text, routes[net], load, source, idle_high=net == "commit"
            )
            hits = " ".join(
                f"{pin}-{edge}"
                for pin, pair in wave.items()
                for edge, v in pair.items()
                if v.reversals
            )
            rows.append(
                (
                    digest,
                    pad,
                    sink,
                    ps,
                    ma,
                    flat,
                    load,
                    net,
                    resistance,
                    scan.reversals(wave),
                    scan.excursion(wave),
                    hits,
                )
            )
        return rows

    writer = csv.writer(sys.stdout)
    writer.writerow(
        (
            "board_sha256",
            "pad_pf",
            "dvi_sink_pf",
            "command_ps",
            "ma",
            "flat",
            "load_pf",
            "net",
            "ohm",
            "returns",
            "excursion_v",
            "hits",
        )
    )
    pairs = ((0, 0), (33, 33), (68, 68), (82, 91), (100, 100), (150, 150), (220, 220))
    with ThreadPoolExecutor(12) as pool:
        for rows in pool.map(run, product(fits, (2, 12), pairs, (4, 8))):
            writer.writerows(rows)


def main() -> None:
    """Write every sample including unmatched cases."""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--project", nargs=2, type=Path, metavar=("BOARD", "HC165"))
    modes.add_argument(
        "--linear",
        action="store_true",
        help="use linear pad extrapolation for the standalone fixture",
    )
    args = parser.parse_args()
    if args.project:
        project(*args.project)
        return
    writer = csv.writer(sys.stdout)
    writer.writerow(
        ("pad_pf", "sink_pf", "command_ps", "edge_ns", "swing_v", "in_envelope")
    )
    grid = product((0, 2, 5, 8, 10, 12, 15, 20), (0, 2, 5), range(25, 2201, 25))
    with ThreadPoolExecutor(8) as pool:
        writer.writerows(pool.map(partial(sample, flat=not args.linear), grid))


if __name__ == "__main__":
    main()
