"""Cliente minimo para verificar el dongle virtual sin dependencias externas."""

from __future__ import annotations

import os
import argparse
import sys
import termios
import tty

from virtual_cyton.protocol import PACKET_SIZE, START_BYTE, decodePacket


def readExact(fd: int, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        data.extend(os.read(fd, size - len(data)))
    return bytes(data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Lee el dongle Cyton virtual")
    parser.add_argument("port", help="puerto virtual, por ejemplo /dev/pts/5")
    parser.add_argument("--daisy", action="store_true", help="reconstruye 16 canales")
    args = parser.parse_args()
    fd = os.open(args.port, os.O_RDWR | os.O_NOCTTY)
    tty.setraw(fd, termios.TCSANOW)
    os.write(fd, b"b")
    try:
        pendingLower: tuple[int, list[int]] | None = None
        shown = 0
        while shown < 20:
            while readExact(fd, 1)[0] != START_BYTE:
                pass
            number, channels, accel = decodePacket(bytes((START_BYTE,)) + readExact(fd, PACKET_SIZE - 1))
            if not args.daisy:
                print(f"muestra={number:3d} ch1={channels[0]:7d} ch2={channels[1]:7d} accel={accel}")
                shown += 1
            elif number & 1:
                pendingLower = (number, channels)
            elif pendingLower is not None and number == (pendingLower[0] + 1) & 0xFF:
                allChannels = pendingLower[1] + channels
                print(
                    f"muestra16={shown:3d} ch1={allChannels[0]:7d} "
                    f"ch8={allChannels[7]:7d} ch9={allChannels[8]:7d} "
                    f"ch16={allChannels[15]:7d} accel={accel}"
                )
                pendingLower = None
                shown += 1
    finally:
        os.write(fd, b"s")
        os.close(fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
