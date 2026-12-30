"""Exercise the supervisor scan client without a USB device."""

from typing import cast

import pytest

from scripts import supervisor_smoke

_TAG = bytes.fromhex("00 00 a5 5a 01 80 33 cc 11 22 44 88 81")
_ZERO = bytes(13)


def _run_scan(
    monkeypatch: pytest.MonkeyPatch,
    reply: bytes,
    *,
    expect_echo: bool = False,
    bitmap: bytes = b"\x0e",
) -> None:
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: bitmap)

    def exchange(_handle: object, message: bytes) -> bytes:
        assert bitmap == b"\x0e"
        assert message == b"\x03" + _TAG
        return reply

    monkeypatch.setattr(supervisor_smoke, "exchange", exchange)
    supervisor_smoke.scan(
        cast("supervisor_smoke.usb1.USBDeviceHandle", object()),
        expect_echo=expect_echo,
    )


def test_fixture_echo_uses_second_pass_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _run_scan(monkeypatch, b"\x03" + _ZERO + _TAG + b"\x01", expect_echo=True)
    output = capsys.readouterr().out
    assert f"Scan pass 1 {_ZERO.hex()}" in output
    assert f"Scan pass 2 {_TAG.hex()}" in output
    assert "Scan comparison match" in output


def test_constant_capture_only_fails_in_echo_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    reply = b"\x03" + _ZERO + _ZERO + b"\x00"
    _run_scan(monkeypatch, reply)
    assert "Scan comparison mismatch" in capsys.readouterr().out
    with pytest.raises(ValueError, match="echo mismatch"):
        _run_scan(monkeypatch, reply, expect_echo=True)


@pytest.mark.parametrize(
    "reply",
    [
        b"\xff",
        b"\x03" + _ZERO + _TAG,
        b"\x02" + _ZERO + _TAG + b"\x01",
        b"\x03" + _ZERO + _TAG + b"\x00",
        b"\x03" + _TAG + _ZERO + b"\x01",
        b"\x03" + _TAG + _TAG + b"\x02",
    ],
)
def test_scan_rejects_invalid_replies(
    monkeypatch: pytest.MonkeyPatch, reply: bytes
) -> None:
    with pytest.raises(ValueError, match=r"unexpected scan reply|comparison disagrees"):
        _run_scan(monkeypatch, reply)


def test_scan_requires_advertised_command(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="does not advertise SCAN"):
        _run_scan(monkeypatch, b"", bitmap=b"\x06")
