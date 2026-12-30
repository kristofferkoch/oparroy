import struct
import sys
from pathlib import Path

import pytest

from oparroy.x035_readback import compare, main, read_capture

_UID = bytes.fromhex("01 02 03 04 05 06 07 08 09 0a 0b 00")
_WORDS = (0x08000000, 0x1A, 0xFFFFFFFF, 62)


def _save(path: Path, uid: bytes = _UID, words: tuple[int, ...] = _WORDS) -> Path:
    path.mkdir(exist_ok=True)
    reset, options, protection, capacity = words
    files = {
        "status.bin": bytes.fromhex("50 03 0d 60"),
        "snapshot.bin": struct.pack("<4I", *words) + uid,
        "reset.bin": struct.pack("<I", reset),
        "options.bin": struct.pack("<II", options, protection),
        "capacity.bin": struct.pack("<H", capacity),
        "uid.bin": uid,
    }
    for name, data in files.items():
        (path / name).write_bytes(data)
    return path


@pytest.mark.parametrize("word", range(7))
def test_each_snapshot_word(tmp_path: Path, word: int) -> None:
    path = _save(tmp_path) / "snapshot.bin"
    data = bytearray(path.read_bytes())
    data[4 * word] ^= 1
    path.write_bytes(data)
    with pytest.raises(ValueError, match="disagree"):
        read_capture(tmp_path)


@pytest.mark.parametrize(
    "name", ["status", "snapshot", "reset", "options", "capacity", "uid"]
)
def test_exact_reads(tmp_path: Path, name: str) -> None:
    path = _save(tmp_path) / f"{name}.bin"
    data = path.read_bytes()
    for invalid in (data[:-1], data + b"0"):
        path.write_bytes(invalid)
        with pytest.raises(ValueError, match="expected"):
            read_capture(tmp_path)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        read_capture(tmp_path)


def test_bad_markers(tmp_path: Path) -> None:
    (_save(tmp_path) / "status.bin").write_bytes(bytes(4))
    with pytest.raises(ValueError, match="marker"):
        read_capture(tmp_path)
    for uid in (bytes(12), b"\xff" * 12):
        with pytest.raises(ValueError, match="inconclusive"):
            read_capture(_save(tmp_path, uid))
    for capacity in (0, 65535):
        with pytest.raises(ValueError, match="inconclusive"):
            read_capture(_save(tmp_path, words=(*_WORDS[:3], capacity)))
    with pytest.raises(ValueError, match="complement"):
        read_capture(_save(tmp_path, words=(_WORDS[0], 1, *_WORDS[2:])))


def test_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    a = _save(tmp_path / "a")
    b = _save(tmp_path / "b", words=(0x10000000, *_WORDS[1:]))
    c = _save(tmp_path / "c", uid=_UID[:-1] + b"\x01")
    monkeypatch.setattr(sys, "argv", ["readback", str(a), str(b), str(c)])
    main()
    lines = capsys.readouterr().out.splitlines()
    assert (
        lines[0] == "first uid=000B0A090807060504030201 capacity_KiB=62 "
        "reset=08000000 obr=0000001A wpr=FFFFFFFF"
    )
    assert "reset=10000000" in lines[1]
    assert "uid=010B0A090807060504030201" in lines[2]
    with pytest.raises(ValueError, match="separate capture"):
        compare(a, a, c)
    with pytest.raises(ValueError, match="same UID"):
        compare(a, b, a)
    with pytest.raises(ValueError, match="changed"):
        compare(a, c, _save(tmp_path / "d", uid=_UID[:-1] + b"\x02"))
    for i in range(1, 4):
        words = list(_WORDS)
        words[i] ^= 2
        with pytest.raises(ValueError, match="changed"):
            compare(a, _save(b, words=tuple(words)), c)
    with pytest.raises(SystemExit):
        main()
    assert not capsys.readouterr().out


def test_expected_uid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cold = _save(tmp_path / "cold")
    warm = _save(tmp_path / "warm", words=(0x10000000, *_WORDS[1:]))
    other = _save(tmp_path / "other", uid=_UID[:-1] + b"\x01")
    args = ["readback", str(cold), str(warm), str(other), "--expected-uid"]
    monkeypatch.setattr(sys, "argv", [*args, "000b0a090807060504030201"])
    main()
    output = capsys.readouterr().out
    assert "first uid=000B0A090807060504030201" in output
    assert "repeat uid=000B0A090807060504030201" in output

    for value, error in (
        ("010B0A090807060504030201", "expected UID 010B0A090807060504030201"),
        ("00", "expected 24 hexadecimal UID digits"),
        ("000g0a090807060504030201", "expected 24 hexadecimal UID digits"),
    ):
        monkeypatch.setattr(sys, "argv", [*args, value])
        with pytest.raises(SystemExit):
            main()
        captured = capsys.readouterr()
        assert error in captured.err
        assert not captured.out
