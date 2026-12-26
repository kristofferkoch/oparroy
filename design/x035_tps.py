"""Active-high X035 CI power capture. Preserve the routed PMOS control."""

import math
from typing import ClassVar

from design import x035_local
from design.ci_board import TILE_COUNT
from design.ci_parts import N2n7002
from design.ci_tiles import MEASUREMENT_TILE
from design.parts_db import C0603, PARTS, R0603
from design.x035_core import X035Symbols
from design.x035_restart import branch
from design.x035_tile import Pose
from oparroy.dsl import Circuit, KiCadLibraries, Net, TypedPart


class _FixedSwitch(TypedPart):
    """Tie QOD to output upstream of any shunt. Pin 4 stays open."""

    pin_map: ClassVar[dict[str, str | tuple[str, ...]]] = {
        "vin": "1",
        "gnd": "2",
        "on": "3",
        "out": ("5", "6"),
    }

    def __init__(self, *, vin: Net, gnd: Net, on: Net, out: Net) -> None:
        super().__init__(None, None, {"vin": vin, "gnd": gnd, "on": on, "out": out})


Tps22919 = PARTS.bind("tps22919", _FixedSwitch, class_name="Tps22919")


SmallSink = PARTS.bind("2sk3018", N2n7002, class_name="SmallSink")


def capture(libs: KiCadLibraries) -> Circuit:
    """Rename the power bits so old active-low consumers cannot silently reuse them."""
    return switched(libs, x035_local.capture(libs), "ac-tps")


def switched(
    libs: KiCadLibraries,
    source: Circuit,
    name: str,
    *,
    sites: dict[str, Pose] | None = None,
) -> Circuit:
    """Move any supplied placement with the replacement switches and sinks."""
    board = Circuit(name, X035Symbols(libs))
    controls = {}
    skip = set()
    for i in range(TILE_COUNT):
        branch(source, i)
        controls[f"T{i}/PWR"] = f"T{i}/POWER_ON"
        skip.update((f"T{i}/FI1/QPW", f"T{i}/FI1/RPW"))
    sinks = {f"T{i}/RESET_ASSERT" for i in range(TILE_COUNT)}
    sinks.update(f"T{i}/BTN_{k}" for i in (1, 3, 5, 7) for k in "AB")
    drains = {}
    for idx, gate in enumerate(sorted(sinks)):
        pins = source.nets[gate].pins
        (old,) = (p.part for p in pins if p.part.value == "2N7002" and p.number == "1")
        (bias,) = (p.part for p in pins if p.part.value == "47k")
        drain = old.pin(3).net
        if (
            old.dnp
            or bias.dnp
            or old.pin(2).net is not source.nets["GND"]
            or drain is None
            or not any(p.net is source.nets["GND"] for p in bias.pins)
        ):
            raise ValueError(f"unexpected sink wiring at {old.ref}")
        drains[gate] = drain.name
        skip.update((old.ref, bias.ref))
        if sites is not None:
            sites[f"Xsink{idx}"] = sites.pop(old.ref)
            sites[f"XidleSink{idx}"] = sites.pop(bias.ref)
    # Keep U58 powered for isolation, but source watchdog defeat from T0.
    feeds = {"T0/FI1/RWD": {"2": "T0/3V3N"}}
    for ref, part in source.parts.items():
        if ref not in skip:
            wiring = {
                p.number: controls.get(p.net.name, p.net.name)
                for p in part.pins
                if p.net
            }
            wiring.update(feeds.get(ref, {}))
            board.layout_part(part, wiring)
    n = board.nets
    for i, enable in enumerate(controls.values()):
        if sites is not None:
            x, y, rot = sites.pop(f"T{i}/FI1/QPW")
            sign = -1 if rot else 1
            sites[f"Xswitch{i}"] = (x - 0.35 * sign, y - 0.03 * sign, rot)
            sites[f"Xcin{i}"] = (x - 0.35 * sign, y - 1.95 * sign, rot)
            sites[f"XidlePower{i}"] = sites.pop(f"T{i}/FI1/RPW")
        out = f"T{i}/F8_sns" if i == MEASUREMENT_TILE else f"T{i}/3V3N"
        board.part(
            f"Xswitch{i}",
            Tps22919(vin=n["3V3"], gnd=n["GND"], on=n[enable], out=n[out]),
        )
        board.part(f"XidlePower{i}", R0603("10k", a=n[enable], b=n["GND"]))
        board.part(f"Xcin{i}", C0603("1u", a=n["3V3"], b=n["GND"]))
    for i, (gate, drain) in enumerate(drains.items()):
        board.part(f"Xsink{i}", SmallSink(g=n[gate], s=n["GND"], d=n[drain]))
        board.part(f"XidleSink{i}", R0603("10k", a=n[gate], b=n["GND"]))
    return board


# Trial interval after U57 isolates the pump and U58 releases sel.
# docs/x035-usb.md#watchdog-discharge
WATCHDOG_QUIET_MS = 3
PWM_QUIET_MS = 6


def check_override_step(
    before: set[str] | None,
    after: set[str],
    *,
    power_good: set[int],
    watchdog_quiet_ms: float = 0,
    pwm_quiet_ms: float = 0,
) -> None:
    """Check one enabled latch transition for watchdog and pot source hazards.

    Use asserted scan net names. Pass None after any OE disable, even if
    the storage latch retained a known value. Qualify power independently
    before the edge. Count only continuous time with KA cut and defeat
    released. For input tile cuts supply the shortest continuous PWM-low
    interval with pot override disconnected among the tiles being cut.
    This screens commands, not asynchronous brownouts.
    """
    if before is None:
        if after:
            raise ValueError("enable only after committing an all-zero frame")
        return
    for i in (0, 1, 3, 5, 7):
        override = "T0/WD_DEFEAT" if i == 0 else f"T{i}/POT_SEL"
        enable = f"T{i}/POWER_ON"
        if override in before and enable not in after:
            raise ValueError(f"disconnect {override} before cutting power")
        if override in after and (
            enable not in before or enable not in after or i not in power_good
        ):
            raise ValueError(f"{override} requires stable, qualified power")
        if (
            i != 0
            and enable in before
            and enable not in after
            and (not math.isfinite(pwm_quiet_ms) or pwm_quiet_ms < PWM_QUIET_MS)
        ):
            raise ValueError("allow PWM filter discharge before cutting power")
    if "T0/POWER_ON" in before and "T0/POWER_ON" not in after:
        if "T0/KA_CUT" not in before or "T0/KA_CUT" not in after:
            raise ValueError("isolate the T0 keep-alive before and through the cut")
        if (
            not math.isfinite(watchdog_quiet_ms)
            or watchdog_quiet_ms < WATCHDOG_QUIET_MS
        ):
            raise ValueError("allow T0 watchdog discharge before cutting power")
