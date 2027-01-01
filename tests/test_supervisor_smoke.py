"""Exercise the supervisor USB client without a USB device."""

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
    bitmap: bytes = b"\x7e",
) -> None:
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: bitmap)

    def exchange(_handle: object, message: bytes) -> bytes:
        assert bitmap == b"\x7e"
        assert message == b"\x03\xf4\x01" + _TAG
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


def _run_power(
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    states: list[int],
    *,
    ack_state: int = 1,
) -> list[bytes]:
    sent: list[bytes] = []
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: b"\x7e")

    def exchange(_handle: object, message: bytes) -> bytes:
        sent.append(message)
        if message[0] == supervisor_smoke.POWER_STATUS:
            return bytes([supervisor_smoke.POWER_STATUS, states.pop(0)])
        return bytes([message[0], ack_state])

    monkeypatch.setattr(supervisor_smoke, "exchange", exchange)
    supervisor_smoke.power(
        cast("supervisor_smoke.usb1.USBDeviceHandle", object()), action
    )
    return sent


def test_power_start_uses_500ma_once_and_polls_running(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sent = _run_power(monkeypatch, "start", [1, 2])
    assert sent == [b"\x04\xf4\x01", b"\x05", b"\x05"]
    assert capsys.readouterr().out == "Power state running\n"


def test_power_stop_polls_until_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _run_power(monkeypatch, "stop", [4, 5], ack_state=4)
    assert sent == [b"\x06", b"\x05", b"\x05"]


def test_power_stop_while_waiting_is_a_safe_noop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _run_power(monkeypatch, "stop", [], ack_state=0) == [b"\x06"]


def test_power_status_sends_no_other_command(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run_power(monkeypatch, "status", [0]) == [b"\x05"]


@pytest.mark.parametrize("bitmap", [b"", b"\x20", b"\x40"])
def test_power_requires_advertised_commands(
    monkeypatch: pytest.MonkeyPatch, bitmap: bytes
) -> None:
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: bitmap)
    monkeypatch.setattr(
        supervisor_smoke,
        "exchange",
        lambda *_args: pytest.fail("sent unadvertised power command"),
    )
    with pytest.raises(ValueError, match="does not advertise power"):
        supervisor_smoke.power(
            cast("supervisor_smoke.usb1.USBDeviceHandle", object()), "start"
        )


@pytest.mark.parametrize("reply", [b"\xff", b"\x05", b"\x04\x01", b"\x05\x06"])
def test_power_rejects_invalid_status_reply(
    monkeypatch: pytest.MonkeyPatch, reply: bytes
) -> None:
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: b"\x7e")
    monkeypatch.setattr(supervisor_smoke, "exchange", lambda *_args: reply)
    with pytest.raises(ValueError, match="unexpected power reply"):
        supervisor_smoke.power(
            cast("supervisor_smoke.usb1.USBDeviceHandle", object()), "status"
        )


def test_power_fault_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: b"\x7e")
    monkeypatch.setattr(supervisor_smoke, "exchange", lambda *_args: b"\x05\x03")
    with pytest.raises(ValueError, match="reported fault"):
        supervisor_smoke.power(
            cast("supervisor_smoke.usb1.USBDeviceHandle", object()), "status"
        )


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--scan", "--allow-500ma"], "SCAN requires --serial"),
        (["--scan", "--serial", "fixture"], "SCAN requires --allow-500ma"),
        (["--expect-scan-echo", "--serial", "fixture"], "SCAN requires --allow-500ma"),
        (["--allow-500ma"], "--allow-500ma requires"),
        (["--power", "status"], "--power requires --serial"),
        (["--power", "start", "--serial", "fixture"], "requires --allow-500ma"),
    ],
)
def test_power_cli_guards_before_opening_usb(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    error: str,
) -> None:
    monkeypatch.setattr("sys.argv", ["supervisor_smoke.py", *argv])
    monkeypatch.setattr(
        supervisor_smoke.usb1,
        "USBContext",
        lambda: pytest.fail("opened USB before validating CLI arguments"),
    )
    with pytest.raises(SystemExit) as exc:
        supervisor_smoke.main()
    assert exc.value.code
    assert error in capsys.readouterr().err


def test_power_timeout_does_not_repeat_start(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[bytes] = []
    monkeypatch.setattr(supervisor_smoke, "discover", lambda _handle: b"\x7e")
    monkeypatch.setattr(supervisor_smoke, "POWER_TIMEOUT_SECONDS", 0)

    def pending(_handle: object, message: bytes) -> bytes:
        sent.append(message)
        return message[:1] + b"\x01"

    monkeypatch.setattr(supervisor_smoke, "exchange", pending)
    with pytest.raises(TimeoutError, match="timed out in state starting"):
        supervisor_smoke.power(
            cast("supervisor_smoke.usb1.USBDeviceHandle", object()), "start"
        )
    assert sent == [b"\x04\xf4\x01", b"\x05"]


@pytest.mark.parametrize(("action", "state"), [("start", 5), ("stop", 1)])
def test_reject_unexpected_power_ack(
    monkeypatch: pytest.MonkeyPatch, action: str, state: int
) -> None:
    with pytest.raises(ValueError, match="acknowledgment"):
        _run_power(monkeypatch, action, [], ack_state=state)
