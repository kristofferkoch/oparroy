"""Estimate protected X035 running loads and replay all eight switch ramps."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import numpy as np

from design import x035_ac_screen as ac
from design import x035_efuse_sim as inlet
from design.ci_restart import capacitance, measure
from design.ci_tiles import MEASUREMENT_TILE
from design.x035_ac_protection import PARTS
from design.x035_usb import inventory

if TYPE_CHECKING:
    from oparroy.dsl import Circuit

GROUND_MA = 11.0
LIMIT_MA = 425
SPACING_MS = 5


@dataclass(frozen=True)
class Load:
    """One contribution at a representative dissipation site."""

    site: str
    label: str
    ma: float
    tile: int | None = None


@dataclass(frozen=True)
class Budget:
    """Separate shared current from the switched banks."""

    loads: list[Load]

    @property
    def shared_ma(self) -> float:
        """Always-on 3V3 output current."""
        return sum(r.ma for r in self.loads if r.tile is None)

    @property
    def tiles_ma(self) -> list[float]:
        """Switched loads downstream of each TPS22919."""
        return [sum(r.ma for r in self.loads if r.tile == i) for i in range(8)]

    @property
    def fused_ma(self) -> float:
        """Include the LDO ground allowance once."""
        return self.shared_ma + sum(self.tiles_ma) + GROUND_MA


def _delay_loads(board: Circuit) -> list[Load]:
    """Add the fitted delay parts above the common scan activity allowance."""
    if not any(ref.startswith("Zd_") for ref in board.parts):
        return []
    buffers = {"Zd_buf0", "Zd_buf1"}
    powered = {
        p.part.ref
        for p in board.nets["3V3"].pins
        if not p.part.dnp and p.part.value == "74LVC2G17GW,125"
    }
    stages = [*(f"AUX{i}" for i in range(3)), *(f"T{i}" for i in range(8)), "OBS1"]
    caps = {f"Zd_cap_{s}" for s in stages}
    fitted = {
        ref
        for ref, part in board.parts.items()
        if ref.startswith("Zd_cap_") and not part.dnp and part.value == "82p"
    }
    if (
        powered != buffers | {"SUP/AC/U1", "SUP/AC/U2"}
        or fitted != caps
        or not math.isclose(capacitance(board, "3V3"), 41.1e-6)
    ):
        raise ValueError("review delay population and bypass bank")

    # I = C V f. Alternating bits charge each shunt every other shift.
    shift_hz = 1e6
    serial_ma = 82e-12 * 1.05 * 3.3 * shift_hz / 2 * 1000
    loads = [Load(f"PLANE/{s}/U1", "serial delay charging", serial_ma) for s in stages]
    # Table 8 CPD per switching input plus a trial 100 pF per output.
    address_hz = shift_hz / (2 * 104)
    channel_ma = (16.3 + 100) * 1e-12 * 3.3 * address_hz * 1000
    for ref, channels in (("Zd_buf0", 2), ("Zd_buf1", 1)):
        loads.append(Load(ref, "address buffer static", 0.004))
        loads.append(Load(ref, "address switching", channels * channel_ma))
    return loads


def budget(board: Circuit, *, heavy: bool) -> Budget:
    """Apply the two documented activity scenarios to the protected population."""
    inventory(board)
    d = _delay_loads(board)

    def add(ref: str, what: str, ma: float) -> None:
        if ref not in board.parts or board.parts[ref].dnp:
            raise ValueError(f"missing load site {ref}")
        tile = (
            int(ref[1])
            if ref.startswith("T") and not ref.startswith("T6/FI1/U")
            else None
        )
        d.append(Load(ref, what, ma, tile))

    def split(val: str, num: int, what: str, ma: float) -> None:
        match = [
            k for k, part in board.parts.items() if part.value == val and not part.dnp
        ]
        if len(match) != num:
            raise ValueError(f"review {val} population")
        for k in sorted(match):
            add(k, what, ma)

    add("SUP/U1", "RP2040", 30 if heavy else 21)
    add("SUP/U2", "flash", 25 if heavy else 20)
    add("T6/FI1/UIM", "INA241", 3.2)
    add("T6/FI1/UAD", "ADC", 1.6)
    split("74LVC1G3157", 83, "selector static", 0.01)
    split("74HC594", 11, "scan static", 0.08)
    split(
        "SN74HCS165DR" if "Zobs0_3" in board.parts else "74HC165",
        2,
        "scan static",
        0.08,
    )
    split("SN74HCS14", 1, "clear logic static", 0.08)
    split("SN74HCS08", 1, "clear logic static", 0.08)
    split("TPS22919DCKR", 8, "switch enabled", 0.02)
    add(
        "SUP/U1",
        "disable, CS, supervisor pulls reserve",
        3.4 / 0.95 + 3.4 / (4.7 * 0.95) + 3 * 3.4 / 9.5,
    )
    add("Dpower", "green indicator", 2 if heavy else 0.8)
    add("SUP/U1", "misc reserve", 10 if heavy else 5)
    add("SUP/AC/U2", "supervisor link, pulls and logic", 5 if heavy else 3)
    split(
        "74HC594",
        11,
        "scan dynamic reserve incl observe and guards",
        (30 if heavy else 10) / 11,
    )
    for i in range(8):
        k = f"T{i}/"
        add("XidlePower" + str(i), "enable pull", 3.4 / 9.5)
        add(k + "CORE/U1", "MCU", 10 if heavy else 4.2)
        add(k + "AC/U2", "link and gates", 3 if heavy else 1.8)
        add(k + "RP1", "4 data pulls plus debug", 5 * 3.4 / 9.5 if heavy else 0.75)
        add(k + "WD1/Rs", "watchdog and KA", 1 if heavy else 0.35)
        add(k + "SL1/Rp", "power LED", 1.8 if heavy else 1.4)
        add(k + "SL1/Rw", "working LED", 1.8 if heavy else 1.2)
        add(k + "SL1/Rs", "one segment LED", 3.8 if heavy else 2.6)
        if k + "POT1" in board.parts:
            add(k + "POT1", "pot, buttons", 1.2 if heavy else 0.35)
        if k + "BZ1" in board.parts:
            add(k + "BZ1", "piezo", 0.6 if heavy else 0.2)
    return Budget(d)


def schmitt_stress(board: Circuit) -> Budget:
    """Add 0.5 mA per parallel input to the heavy case after authorization."""
    heavy = budget(board, heavy=True)
    extra = [
        Load(ref, "eight Schmitt inputs near midrail", 8 * 0.5)
        for ref, part in board.parts.items()
        if part.value == "SN74HCS165DR" and not part.dnp
    ]
    return Budget([*heavy.loads, *extra])


@dataclass(frozen=True)
class Start:
    """Simultaneous or 5 ms staged enable at a specified switch slew."""

    spacing_ms: int = SPACING_MS
    slew_mv_us: float = 2.7
    limit_ma: int = LIMIT_MA
    step_us: float = 2
    source_v: float = 4.5


def startup(board: Circuit, load: Budget, case: Start) -> dict[str, float]:
    """Extend the recovery deck after simulated USB authorization."""
    if case.spacing_ms not in (0, SPACING_MS):
        raise ValueError("review startup measurement window")
    shared = load.shared_ma - sum(r.ma for r in load.loads if r.site == "Dpower")
    d = inlet.deck(
        board,
        "plug",
        limit=case.limit_ma / 1000,
        configured_ma=shared,
        plug_v=case.source_v,
    )
    d = d[: d.index(".tran")]
    ramp = 3.3 / case.slew_mv_us
    tile = (inlet.TEMPLATES / "tile.spi").read_text()
    for i, ma in enumerate(load.tiles_ma):
        t = 40 + case.spacing_ms * i
        cap = capacitance(board, f"T{i}/3V3N")
        if not math.isclose(cap, 10.3e-6):
            raise ValueError("review tile bypass bank")
        resistance = 0.09 + (0.082 if i == MEASUREMENT_TILE else 0)
        d += tile.format(
            i=i,
            t=t,
            end=t + ramp,
            resistance=resistance,
            cap=(cap + 0.2e-6) * 1.2,
            load=3300 / ma,
        )
    d += f".tran {case.step_us}u 82m\n"
    metrics = {
        "attach_peak_a": "max i(Vusb) from=0 to=34m",
        "usb_peak_a": "max i(Vusb) from=34m to=81m",
        "ldo_min_v": "min v(vin) from=34m to=81m",
        "peak_a": "max i(Vout) from=39m to=81m",
        "floor_v": "min v(rail) from=39m to=81m",
        "steady_a": "find i(Vout) at=81m",
        "tile_floor_v": "min v(n6) from=80m to=81m",
        "flag_v": "max v(flag) from=39m to=81m",
        "bus_min": "min v(bus) from=39m to=81m",
    }
    net = d + "".join(f".meas tran {k} {v}\n" for k, v in metrics.items()) + ".end\n"
    return measure(net, tuple(metrics))


def link_current(board: Circuit, length: float) -> dict[str, float]:
    """Average positive drive and guard current over the dual training burst."""
    tx = replace(PARTS["BAS70-04"], cable_side=True, pad_pf=2)
    case = ac.Trial(
        length, length, supply=3.3, protection=tx, step_ns=0.25, stop_ns=30000
    )
    rows = np.asarray(ac.training_supply(board, case))
    after_first_byte_ns = 11000
    rows = rows[rows[:, 0] >= after_first_byte_ns]
    current = (
        np.maximum((rows[:, 8, None] - rows[:, 6:8]) / case.source, 0).sum(axis=1)
        - rows[:, 9]
    )
    return {
        "mean_ma": float(1000 * np.trapezoid(current, rows[:, 0]) / np.ptp(rows[:, 0])),
        "peak_ma": float(current.max() * 1000),
    }
