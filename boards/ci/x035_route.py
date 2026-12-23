"""Generate X035 CI copper in a dedicated output directory."""

from __future__ import annotations

import argparse
import json
from importlib import import_module
from pathlib import Path

import pcbnew

from boards.ci import x035_local, x035_supervisor
from boards.ci.x035_copper import complete
from design import x035_band, x035_full


def _planes(board: pcbnew.BOARD) -> None:
    for layer, net, name in (
        (pcbnew.In1_Cu, "GND", "ground-return"),
        (pcbnew.In2_Cu, "3V3", "board-3v3"),
    ):
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetZoneName(name)
        zone.SetNetCode(board.FindNet(net).GetNetCode())
        zone.SetLocalClearance(pcbnew.FromMM(0.15))
        zone.SetMinThickness(pcbnew.FromMM(0.15))
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        for x, y in ((0.5, 0.5), (239.5, 0.5), (239.5, 179.5), (0.5, 179.5)):
            zone.AppendCorner(pcbnew.VECTOR2I_MM(x, y), -1)
        board.Add(zone)


def _trace(board: pcbnew.BOARD, pad: pcbnew.PAD, end: pcbnew.VECTOR2I) -> None:
    track = pcbnew.PCB_TRACK(board)
    track.SetLayer(pcbnew.F_Cu)
    track.SetStart(pad.GetPosition())
    track.SetEnd(end)
    track.SetWidth(pcbnew.FromMM(0.5))
    track.SetNetCode(pad.GetNetCode())
    board.Add(track)


def _escape(
    board: pcbnew.BOARD, pad: pcbnew.PAD, offset: pcbnew.VECTOR2I
) -> pcbnew.VECTOR2I:
    point = pad.GetPosition() + offset
    _trace(board, pad, point)
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(point)
    via.SetViaType(pcbnew.VIATYPE_THROUGH)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetNetCode(pad.GetNetCode())
    board.Add(via)
    return point


def route(path: Path) -> None:
    """Add fixed copper to a freshly generated placement and fill both planes."""
    board = pcbnew.LoadBoard(str(path))
    path.with_name("placement-map.json").write_bytes(
        path.with_suffix(".json").read_bytes()
    )
    refs = {k: r for r, k in json.loads(path.with_suffix(".json").read_text()).items()}
    _planes(board)

    def pin(key: str, number: str, net: str) -> pcbnew.PAD:
        pad = board.FindFootprintByReference(refs[key]).FindPadByNumber(number)
        if pad.GetNetname() != net:
            raise ValueError(f"Expected {net} on {key}.{number}")
        return pad

    for stage in x035_band.ORDER:
        unit = f"PLANE/{stage}/U1"
        cap = f"PLANE/{stage}/C1"
        vcc = pin(unit, "16", "3V3")
        power = pin(cap, "1", "3V3")
        ground = pin(cap, "2", "GND")
        # The capacitor axis points out from the package on all four sides.
        axis = ground.GetPosition() - power.GetPosition()

        feed = _escape(board, power, axis.Resize(pcbnew.FromMM(-1)))
        _trace(board, vcc, feed)
        _escape(board, ground, axis.Resize(pcbnew.FromMM(1)))
        _escape(board, pin(unit, "8", "GND"), axis.Resize(pcbnew.FromMM(1.55)))
        if not stage.startswith("OBS"):
            _escape(board, pin(unit, "10", "3V3"), axis.Resize(pcbnew.FromMM(-1.55)))

    mm = pcbnew.VECTOR2I_MM
    feed = _escape(board, pin("ViaC28", "1", "3V3"), mm(-1, 0))
    _trace(board, pin("SUP/U2", "8", "3V3"), feed)
    _escape(board, pin("ViaC28", "2", "GND"), mm(1, 0))
    _escape(board, pin("SUP/U2", "4", "GND"), mm(1.2, 1.2))
    for key, (_, _, angle) in x035_full.RETURN_SITES.items():
        offset = {0.0: (0, 1), 90.0: (1, 0), 180.0: (0, -1), 270.0: (-1, 0)}[angle]
        a, b = {
            "ViaC20": ((0, 1), (1, 0)),
            "ViaC27": ((1, 0), (-1, 0)),
            "ViaC30": ((-1, 0), (0, -1)),
            "ViaC31": ((0, -1), (0, 1)),
            "ViaC32": ((1, 0), (-1, 0)),
            "ViaC35": ((-1, 0), (0, -1)),
        }.get(key, (offset, offset))
        _escape(board, pin(key, "1", "3V3"), mm(*a))
        _escape(board, pin(key, "2", "GND"), mm(*b))
    x035_local.route(board, refs)
    x035_supervisor.route(board, refs)
    import_module("boards.ci.grid-layout").add_x035_power(board, refs)
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    if not pcbnew.SaveBoard(str(path), board):
        raise OSError(path)


def generate(directory: Path) -> Path:
    """Build from the selected DSL map, keeping the placement generator untouched."""
    path = x035_full.generate(directory)
    route(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--stage", choices=("fixed", "signals", "stitched"), default="stitched"
    )
    args = parser.parse_args()
    output = generate(args.directory)
    if args.stage != "fixed":
        complete(output, outer_ground=args.stage == "stitched")
