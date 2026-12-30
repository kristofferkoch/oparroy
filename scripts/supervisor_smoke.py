"""Exercise the supervisor bulk protocol on one attached Pico."""
# ruff: noqa: INP001 - standalone bench script

import argparse
import ctypes
import os
import re
import sys
from contextlib import closing

import usb1

PACKET = 64
LIMIT = 1024
TIMEOUT_MS = 2000
MAGIC_VERSION = b"OPARROY\x02"
MAX_BITMAP_BYTES = 32
SCAN_COMMAND = 0x03
SCAN_PATTERN = bytes.fromhex("00 00 a5 5a 01 80 33 cc 11 22 44 88 81")
SCAN_REPLY_SIZE = 1 + 2 * len(SCAN_PATTERN) + 1


def discover(handle: usb1.USBDeviceHandle) -> bytes:
    """Verify the EP0 signature before sending any bulk or reset request."""
    reply = handle.controlRead(0xC0, 0, 0, 0, PACKET, TIMEOUT_MS)
    if not reply.startswith(MAGIC_VERSION):
        raise ValueError(f"unexpected supervisor signature {reply!r}")
    bitmap = bytes(reply[len(MAGIC_VERSION) :])
    if len(bitmap) > MAX_BITMAP_BYTES:
        raise ValueError("oversized bulk request bitmap")
    return bitmap


def exchange(handle: usb1.USBDeviceHandle, message: bytes) -> bytes:
    """Write one delimited message and leave room for the final IN ZLP."""
    if handle.bulkWrite(1, message, TIMEOUT_MS) != len(message):
        raise OSError("short bulk write")
    if len(message) % PACKET == 0 and handle.bulkWrite(1, b"", TIMEOUT_MS):
        raise OSError("unexpected data in ZLP")
    return handle.bulkRead(0x81, LIMIT + PACKET, TIMEOUT_MS)


def scan(handle: usb1.USBDeviceHandle, *, expect_echo: bool = False) -> None:
    """Check one disarmed scan and report both raw passes."""
    supported = int.from_bytes(discover(handle), "little")
    if not supported & (1 << SCAN_COMMAND):
        raise ValueError("supervisor does not advertise SCAN 0x03")
    if SCAN_PATTERN[:2] != b"\x00\x00" or SCAN_PATTERN[-1] & 0x04:
        raise ValueError("invalid disarmed scan pattern")

    reply = exchange(handle, bytes([SCAN_COMMAND]) + SCAN_PATTERN)
    if len(reply) != SCAN_REPLY_SIZE or reply[0] != SCAN_COMMAND:
        raise ValueError(f"unexpected scan reply {reply!r}")
    first = reply[1 : 1 + len(SCAN_PATTERN)]
    second = reply[1 + len(SCAN_PATTERN) : -1]
    comparison = reply[-1]
    expected_comparison = int(second == SCAN_PATTERN)
    if comparison != expected_comparison:
        raise ValueError("scan comparison disagrees with the requested pattern")
    if expect_echo and second != SCAN_PATTERN:
        raise ValueError("scan echo mismatch")
    sys.stdout.write(
        f"Scan pass 1 {first.hex()}\nScan pass 2 {second.hex()}\n"
        f"Scan comparison {'match' if comparison else 'mismatch'}\n"
    )


def smoke(handle: usb1.USBDeviceHandle) -> None:
    """Check identity, both sides of packet boundaries and error recovery."""
    mask = int.from_bytes(discover(handle), "little")
    supported = [n for n in range(mask.bit_length()) if mask & (1 << n)]
    if not {1, 2}.issubset(supported):
        raise ValueError(f"missing smoke commands in {supported!r}")
    types = " ".join(f"{n:02x}" for n in supported)
    sys.stdout.write(f"Bulk request types {types}\n")
    info = exchange(handle, b"\x01")
    if not re.fullmatch(rb"\x01[0-9a-f]{64}", info):
        raise ValueError(f"unexpected identity {info!r}")
    sys.stdout.write(f"Supervisor build {info[1:].decode('ascii')}\n")
    for size in (1, 63, 64, 64, 65, 127, 128, 129, LIMIT, LIMIT):
        message = b"\x02" + bytes(i % 256 for i in range(size - 1))
        if exchange(handle, message) != message:
            raise ValueError(f"echo mismatch at {size} bytes")
    for invalid in (b"\x01extra", b"\xff", b"\x02" + bytes(LIMIT)):
        if exchange(handle, invalid) != b"\xff":
            raise ValueError("expected error reply")
    if exchange(handle, b"\x01") != info:
        raise ValueError("lost framing after invalid request")


def main() -> None:
    """Run the smoke test or issue a recovery request independent of bulk."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", choices=("run", "bootsel"))
    parser.add_argument("--serial")
    parser.add_argument(
        "--scan", action="store_true", help="exercise disarmed SCAN 0x03"
    )
    parser.add_argument(
        "--expect-scan-echo",
        action="store_true",
        help="require the fixture to echo the pattern on the second pass",
    )
    args = parser.parse_args()
    if args.reset and (args.scan or args.expect_scan_echo):
        parser.error("--reset cannot be combined with --scan")
    if path := os.getenv("LIBUSB_PATH"):
        usb1.loadLibrary(ctypes.CDLL(path))
    with usb1.USBContext() as context:
        # Shared ID for in-house testing only. Never manufacture, sell or
        # redistribute devices with it. See https://pid.codes/1209/0001/
        devices = [
            device
            for device in context.getDeviceIterator()
            if (device.getVendorID(), device.getProductID()) == (0x1209, 0x0001)
            and device.getProduct() == "oparroy supervisor"
            and (args.serial is None or device.getSerialNumber() == args.serial)
        ]
        if len(devices) != 1:
            parser.error(f"expected one supervisor, found {len(devices)}")
        with closing(devices[0].open()) as handle:
            handle.claimInterface(0)
            if args.reset:
                mode = int(args.reset == "bootsel")
                supported = discover(handle)
                reply = handle.controlRead(0xC0, 1, mode, 0, PACKET, TIMEOUT_MS)
                if reply != MAGIC_VERSION + supported:
                    raise ValueError(f"unexpected reset reply {reply!r}")
            else:
                smoke(handle)
                if args.scan or args.expect_scan_echo:
                    scan(handle, expect_echo=args.expect_scan_echo)
                sys.stdout.write("Bulk smoke passed\n")


if __name__ == "__main__":
    main()
