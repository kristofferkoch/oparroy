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


def exchange(handle: usb1.USBDeviceHandle, message: bytes) -> bytes:
    """Write one delimited message and leave room for the final IN ZLP."""
    if handle.bulkWrite(1, message, TIMEOUT_MS) != len(message):
        raise OSError("short bulk write")
    if len(message) % PACKET == 0 and handle.bulkWrite(1, b"", TIMEOUT_MS):
        raise OSError("unexpected data in ZLP")
    return handle.bulkRead(0x81, LIMIT + PACKET, TIMEOUT_MS)


def smoke(handle: usb1.USBDeviceHandle) -> None:
    """Check identity, both sides of packet boundaries and error recovery."""
    info = exchange(handle, b"\x01")
    if not re.fullmatch(rb"\x01[0-9a-f]{64}", info):
        raise ValueError(f"unexpected identity {info!r}")
    sys.stdout.write(f"Supervisor build {info[1:].decode('ascii')}\n")
    for size in (1, 63, 64, 64, 65, 127, 128, 129, LIMIT, LIMIT):
        message = b"\x02" + bytes(i % 256 for i in range(size - 1))
        if exchange(handle, message) != message:
            raise ValueError(f"echo mismatch at {size} bytes")
    for invalid in (b"\x01extra", b"\x03", b"\x02" + bytes(LIMIT)):
        if exchange(handle, invalid) != b"\xff":
            raise ValueError("expected error reply")
    if exchange(handle, b"\x01") != info:
        raise ValueError("lost framing after invalid request")


def main() -> None:
    """Run the smoke test or issue a recovery request independent of bulk."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", choices=("run", "bootsel"))
    parser.add_argument("--serial")
    args = parser.parse_args()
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
                handle.controlWrite(0x40, 1, mode, 0, b"", TIMEOUT_MS)
            else:
                smoke(handle)
                sys.stdout.write("Bulk smoke passed\n")


if __name__ == "__main__":
    main()
