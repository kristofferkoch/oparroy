"""Fixed routes for the RP2040 island and USB-C data pair on the X035 fixture."""

from __future__ import annotations

from itertools import pairwise

import pcbnew

type XY = tuple[float, float]


class _Routes:
    def __init__(self, board: pcbnew.BOARD, refs: dict[str, str]) -> None:
        self.board = board
        self.refs = refs

    def pin(self, path: str, number: str, net: str) -> XY:
        pad = self.board.FindFootprintByReference(self.refs[path]).FindPadByNumber(
            number
        )
        if pad.GetNetname() != net:
            raise ValueError(f"Expected {net} on {path}.{number}")
        return pcbnew.ToMM(pad.GetPosition())

    def line(
        self, net: str, points: list[XY], width: float = 0.2, layer: int = pcbnew.F_Cu
    ) -> None:
        for start, end in pairwise(points):
            track = pcbnew.PCB_TRACK(self.board)
            track.SetStart(pcbnew.VECTOR2I_MM(*start))
            track.SetEnd(pcbnew.VECTOR2I_MM(*end))
            track.SetLayer(layer)
            track.SetWidth(pcbnew.FromMM(width))
            track.SetNetCode(self.board.FindNet(net).GetNetCode())
            self.board.Add(track)

    def via(self, at: XY, net: str) -> None:
        diameter, drill = (0.45, 0.2) if net == "SUP/dvdd" else (0.6, 0.3)
        via = pcbnew.PCB_VIA(self.board)
        via.SetPosition(pcbnew.VECTOR2I_MM(*at))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetWidth(pcbnew.FromMM(diameter))
        via.SetDrill(pcbnew.FromMM(drill))
        via.SetNetCode(self.board.FindNet(net).GetNetCode())
        self.board.Add(via)

    def escape(
        self, path: str, number: str, at: XY, net: str = "GND", width: float = 0.5
    ) -> None:
        self.line(net, [self.pin(path, number, net), at], width)
        self.via(at, net)

    def cap(self, name: str, net: str, gnd: XY) -> XY:
        path = f"SUP/C_{name}"
        self.escape(path, "2", gnd)
        return self.pin(path, "1", net)


def _power(r: _Routes) -> None:
    """Translate the RP2040 fanout from grid-layout to the centre band."""

    def supply(pin: str) -> XY:
        return r.pin("SUP/U1", pin, "3V3")

    for name, number, via, gnd in (
        ("io1", "1", (64.6, 87.79), (66.15, 87.8)),
        ("io10", "10", (61.11, 87.2), (59.45, 84.9)),
        ("io33", "33", (61, 96.95), (62.15, 96.95)),
        ("io42", "42", (64.6, 96.95), (63.825, 96.85)),
    ):
        r.escape("SUP/U1", number, via, "3V3", 0.2)
        r.line("3V3", [via, r.cap(name, "3V3", gnd)], 0.5)
    # Shared pairs 48/49 and 43/44 have a single back trace each.
    for via, back, pins in (
        ((59.6, 92.7), (57.8, 96.2), (("io22", "22", (54.1, 96.2)),)),
        (
            (66.475, 92.92),
            (68.55, 94.55),
            (("io49", "49", (71, 96.725)), ("usb", "48", (69.45, 97.45))),
        ),
        (
            (64.05, 95.05),
            (67.725, 97.65),
            (("adc", "43", (66.95, 101)), ("vreg_in", "44", (68.5, 101))),
        ),
    ):
        r.via(via, "3V3")
        r.via(back, "3V3")
        r.line("3V3", [via, back], 0.5, pcbnew.B_Cu)
        for name, number, gnd in pins:
            r.line("3V3", [supply(number), via])
            r.line("3V3", [back, r.cap(name, "3V3", gnd)], 0.5)

    r.escape("TPground", "1", (56.75, 104))
    r.escape("TPvref", "1", (59.75, 104), "3V3")
    r.escape("TPbootgnd", "1", (85.75, 84))
    r.line("usb_boot", [r.pin("SUP/R1", "2", "usb_boot"), (81.5, 83.87)])
    ground = r.pin("SUP/U1", "57", "GND")
    r.line("GND", [r.pin("SUP/U1", "19", "GND"), (62, 91.5)])
    for at in ((62, 90.3), (62, 94.7)):
        r.line("GND", [ground, at], 0.5)
        r.via(at, "GND")
    for path, number, at in (
        ("SUP/X1", "2", (50, 93.8)),
        ("SUP/X1", "4", (54, 91.6)),
        ("SUP/C2", "2", (55, 88.425)),
        ("SUP/C3", "2", (50.25, 95.55)),
    ):
        r.escape(path, number, at)
    r.escape("SUP/R2", "2", (78.825, 86.42), "3V3")


def _core(r: _Routes) -> None:
    net = "SUP/dvdd"
    west = (57.62, 93.1)
    east = (64.15, 92.3)
    regulator = (64.15, 94.3)
    for via in (west, east, regulator):
        r.via(via, net)
    r.line(
        net, [r.pin("SUP/U1", "23", net), west, r.cap("dvdd23", net, (54.1, 94.4))], 0.3
    )
    r.line(
        net,
        [
            east,
            r.pin("SUP/U1", "50", net),
            (67.975, 92.3),
            r.cap("dvdd50", net, (70.7, 92.5)),
        ],
        0.3,
    )
    r.line(
        net,
        [
            regulator,
            r.pin("SUP/U1", "45", net),
            (66.1, 94.3),
            (66.95, 95.15),
            r.cap("vreg_out", net, (67.75, 96.725)),
        ],
        0.3,
    )
    r.line(
        net, [west, (58.8, 89.7), (60.35, 89.7), (61.85, 91.2), east], 0.3, pcbnew.B_Cu
    )
    r.line(net, [east, (63.15, 92.3), (63.15, 94.3), regulator], 0.3, pcbnew.B_Cu)


def _signals(r: _Routes) -> None:
    """Keep the oscillator and flash paths on the front."""
    r.line(
        "SUP/xin",
        [
            r.pin("SUP/U1", "20", "SUP/xin"),
            (57.55, 91.9),
            (56.675, 91.025),
            r.pin("SUP/C2", "1", "SUP/xin"),
            (54.475, 90.5),
            (51.7, 90.5),
            (51.15, 91.05),
            r.pin("SUP/X1", "1", "SUP/xin"),
        ],
    )
    r.line(
        "SUP/xout",
        [
            r.pin("SUP/U1", "21", "SUP/xout"),
            (56.975, 92.3),
            r.pin("SUP/R5", "1", "SUP/xout"),
        ],
    )
    r.line(
        "SUP/xosc",
        [
            r.pin("SUP/R5", "2", "SUP/xosc"),
            (54.05, 92.6),
            r.pin("SUP/X1", "3", "SUP/xosc"),
            r.pin("SUP/C3", "1", "SUP/xosc"),
        ],
    )
    r.line(
        "SUP/qspi_ss",
        [
            r.pin("SUP/U1", "56", "SUP/qspi_ss"),
            (66.04, 89.9),
            (67.31, 88.63),
            (67.31, 83.316216),
            (68.01, 82.616216),
            (71.520293, 82.616216),
            r.pin("SUP/U2", "1", "SUP/qspi_ss"),
            (72.774077, 83.87),
            r.pin("SUP/R1", "1", "SUP/qspi_ss"),
            (77.175, 85.37),
            r.pin("SUP/R2", "1", "SUP/qspi_ss"),
        ],
    )
    r.line(
        "SUP/qspi_sd1",
        [
            r.pin("SUP/U1", "55", "SUP/qspi_sd1"),
            (66.2, 90.3),
            (67.79, 88.71),
            (67.79, 84.214242),
            (68.49, 83.514242),
            (70.622267, 83.514242),
            r.pin("SUP/U2", "2", "SUP/qspi_sd1"),
        ],
    )
    r.line(
        "SUP/qspi_sd2",
        [
            r.pin("SUP/U1", "54", "SUP/qspi_sd2"),
            (66.36, 90.7),
            (68.27, 88.79),
            (68.27, 84.822267),
            (68.97, 84.122267),
            (69.434242, 84.122267),
            r.pin("SUP/U2", "3", "SUP/qspi_sd2"),
        ],
    )
    r.line(
        "SUP/qspi_sd0",
        [
            r.pin("SUP/U1", "53", "SUP/qspi_sd0"),
            (66.52, 91.1),
            (67.32, 90.3),
            (73.815923, 90.3),
            r.pin("SUP/U2", "5", "SUP/qspi_sd0"),
        ],
    )
    r.line(
        "SUP/qspi_sclk",
        [
            r.pin("SUP/U1", "52", "SUP/qspi_sclk"),
            (66.68, 91.5),
            (67.48, 90.7),
            (72.55, 90.7),
            (74.14, 92.29),
            (75.717733, 92.29),
            (76.457733, 91.55),
            (76.457733, 91.145758),
            r.pin("SUP/U2", "6", "SUP/qspi_sclk"),
        ],
    )
    r.line(
        "SUP/qspi_sd3",
        [
            r.pin("SUP/U1", "51", "SUP/qspi_sd3"),
            (66.84, 91.9),
            (67.64, 91.1),
            (72.1, 91.1),
            (73.75, 92.75),
            (75.995758, 92.75),
            (77.355758, 91.39),
            (77.355758, 90.247733),
            r.pin("SUP/U2", "7", "SUP/qspi_sd3"),
        ],
    )


def _usb(r: _Routes) -> None:
    """Join duplicate contacts on opposite sides. Pass between the AUX0 rows."""
    r.line(
        "USB_DM",
        [
            r.pin("PWR/J1", "A7", "USB_DM"),
            (6.2, 108.25),
            (6.2, 107.25),
            r.pin("PWR/J1", "B7", "USB_DM"),
            (9.25, 107.25),
            (9.5, 107),
            (34, 107),
            (37.2, 103.8),
            (52, 103.8),
            (53.8, 102),
            (70, 102),
            (72.4, 99.6),
            (73.8, 99.6),
            (75.4, 98),
            r.pin("SUP/R7", "1", "USB_DM"),
        ],
    )
    r.line(
        "USB_DP",
        [
            r.pin("PWR/J1", "B6", "USB_DP"),
            (8.3, 108.75),
            (8.3, 107.75),
            r.pin("PWR/J1", "A6", "USB_DP"),
        ],
    )
    r.line(
        "USB_DP",
        [
            (8.3, 107.75),
            (9.25, 107.75),
            (9.65, 107.35),
            (34.145, 107.35),
            (37.345, 104.15),
            (52.145, 104.15),
            (53.945, 102.35),
            (70.145, 102.35),
            (72.545, 99.95),
            (74.75, 99.95),
            (77.3, 97.4),
            r.pin("SUP/R6", "1", "USB_DP"),
        ],
    )
    r.line(
        "SUP/usb_dp_r",
        [
            r.pin("SUP/R6", "2", "SUP/usb_dp_r"),
            (77.3, 94.8),
            (76, 93.5),
            r.pin("SUP/U1", "47", "SUP/usb_dp_r"),
        ],
    )
    r.line(
        "SUP/usb_dm_r",
        [
            r.pin("SUP/R7", "2", "SUP/usb_dm_r"),
            (75.4, 94.7),
            (74.6, 93.9),
            r.pin("SUP/U1", "46", "SUP/usb_dm_r"),
        ],
    )


def route(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    """Lay down the fixed supervisor wiring before general plane fanout."""
    r = _Routes(board, refs)
    _power(r)
    _core(r)
    _signals(r)
    _usb(r)
