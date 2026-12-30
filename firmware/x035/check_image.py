"""Audit the linked G8R6 smoke image against the stock memory map."""

# ruff: noqa: INP001 — standalone Meson command

import os
import re
import struct
import subprocess
import sys
from pathlib import Path

# datasheets/CH32X035/notes/startup.md#link-and-entry
_WORD = 4
_FLASH = 62 * 1024
_RAM = 0x20000000
_TOP = _RAM + 20 * 1024
_STACK = 2048
_RESERVED = {1, 4, 6, 7, 10, 11, 13, 15, 19}
_RESET = 0x0040006F  # jal x0, +4
_MASK = 0x30047073  # csrci mstatus, 8
_FENCE_I = 0x0000100F
_SEED = 0x13579BDF
_STATIC_BYTES = (1 + 1 + 7) * _WORD  # seed, status and seven probe words
_LOAD_SEGMENTS = 2


def _check_elf(report: str) -> dict[str, int]:
    """Read GNU readelf output independently of the linker script."""
    for pattern in (
        r"Class:\s+ELF32",
        r"Machine:\s+RISC-V",
        r"Entry point address:\s+0x0",
        r"Flags:\s+0x1, RVC, soft-float ABI",
        r'Tag_RISCV_arch: "rv32i[\dp]+_m[\dp]+_a[\dp]+_c[\dp]+_zicsr[\dp]+.*"',
    ):
        if not re.search(rf"(?m)^\s*{pattern}$", report):
            raise ValueError(f"unexpected architecture or entry: {pattern}")
    return {
        name: int(value, 16)
        for value, name in re.findall(
            r"(?m)^\s*\d+: (\w+)\s+\d+ \w+\s+GLOBAL DEFAULT\s+\w+ (\w+)$",
            report,
        )
    }


def _check_loads(report: str, elf: bytes, image: bytes, load: int) -> None:
    """Check both ELF segments against the raw flash bytes, including data."""
    segments = [
        tuple(int(field, 16) for field in row.split()[1:6])
        for row in report.splitlines()
        if row.lstrip().startswith("LOAD ")
    ]
    if len(segments) != _LOAD_SEGMENTS:
        raise ValueError("expected text and data load segments")
    text, data = segments
    if text[1:] != (0, 0, load, load) or data[1:] != (_RAM, load, _WORD, _STATIC_BYTES):
        raise ValueError("unexpected smoke image load ranges")
    for offset, _, start, size, _ in (text, data):
        if offset + size > len(elf) or start + size > len(image):
            raise ValueError("load segment extends beyond artifact")
        if elf[offset : offset + size] != image[start : start + size]:
            raise ValueError("ELF and binary disagree")


def _check_entry(image: bytes, symbols: dict[str, int]) -> None:
    """Check both documented power-up entry paths."""
    if len(image) < 3 * _WORD or len(image) > _FLASH:
        raise ValueError("unexpected user flash image size")
    if symbols["x035_reset"] != _WORD or symbols["x035_entry"]:
        raise ValueError("unexpected user flash layout")
    if struct.unpack_from("<I", image)[0] != _RESET:
        raise ValueError("first instruction must jump to reset")
    if struct.unpack_from("<II", image, _WORD) != (_MASK, _FENCE_I):
        raise ValueError("reset must mask interrupts and synchronize")


def _check_image(image: bytes, symbols: dict[str, int]) -> None:
    """Pin the reset sequence, vector contents and initialized RAM load copy."""
    _check_entry(image, symbols)
    base = symbols["x035_vectors"]
    trap = symbols["x035_trap"]
    if base % 256 or base + 55 * _WORD + _WORD > len(image):
        raise ValueError("truncated vector table or initialized data")
    if not 0 < trap < base or not 0 < symbols["x035_smoke"] < base:
        raise ValueError("unexpected code or vector address")
    entry, *handlers = struct.unpack_from("<55I", image, base)
    if entry != symbols["x035_entry"]:
        raise ValueError("vector zero must point to the entry")
    for slot, address in enumerate(handlers, start=1):
        if address != (0 if slot in _RESERVED else trap):
            raise ValueError(f"wrong X035 vector at slot {slot}")
    load = symbols["data_load"]
    if load != base + 55 * 4 or image[load:] != struct.pack("<I", _SEED):
        raise ValueError("missing or misplaced initialized data")
    expected = {
        "data_begin": _RAM,
        "data_end": _RAM + 4,
        "bss_begin": _RAM + 4,
        "bss_end": _RAM + _STATIC_BYTES,
        "stack_bottom": _TOP - _STACK,
        "stack_top": _TOP,
    }
    for name, value in expected.items():
        if symbols[name] != value:
            raise ValueError(f"unexpected address of {name}")


def main() -> None:
    """Inspect the final artifacts after objcopy."""
    tool, elf, binary = sys.argv[1:]
    report = subprocess.check_output(  # noqa: S603 — Meson resolves readelf
        [tool, "-WhAls", elf], text=True, env={**os.environ, "LC_ALL": "C"}
    )
    symbols = _check_elf(report)
    image = Path(binary).read_bytes()
    _check_image(image, symbols)
    _check_loads(report, Path(elf).read_bytes(), image, symbols["data_load"])
    ram = symbols["bss_end"] - symbols["data_begin"]
    stack = symbols["stack_top"] - symbols["stack_bottom"]
    sys.stdout.write(f"flash {len(image)} B, static RAM {ram} B, stack {stack} B\n")


if __name__ == "__main__":
    main()
