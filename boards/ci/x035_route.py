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


def _trace(
    board: pcbnew.BOARD, pad: pcbnew.PAD, end: pcbnew.VECTOR2I, width: float = 0.5
) -> None:
    track = pcbnew.PCB_TRACK(board)
    track.SetLayer(pcbnew.F_Cu)
    track.SetStart(pad.GetPosition())
    track.SetEnd(end)
    track.SetWidth(pcbnew.FromMM(width))
    track.SetNetCode(pad.GetNetCode())
    board.Add(track)


def _escape(
    board: pcbnew.BOARD, pad: pcbnew.PAD, offset: pcbnew.VECTOR2I, width: float = 0.5
) -> pcbnew.VECTOR2I:
    point = pad.GetPosition() + offset
    _trace(board, pad, point, width)
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(point)
    via.SetViaType(pcbnew.VIATYPE_THROUGH)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetNetCode(pad.GetNetCode())
    board.Add(via)
    return point


def _buffers(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    """Connect each buffer supply pin directly to its own bypass land."""
    for key, ref in refs.items():
        if not key.endswith(("/AC/U1", "/AC/U2")):
            continue
        chip = board.FindFootprintByReference(ref)
        cap = board.FindFootprintByReference(refs[key.replace("/AC/U", "/AC/C")])
        vcc = chip.FindPadByNumber("5")
        power = cap.FindPadByNumber("1")
        if vcc.GetNetname() != power.GetNetname():
            raise ValueError(f"bypass rail mismatch for {key}")
        ground = chip.FindPadByNumber("2")
        axis = ground.GetPosition() - vcc.GetPosition()
        _escape(board, ground, axis.Resize(pcbnew.FromMM(0.9)), 0.25)
        a, b = vcc.GetPosition(), power.GetPosition()
        if key.endswith("U2"):
            # Escape between the two pad rows before turning past output 6.
            a = chip.GetPosition()
            _trace(board, vcc, a, 0.25)
        x, y = b.x - a.x, b.y - a.y
        diagonal = min(abs(x), abs(y))
        dx = diagonal if x > 0 else -diagonal
        dy = diagonal if y > 0 else -diagonal
        bend = pcbnew.VECTOR2I(b.x - dx, b.y - dy)
        trace = pcbnew.PCB_TRACK(board)
        trace.SetLayer(pcbnew.F_Cu)
        trace.SetStart(a)
        trace.SetEnd(bend)
        trace.SetWidth(pcbnew.FromMM(0.25))
        trace.SetNetCode(vcc.GetNetCode())
        board.Add(trace)
        _trace(board, power, bend, 0.3)
        if key.startswith("SUP/"):
            offset = (0, -1) if key.endswith("U1") else (0, 1)
            _escape(board, power, pcbnew.VECTOR2I_MM(*offset))


def _led_returns(
    board: pcbnew.BOARD, refs: dict[str, str], offsets: tuple[tuple[str, float], ...]
) -> None:
    """Keep the lower LED ground vias clear of SDI and break controls."""
    for key, dx in offsets:
        led = board.FindFootprintByReference(refs[key])
        pad = led.FindPadByNumber("1")
        if pad.GetNetname() != "GND":
            raise ValueError(key)
        _escape(board, pad, pcbnew.VECTOR2I_MM(dx, 1), 0.25)


def route(
    path: Path,
    *,
    led_returns: tuple[tuple[str, float], ...] = (),
    extra_returns: dict[str, tuple[tuple[int, int], tuple[int, int]]] | None = None,
) -> None:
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
    ac = "SUP/AC/U1" in refs
    if ac:
        _buffers(board, refs)
    for key, (_, _, angle) in x035_full.RETURN_SITES.items():
        if key in (extra_returns or {}) or (
            ac and key in {"ViaC23", "ViaC34", "ViaC35", "ViaC38"}
        ):
            # Custom drops below replace the standard offsets. Other displaced
            # AC sites use the general plane escape search.
            continue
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
    for key, (vcc_offset, gnd_offset) in (extra_returns or {}).items():
        _escape(board, pin(key, "1", "3V3"), mm(*vcc_offset), 0.25)
        _escape(board, pin(key, "2", "GND"), mm(*gnd_offset), 0.25)
    _led_returns(board, refs, led_returns)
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
