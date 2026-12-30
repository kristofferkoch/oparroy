"""Compare raw X035 probe reads. See firmware/x035/README.md#probe-snapshot."""

import argparse
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

_SUCCESS = 0x600D0350
_SNAPSHOT = struct.Struct("<7I")
_OPTIONS = struct.Struct("<II")
_UID_BYTES = 12


@dataclass(frozen=True)
class Reading:
    """One coherent capture, retaining the full accumulated reset and option state."""

    uid: int
    capacity: int
    reset: int
    options: int
    write_protection: int


def _read(folder: Path, name: str, size: int) -> bytes:
    path = folder / name
    data = path.read_bytes()
    if len(data) != size:
        raise ValueError(f"{path}: expected {size} bytes, got {len(data)}")
    return data


def read_capture(folder: Path) -> Reading:
    """Compare a halted RAM snapshot with separate reads of the device registers."""
    if int.from_bytes(_read(folder, "status.bin", 4), "little") != _SUCCESS:
        raise ValueError(f"{folder}: no smoke success marker")
    snapshot = _read(folder, "snapshot.bin", _SNAPSHOT.size)
    reset = int.from_bytes(_read(folder, "reset.bin", 4), "little")
    options, protection = _OPTIONS.unpack(_read(folder, "options.bin", _OPTIONS.size))
    capacity = int.from_bytes(_read(folder, "capacity.bin", 2), "little")
    uid = _read(folder, "uid.bin", _UID_BYTES)
    direct = struct.pack("<4I", reset, options, protection, capacity) + uid
    if snapshot != direct:
        raise ValueError(f"{folder}: snapshot and direct register reads disagree")
    if uid in (bytes(_UID_BYTES), b"\xff" * _UID_BYTES) or capacity in (0, 0xFFFF):
        raise ValueError(f"{folder}: inconclusive factory signature")
    if options & 1:
        raise ValueError(f"{folder}: option complement error")
    return Reading(int.from_bytes(uid, "little"), capacity, reset, options, protection)


def compare(
    first: Path, repeat: Path, other: Path, *, expected_uid: int | None = None
) -> tuple[Reading, Reading, Reading]:
    """Require stable identity and options plus a distinct control."""
    if first.samefile(repeat):
        raise ValueError("repeat requires a separate capture directory")
    a, b, c = (read_capture(folder) for folder in (first, repeat, other))
    if (a.uid, a.capacity, a.options, a.write_protection) != (
        b.uid,
        b.capacity,
        b.options,
        b.write_protection,
    ):
        raise ValueError("identity, capacity or options changed on the same board")
    if expected_uid is not None and a.uid != expected_uid:
        raise ValueError(f"expected UID {expected_uid:024X}, read {a.uid:024X}")
    if a.uid == c.uid:
        raise ValueError("control board has the same UID")
    return a, b, c


def _parse_uid(value: str) -> int:
    if re.fullmatch(rf"[0-9A-Fa-f]{{{2 * _UID_BYTES}}}", value) is None:
        raise argparse.ArgumentTypeError("expected 24 hexadecimal UID digits")
    return int(value, 16)


def main() -> None:
    """Report matching captures without claiming to observe resets or probe wiring."""
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("first", "repeat", "other"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--expected-uid", type=_parse_uid, help="recorded target UID, high word first"
    )
    args = parser.parse_args()
    try:
        readings = compare(
            args.first, args.repeat, args.other, expected_uid=args.expected_uid
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for name, item in zip(("first", "repeat", "other"), readings, strict=True):
        sys.stdout.write(
            f"{name} uid={item.uid:024X} capacity_KiB={item.capacity} "
            f"reset={item.reset:08X} obr={item.options:08X} "
            f"wpr={item.write_protection:08X}\n"
        )


if __name__ == "__main__":
    main()
