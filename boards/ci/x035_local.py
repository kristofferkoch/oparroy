"""Fixed local copper for the eight X035 tiles in the CI fixture."""

from __future__ import annotations

from itertools import pairwise

import pcbnew

from design import x035_tile
from design.ci_board import TILE_COUNT
from design.ci_tiles import MEASUREMENT_TILE

type _XY = tuple[float, float]


class _Cell:
    """Use top-row cell coordinates for bends and pad centres for endpoints."""

    def __init__(self, board: pcbnew.BOARD, refs: dict[str, str], tile: int) -> None:
        self.board = board
        self.tile = tile
        self.parts = {
            path.removeprefix(f"T{tile}/"): board.FindFootprintByReference(ref)
            for path, ref in refs.items()
            if path.startswith(f"T{tile}/")
        }
        if f"Xbleed{tile}" in refs:
            self.parts["bleed"] = board.FindFootprintByReference(refs[f"Xbleed{tile}"])
        if f"Xswitch{tile}" in refs:
            for key in ("Xswitch", "Xcin", "XidlePower"):
                self.parts[key] = board.FindFootprintByReference(refs[f"{key}{tile}"])
        core = self.parts["CORE/U1"]
        self.centre = core.GetPosition()
        self.direction = 1 if core.GetOrientationDegrees() == 0 else -1

    def point(self, xy: _XY) -> pcbnew.VECTOR2I:
        x, y = xy
        half = x035_tile.CELL_MM / 2
        return self.centre + pcbnew.VECTOR2I_MM(
            self.direction * (x - half), self.direction * (y - half)
        )

    def pad(self, key: str) -> pcbnew.PAD:
        path, number = key.split(".")
        fp = self.parts[path]
        if path == "FI1/RSH":
            # T6 faces the return row. Its smaller board y is the force land.
            pin, role = number.split("/")
            force, sense = sorted(
                (pad for pad in fp.Pads() if pad.GetNumber() == pin),
                key=lambda pad: pad.GetPosition().y,
            )
            return {"force": force, "sense": sense}[role]
        return fp.FindPadByNumber(number)

    def via(self, pad: pcbnew.PAD, at: _XY) -> None:
        via = pcbnew.PCB_VIA(self.board)
        via.SetPosition(self.point(at))
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetWidth(pcbnew.FromMM(0.6))
        via.SetDrill(pcbnew.FromMM(0.3))
        via.SetNetCode(pad.GetNetCode())
        self.board.Add(via)

    def feed(self, key: str, at: _XY) -> None:
        """Connect the already joined measurement supply pads to a plane."""
        pad = self.pad(key)
        self.via(pad, at)
        track = pcbnew.PCB_TRACK(self.board)
        track.SetLayer(pcbnew.F_Cu)
        track.SetWidth(pcbnew.FromMM(0.35))
        track.SetNetCode(pad.GetNetCode())
        track.SetStart(pad.GetPosition())
        track.SetEnd(self.point(at))
        self.board.Add(track)

    def join(
        self,
        source: str,
        target: str,
        *corners: _XY,
        width: float = 0.2,
        back: bool = False,
        exit_path: tuple[_XY, ...] = (),
    ) -> None:
        a, b = self.pad(source), self.pad(target)
        if not a.GetNetname() or a.GetNetname() != b.GetNetname():
            raise ValueError(f"Tile route endpoints disagree: {source} and {target}")
        points = [
            a.GetPosition(),
            *map(self.point, corners),
            *map(self.point, exit_path),
            b.GetPosition(),
        ]
        if back:
            self.via(a, corners[0])
            self.via(a, corners[-1])
        for i, (start, end) in enumerate(pairwise(points)):
            trace = pcbnew.PCB_TRACK(self.board)
            trace.SetLayer(
                pcbnew.B_Cu if back and 0 < i < len(corners) else pcbnew.F_Cu
            )
            trace.SetWidth(pcbnew.FromMM(width))
            trace.SetNetCode(a.GetNetCode())
            trace.SetStart(start)
            trace.SetEnd(end)
            self.board.Add(trace)

    def power(self) -> None:
        # Escape pins 6 and 7 in parallel before widening across the bypass pair.
        self.join("CORE/U1.6", "C1.1", (23.75, 26.5475), (23.2925, 26.09), width=0.4)
        self.join("CORE/U1.7", "C1.2", (23.75, 27.1825), (23.2925, 27.64), width=0.4)
        self.join("C1.1", "C2.1", width=0.5)
        self.join("C1.2", "C2.2", (21.7, 27.64), width=0.5)
        self.via(self.pad("C1.2"), (21.7, 27.64))

        switched = "Xswitch" in self.parts
        if switched:
            self.join("Xswitch.1", "Xcin.1", (32.8125, 22.1125), width=0.28)
            self.join(
                "Xswitch.2",
                "Xcin.2",
                (33.65, 23.97),
                (33.65, 22.6),
                (34.2, 22.05),
                width=0.18,
            )
            self.feed("Xcin.1", (32.05, {0: 22.28, 5: 23.0}.get(self.tile, 22.65)))
            self.feed("Xcin.2", (35.35, 21.65))
            self.join("Xswitch.5", "Xswitch.6", width=0.3)
            self.join("Xswitch.3", "XidlePower.1", (32.8125, 26.6375))

        if "FI1/RSH" in self.parts:
            self.join(
                "C1.1",
                "FI1/RSH.2/force",
                (22.7, 25.09),
                (39.69, 25.09),
                (39.825, 25.225),
                width=0.5,
                back=True,
            )
        elif switched:
            self.join(
                "C1.1",
                "Xswitch.5",
                (22.7, 25.09),
                (34.7075, 25.09),
                (34.9375, 25.32),
                width=0.32,
                back=True,
                exit_path=((35.45, 24.8075), (35.45, 23.97)),
            )
        else:
            self.join(
                "C1.1",
                "FI1/QPW.3",
                (22.7, 25.09),
                (34.9375, 25.09),
                width=0.5,
                back=True,
            )

    def measurement(self) -> None:
        # Split the load and the two front-only Kelvin pickups at the shunt.
        if "Xswitch" in self.parts:
            self.join(
                "Xswitch.5",
                "FI1/RSH.1/force",
                (36.77, 23.97),
                (37.075, 24.275),
                width=0.3,
            )
        else:
            self.join(
                "FI1/QPW.3", "FI1/RSH.1/force", (36.8, 24), (37.075, 24.275), width=0.4
            )
        self.join(
            "FI1/RSH.1/sense",
            "FI1/UIM.8",
            (38.175, 22.55),
            (39.1, 21.625),
            (42.7375, 21.625),
        )
        self.join("FI1/RSH.2/sense", "FI1/UIM.1", (40.1, 23.725), (40.8, 23.025))
        self.join("FI1/UIM.6", "FI1/UIM.7", width=0.4)
        self.join("FI1/UIM.6", "FI1/CIM.1", (45.55, 24.325), width=0.35)
        self.via(self.pad("FI1/UIM.6"), (45.55, 24.325))
        self.feed("FI1/UIM.3", (40.75, 24.325))
        self.join("FI1/UIM.2", "FI1/UIM.3", width=0.4)
        self.join("FI1/UIM.3", "FI1/UIM.4", width=0.4)
        self.join("FI1/UIM.5", "FI1/RFC.1", (44.1375, 27.0375))
        self.join(
            "FI1/RFC.2",
            "FI1/CFC.1",
            (44.825, 28.525),
            (43.65, 29.7),
            (41.6, 29.7),
            (40.9, 30.4),
            (40.9, 31.875),
        )
        self.join("FI1/CFC.1", "FI1/UAD.3")
        self.feed("FI1/CFC.2", (41.975, 30.45))
        self.join(
            "FI1/UAD.1",
            "FI1/CAD2.1",
            (44.675, 31.05),
            (45, 31.375),
            (45, 33.225),
            (44.225, 34),
            width=0.3,
        )
        self.via(self.pad("FI1/CAD2.1"), (44.225, 34))
        self.join(
            "FI1/CAD2.1",
            "FI1/CAD1.1",
            (44.225, 35.55),
            (43.425, 36.35),
            (41.025, 36.35),
            (40.225, 35.55),
            width=0.4,
        )
        self.join("FI1/UAD.6", "FI1/RCS.1", (48, 31.05), (48.05, 31))

    def probes(self) -> None:
        if "bleed" in self.parts:
            self.join("CORE/U1.1", "bleed.1", (24.8625, 22.25), (28.775, 22.25))
            self.join("bleed.1", "TP3.1", (29.825, 19.675))
        else:
            self.join("CORE/U1.1", "TP3.1", (24.8625, 22.25), (26.1125, 21), (28.5, 21))
        self.join("CORE/U1.28", "TP4.1", (30.1375, 22.3625))
        self.join(
            "CORE/U1.25",
            "TP7.1",
            (31.35, 25.2775),
            *(
                ((31.4, 25.2275), (31.4, 22.05), (32.15, 21.3))
                if "Xswitch" in self.parts
                else ((31.75, 24.8775), (31.75, 22.35), (32.8, 21.3))
            ),
            (34.2, 21.3),
        )
        self.join(
            "CORE/U1.3", "Rboot.1", (23.95, 24.6425), (23.6, 24.2925), (23.6, 23.325)
        )
        self.join("Rboot.1", "TP6.1", (22.7, 21.625), (21.5, 20.425))

    def phy(self) -> None:
        self.join("PHY1/Rar.2", "PHY1/SW1.3", (6.5, 26), (7.45, 26.95))
        self.join(
            "PHY1/SW1.3",
            "CORE/U1.12",
            (10.3125, 28.4),
            (12.1, 28.4),
            (13.25, 29.55),
            (13.25, 31.4),
            (14.1, 32.25),
            (19.8, 32.25),
            (21.6925, 30.3575),
        )
        self.join(
            "PHY1/Rbr.2",
            "CORE/U1.19",
            (7.2, 33.375),
            (25.675, 33.375),
            (27.25, 31.8),
            (27.25, 29.8375),
            (28, 29.0875),
        )
        self.join("PHY1/Rbt.1", "CORE/U1.11", (15.175, 30.4725), (15.925, 29.7225))
        self.join("PHY1/SW1.4", "PHY1/Rat.1", (13.3, 26.95), (14.25, 26))
        self.join(
            "PHY1/SW1.1",
            "CORE/U1.18",
            (8.8625, 24),
            (19, 24),
            (24.7225, 29.7225),
            (28.35, 29.7225),
            back=True,
        )


def route(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    """Route both supply pins, probe escapes and the two physical channels."""
    for index in range(TILE_COUNT):
        tile = _Cell(board, refs, index)
        tile.power()
        tile.probes()
        if "AC/U1" not in tile.parts:
            tile.phy()
        if index == MEASUREMENT_TILE:
            tile.measurement()
