"""Check the 18 resistor-first AC launches on a routed X035 board."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pcbnew

# Provisional geometry targets, independent of the extracted load check.
PAD_SPAN_MM = 3.0
TRACK_MM = 5.0
LOCAL_PF = 2.0


@dataclass(frozen=True)
class Launch:
    """Driver-side copper including every branch up to the resistor."""

    net: str
    local_pads: tuple[str, ...]
    clamp_after: bool
    span_mm: float
    track_mm: float
    vias: int
    front_only: bool

    def violations(self, pf: float | None) -> list[str]:
        """Require physical isolation and separate evidence for capacitance."""
        errors = []
        if self.local_pads or not self.clamp_after:
            errors.append(f"check clamp and extra pads {self.local_pads}")
        if not 0 < self.span_mm <= PAD_SPAN_MM:
            errors.append(f"pad span {self.span_mm:.3f} mm")
        if not 0 < self.track_mm <= TRACK_MM:
            errors.append(f"track {self.track_mm:.3f} mm")
        if self.vias or not self.front_only:
            errors.append(f"require front copper without vias ({self.vias} vias)")
        if (
            not isinstance(pf, int | float)
            or isinstance(pf, bool)
            or not 0 < pf <= LOCAL_PF
        ):
            errors.append(f"local load {pf} pF")
        return errors


def measure(pcb: pcbnew.BOARD, mapping: dict[str, str]) -> list[Launch]:
    """Read both channels of every tile and supervisor from the emitted board."""
    parts = {mapping[f.GetReference()]: f for f in pcb.GetFootprints()}
    pads = {
        f"{key}.{pad.GetNumber()}": pad
        for key, f in parts.items()
        for pad in f.Pads()
        if pad.GetNumber()
    }
    by_net: dict[str, list[str]] = defaultdict(list)
    for key, pad in pads.items():
        by_net[pad.GetNetname()].append(key)
    tracks: dict[str, list[pcbnew.PCB_TRACK]] = defaultdict(list)
    for t in pcb.GetTracks():
        tracks[t.GetNetname()].append(t)

    def channel(root: str, side: str, pin: int, i: int) -> Launch:
        net = f"{root}drive_{side}"
        driver = f"{root}U2.{pin}"
        resistor = f"{root}R{i}"
        source = f"{resistor}.1"
        clamp = f"{root}D{i + 4}"
        if parts[resistor].GetValue() != "150" or not {driver, source} <= set(
            by_net[net]
        ):
            raise ValueError(f"{net}: expected U2 to 150 ohm resistor")
        contact = pads[f"{resistor}.2"].GetNetname()
        after = contact not in ("", net) and [
            pads[f"{clamp}.{j}"].GetNetname() for j in (1, 2, 3)
        ] == ["GND", f"{root}guard", contact]
        span = math.dist(
            *(pcbnew.ToMM(pads[k].GetPosition()) for k in (driver, source))
        )
        copper = [t for t in tracks[net] if not isinstance(t, pcbnew.PCB_VIA)]
        return Launch(
            net,
            tuple(sorted(set(by_net[net]) - {driver, source})),
            after,
            span,
            sum(t.GetLength() for t in copper) / 1e6,
            len(tracks[net]) - len(copper),
            all(t.GetLayer() == pcbnew.F_Cu for t in copper)
            and all(
                parts[root + key].GetLayer() == pcbnew.F_Cu for key in ("U2", f"R{i}")
            ),
        )

    return [
        channel(f"{unit}/AC/", side, pin, i)
        for unit in ("SUP", *(f"T{j}" for j in range(8)))
        for side, pin, i in (("a", 4, 2), ("b", 6, 1))
    ]


def main() -> int:
    """Return failure on missing extraction or any layout violation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument(
        "--loads", type=Path, help="JSON mapping drive net to extracted pF"
    )
    args = parser.parse_args()
    loads = json.loads(args.loads.read_text()) if args.loads else {}
    rows = measure(
        pcbnew.LoadBoard(str(args.board)),
        json.loads(args.board.with_suffix(".json").read_text()),
    )
    failed = False
    for row in rows:
        errors = row.violations(loads.get(row.net))
        if errors:
            failed = True
            sys.stderr.write(f"{row.net}: {', '.join(errors)}\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
