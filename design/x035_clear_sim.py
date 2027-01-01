"""Disarm sensitivity for the 594 trial, from the permit edge at stable VCC.

Units are V, ohm, pF and ns. This models bounded input scenarios, without
guaranteeing HCS timing, rail ramps or a COMMIT already propagating at reset.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path

from design.ci_restart import measure

# See datasheets/SN74LVC1G3157/notes/umw.md, select limits and disable timing.
_DISABLE_NS = 5.3
_VIH = 2.4
_ENABLE_PULL = 10000
_ADDRESS_PULL = 47000
# Sensitivity per Schmitt gate, and extra allowance to the far RCLK pin.
_FAST_NS = 2
_SLOW_NS = 40
_CLOCK_ROUTE_NS = 50
_ENABLE_SERIES = 100
_DELAY_OHM = 1000
_DELAY_PF = 1000
_HOLD_NS = 10000


def _tau(driver: float, pull: float, pf: float) -> float:
    return driver * pull / (driver + pull) * pf / 1000


@dataclass(frozen=True)
class Sweep:
    """Falling-edge screen. Counts have no probability."""

    cases: int
    overlaps: int
    min_margin_ns: float
    max_isolation_ns: float
    max_enable_ns_per_v: float
    max_address_ns_per_v: float


def sweep(*, delayed: bool = True) -> Sweep:
    """Compare delayed storage clear against simultaneous clear with 1 kΩ enable."""
    # permit -> AND -> AND -> Xenable -> 3157. The negative control uses
    # one logic stage and the old 1 kΩ. Assume 50 ohms at each enable driver.
    resistance = 50 + (_ENABLE_SERIES if delayed else 1000)
    margins = []
    isolation = enable_slew = address_slew = 0.0
    # A0/A1/A2 estimates plus stress, 2.3 pF/select and 6 ps/mm at 65 ohms.
    for v, gate_pf, delay, load, driver, qa in product(
        (3.2, 3.4),
        (6.7, 20, 40),
        (_FAST_NS, _SLOW_NS),
        (15.15, 30.44, 56.88, 90),
        (50, 150),
        (0, 15, 150),
    ):
        low = 0.3 * v
        initial = v * _ENABLE_PULL / (_ENABLE_PULL + resistance)
        gate_tau = _tau(resistance, _ENABLE_PULL, gate_pf)
        off = (
            (2 if delayed else 1) * delay
            + gate_tau * math.log(initial / low)
            + _DISABLE_NS
        )
        isolation = max(isolation, off)
        address_tau = _tau(driver, _ADDRESS_PULL, load)
        # Worst local dt/dV during the fall, at VIL. Average slope hides risk.
        enable_slew = max(enable_slew, gate_tau / low)
        address_slew = max(address_slew, address_tau / low)
        high = v * _ADDRESS_PULL / (_ADDRESS_PULL + driver)
        valid = qa + address_tau * math.log(high / _VIH)
        for skew, wait in product((-5, 5), _waits(delayed=delayed)):
            margins.append(wait + skew + valid - off)
    return Sweep(
        len(margins),
        sum(m <= 0 for m in margins),
        min(margins),
        isolation,
        enable_slew,
        address_slew,
    )


def _waits(*, delayed: bool) -> list[float]:
    # permit -> inverter -> RC -> inverter -> RCLR_n. Use ±1% R,
    # ±10% effective C, rising threshold 35..75% of VCC.
    if not delayed:
        return [0.0]
    return [
        2 * gate - _DELAY_OHM * r * _DELAY_PF * c / 1000 * math.log(1 - threshold)
        for gate, r, c, threshold in product(
            (_FAST_NS, _SLOW_NS), (0.99, 1.01), (0.9, 1.1), (0.35, 0.75)
        )
    ]


def release_margin_ns(hold_ns: float) -> float:
    """Earliest clear release minus latest idle-high COMMIT at a storage pin.

    Allow incomplete charge after a short disarm. Require the slowest clear
    assertion first. Treat the falling threshold as 25..65% VCC.
    """
    skew = 5
    if hold_ns <= max(_waits(delayed=True)) + skew:
        raise ValueError("disarm pulse may miss storage clear")
    tau = _DELAY_OHM * _DELAY_PF / 1000
    charge = hold_ns - _SLOW_NS - skew
    peak = -math.expm1(-charge / (tau * 1.01 * 1.1))
    earliest = 2 * _FAST_NS - skew + tau * 0.99 * 0.9 * math.log(peak / 0.65)
    return earliest - _SLOW_NS - _CLOCK_ROUTE_NS


def crosscheck(*, delayed: bool) -> float:
    """Replay the limiting 3.2 V transition with an independent ngspice RC deck."""
    resistance = 50 + (_ENABLE_SERIES if delayed else 1000)
    grant = 100 + (2 if delayed else 1) * _SLOW_NS
    start = 100 - 5 + (2 * _FAST_NS if delayed else 0)
    # Move the two pure inverter delays ahead of the RC for a single edge.
    # Instantaneous 594 driver response after the Schmitt threshold.
    templates = Path(__file__).resolve().parents[1] / "circuits/x035-efuse"
    delay = "Bdrive drive 0 V=3.2-V(source)"
    if delayed:
        delay = (
            (templates / "delay.spi")
            .read_text()
            .strip()
            .format(
                ohm=_DELAY_OHM * 0.99,
                pf=_DELAY_PF * 0.9,
            )
        )
    deck = (
        (templates / "clear.cir")
        .read_text()
        .format(
            before_grant=grant - 0.001,
            grant=grant,
            resistance=resistance,
            enable_pull=_ENABLE_PULL,
            before_start=start - 0.001,
            start=start,
            delay=delay,
            address_pull=_ADDRESS_PULL,
            disable_ns=_DISABLE_NS,
        )
    )
    return measure(deck, ("margin_ns",))["margin_ns"]


def logic(
    *, permit: bool, released: bool, request: bool, raw: bool
) -> tuple[bool, bool]:
    """Return guarded COMMIT and programmer grant for settled inputs."""
    return permit and (request or raw), permit and released and request


def stale(*, guard: bool, flush: bool) -> tuple[int, int, int]:
    """Inject raw COMMIT pulses while attached, while disarmed and after restart.

    Exhaust three address bits and a power bit. The request drops while
    disarmed, with raw COMMIT high. Clearing storage preserves shift data.
    """
    # permit, RCLR_n, request, raw COMMIT. Sample only settled transitions.
    steps = (
        (True, True, True, False),  # programming, spurious pulse
        (True, True, True, True),
        (False, True, True, True),  # disarm before clear
        (False, True, False, True),
        (False, True, False, False),
        (False, True, False, True),
        (False, False, False, True),  # storage clear
        (True, False, False, True),  # restore idle clock under clear
        (True, True, False, True),  # release clear
        (True, True, False, False),
        (True, True, False, True),  # first deliberate COMMIT
    )
    failures = [0, 0, 0]
    for old, serial in product(range(16), repeat=2):
        latched = old
        previous = True
        shifted = serial
        changed = restored = cleared = False
        for permit, released, request, raw in steps:
            clock = (
                logic(permit=permit, released=released, request=request, raw=raw)[0]
                if guard
                else raw
            )
            if not released:
                latched = 0
                if not permit and flush:
                    shifted = 0
            elif clock and not previous:
                latched = shifted
            previous = clock
            cleared |= not released
            if not cleared:
                changed |= latched != old
            elif not released:
                restored |= latched != 0
        failures[0] += changed
        failures[1] += restored
        failures[2] += latched != 0
    return failures[0], failures[1], failures[2]


def main() -> None:
    """Emit both timing cases and all guard/flush controls."""
    rows = {
        name: {
            **asdict(sweep(delayed=enabled)),
            "spice_ns": crosscheck(delayed=enabled),
        }
        for name, enabled in (("direct", False), ("delayed", True))
    }
    rows["release"] = {"hold_ns": _HOLD_NS, "margin_ns": release_margin_ns(_HOLD_NS)}
    rows["unintended"] = {
        f"guard={g},flush={f}": stale(guard=g, flush=f)
        for g, f in product((False, True), repeat=2)
    }
    sys.stdout.write(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
