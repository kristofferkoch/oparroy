"""Reject malformed G8R6 image artifacts before flashing."""

import struct

import pytest

from firmware.x035 import check_image


def _valid_reset_image() -> bytes:
    return struct.pack("<III", 0x0040006F, 0x30047073, 0x0000100F)


def _valid_load_report() -> str:
    return "LOAD 0x0 0x0 0x0 0x100 0x100\nLOAD 0x100 0x20000000 0x100 0x4 0x24"


def test_accepts_matching_elf_and_binary_loads() -> None:
    artifact = bytes(range(256)) + bytes(4)
    elf = image = artifact
    check_image._check_loads(_valid_load_report(), elf, image, 0x100)  # noqa: SLF001


def test_rejects_short_image_before_unpacking_reset_words() -> None:
    with pytest.raises(ValueError, match="image size"):
        check_image._check_entry(b"\x6f", {"x035_reset": 4, "x035_entry": 0})  # noqa: SLF001


def test_rejects_truncated_vector_table() -> None:
    image = bytearray(479)
    image[:12] = _valid_reset_image()
    symbols = {
        "x035_reset": 4,
        "x035_entry": 0,
        "x035_vectors": 256,
        "x035_trap": 16,
        "x035_smoke": 32,
    }
    with pytest.raises(ValueError, match="truncated vector table"):
        check_image._check_image(bytes(image), symbols)  # noqa: SLF001


def test_rejects_load_segment_past_elf() -> None:
    report = _valid_load_report()
    with pytest.raises(ValueError, match="extends beyond artifact"):
        check_image._check_loads(report, bytes(0x103), bytes(0x104), 0x100)  # noqa: SLF001


def test_rejects_load_segment_past_binary() -> None:
    report = _valid_load_report()
    with pytest.raises(ValueError, match="extends beyond artifact"):
        check_image._check_loads(report, bytes(0x104), bytes(0x103), 0x100)  # noqa: SLF001


def test_rejects_missing_load_segment() -> None:
    with pytest.raises(ValueError, match="text and data load segments"):
        check_image._check_loads("LOAD 0x0 0x0 0x0 0x0 0x0", b"", b"", 0)  # noqa: SLF001


def test_matching_truncated_slices_do_not_prove_load_integrity() -> None:
    short = bytes(0x103)
    with pytest.raises(ValueError, match="extends beyond artifact"):
        check_image._check_loads(_valid_load_report(), short, short, 0x100)  # noqa: SLF001
