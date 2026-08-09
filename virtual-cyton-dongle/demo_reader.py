"""Cliente minimo para verificar el dongle virtual sin dependencias externas."""

from __future__ import annotations

import os
import argparse
import sys
import termios
import tty

from virtual_cyton.protocol import PACKET_SIZE, START_BYTE, decode_packet


def read_exact(fd: int, size: int) -> bytes:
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
        pending_lower: tuple[int, list[int]] | None = None
        shown = 0
        while shown < 20:
            while read_exact(fd, 1)[0] != START_BYTE:
                pass
            number, channels, accel = decode_packet(bytes((START_BYTE,)) + read_exact(fd, PACKET_SIZE - 1))
            if not args.daisy:
                print(f"muestra={number:3d} ch1={channels[0]:7d} ch2={channels[1]:7d} accel={accel}")
                shown += 1
            elif number & 1:
                pending_lower = (number, channels)
            elif pending_lower is not None and number == (pending_lower[0] + 1) & 0xFF:
                all_channels = pending_lower[1] + channels
                print(
                    f"muestra16={shown:3d} ch1={all_channels[0]:7d} "
                    f"ch8={all_channels[7]:7d} ch9={all_channels[8]:7d} "
                    f"ch16={all_channels[15]:7d} accel={accel}"
                )
                pending_lower = None
                shown += 1
    finally:
        os.write(fd, b"s")
        os.close(fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
