"""Dongle Cyton virtual basado en un pseudo-terminal de Linux/macOS."""

from __future__ import annotations

import argparse
import errno
import os
import pty
import selectors
import signal
import sys
import termios
import time
import tty

from .protocol import SIGNAL_PROFILES, SAMPLE_RATE, build_daisy_packet, build_packet


class VirtualCyton:
    def __init__(
        self,
        autostart: bool = False,
        board: str = "cyton",
        gui_compatible: bool = False,
        signal_profile: str = "realistic",
    ) -> None:
        if board not in ("cyton", "daisy"):
            raise ValueError("board debe ser 'cyton' o 'daisy'")
        if signal_profile not in SIGNAL_PROFILES:
            raise ValueError(f"Perfil desconocido: {signal_profile}")
        self.master_fd, self.slave_fd = pty.openpty()
        tty.setraw(self.slave_fd, termios.TCSANOW)
        os.set_blocking(self.master_fd, False)
        self.port = os.ttyname(self.slave_fd)
        self.gui_link: str | None = None
        if gui_compatible:
            self.gui_link = f"/tmp/virtual-cyton-{os.getuid()}"
            temporary_link = f"{self.gui_link}.{os.getpid()}"
            os.symlink(self.port, temporary_link)
            os.replace(temporary_link, self.gui_link)
        self.streaming = autostart
        self.running = True
        self.board = board
        self.signal_profile = signal_profile
        # Daisy empieza impar: CH1-CH8 (impar) y luego CH9-CH16 (par).
        self.sample_index = 1 if board == "daisy" else 0

    def write_to_port(self, data: bytes) -> bool:
        """Escribe sin bloquear; descarta datos si ningun lector consume el PTY."""
        try:
            os.write(self.master_fd, data)
            return True
        except BlockingIOError:
            return False
        except OSError as exc:
            if exc.errno == errno.EIO:
                return False
            raise

    def handle_commands(self, data: bytes) -> None:
        for command in data:
            if command == ord("b"):
                self.streaming = True
            elif command == ord("s"):
                self.streaming = False
            elif command == ord("v"):
                self.streaming = False
                self.write_to_port(b"OpenBCI V3 Simulator$$$")
            elif command == ord("?"):
                description = (
                    b"Cyton+Daisy virtual: 16 canales, 125 Hz$$$"
                    if self.board == "daisy"
                    else b"Cyton virtual: 8 canales, 250 Hz$$$"
                )
                self.write_to_port(description)

    def run(self) -> None:
        selector = selectors.DefaultSelector()
        selector.register(self.master_fd, selectors.EVENT_READ)
        stdin_fd: int | None = None
        if sys.stdin.isatty():
            stdin_fd = sys.stdin.fileno()
            selector.register(stdin_fd, selectors.EVENT_READ)
        interval = 1 / SAMPLE_RATE
        next_sample = time.monotonic()

        while self.running:
            now = time.monotonic()
            timeout = max(0.0, min(0.05, next_sample - now)) if self.streaming else 0.05
            for key, _ in selector.select(timeout):
                try:
                    commands = os.read(key.fd, 4096)
                    self.handle_commands(commands)
                    if key.fd == stdin_fd:
                        if b"b" in commands:
                            print("Streaming iniciado.", file=sys.stderr)
                        if b"s" in commands:
                            print("Streaming detenido.", file=sys.stderr)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise

            now = time.monotonic()
            if self.streaming and now >= next_sample:
                packet = (
                    build_daisy_packet(self.sample_index, profile=self.signal_profile)
                    if self.board == "daisy"
                    else build_packet(self.sample_index, profile=self.signal_profile)
                )
                self.write_to_port(packet)
                self.sample_index += 1
                next_sample += interval
                if next_sample < now - interval:
                    next_sample = now + interval
            elif not self.streaming:
                next_sample = now + interval

    def close(self) -> None:
        self.running = False
        os.close(self.master_fd)
        os.close(self.slave_fd)
        if self.gui_link is not None:
            try:
                if os.path.islink(self.gui_link) and os.readlink(self.gui_link) == self.port:
                    os.unlink(self.gui_link)
            except FileNotFoundError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Simula un dongle OpenBCI Cyton")
    parser.add_argument("--autostart", action="store_true", help="emite sin esperar el comando 'b'")
    parser.add_argument(
        "--board",
        choices=("cyton", "daisy"),
        default="cyton",
        help="cyton: 8 canales a 250 Hz; daisy: 16 canales a 125 Hz",
    )
    parser.add_argument(
        "--gui-compatible",
        action="store_true",
        help="publica el PTY mediante el puente estable /dev/ttyUSB99",
    )
    parser.add_argument(
        "--signal-profile",
        choices=SIGNAL_PROFILES,
        default="realistic",
        help="realistic: EEG mixto con artefactos; basic: senos simples originales",
    )
    args = parser.parse_args()
    device = VirtualCyton(
        autostart=args.autostart,
        board=args.board,
        gui_compatible=args.gui_compatible,
        signal_profile=args.signal_profile,
    )

    def stop(_signum: int, _frame: object) -> None:
        device.running = False

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    print(device.port, flush=True)
    if args.gui_compatible:
        print("Puerto para OpenBCI GUI: /dev/ttyUSB99", flush=True)
    print(
        f"Dongle virtual {args.board} ({args.signal_profile}) activo. "
        "Escribe 'b' + Enter para iniciar "
        "y 's' + Enter para parar.",
        file=sys.stderr,
    )
    try:
        device.run()
    finally:
        device.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
