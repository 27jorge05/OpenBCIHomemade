"""High-throughput multi-output Cyton/Daisy serial simulator."""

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
from dataclasses import dataclass

from .configuration import SignalParameters, SimulationConfiguration
from .protocol import SAMPLE_RATE, buildDaisyPacket, buildPacket


@dataclass(frozen=True)
class PublishedPort:
    index: int
    portName: str
    stableLink: str | None


@dataclass
class SimulatorMetrics:
    generatedPackets: int = 0
    droppedWrites: int = 0
    maximumSchedulerLagSeconds: float = 0.0


class SerialEndpoint:
    def __init__(self, index: int, stableLink: str | None = None) -> None:
        self.index = index
        self.masterFd, self.slaveFd = pty.openpty()
        tty.setraw(self.slaveFd, termios.TCSANOW)
        os.set_blocking(self.masterFd, False)
        self.portName = os.ttyname(self.slaveFd)
        self.stableLink = stableLink
        if stableLink is not None:
            temporaryLink = f"{stableLink}.{os.getpid()}"
            os.symlink(self.portName, temporaryLink)
            os.replace(temporaryLink, stableLink)

    def write(self, data: bytes) -> bool:
        try:
            os.write(self.masterFd, data)
            return True
        except BlockingIOError:
            return False
        except OSError as error:
            if error.errno == errno.EIO:
                return False
            raise

    def close(self) -> None:
        if self.stableLink is not None:
            try:
                if os.path.islink(self.stableLink) and os.readlink(self.stableLink) == self.portName:
                    os.unlink(self.stableLink)
            except FileNotFoundError:
                pass
        os.close(self.masterFd)
        os.close(self.slaveFd)


class VirtualCyton:
    """Owns one deterministic generator and copies every packet to N PTYs."""

    def __init__(
        self,
        autostart: bool = False,
        board: str = "cyton",
        guiCompatible: bool = False,
        signalProfile: str = "realistic",
        outputCount: int = 1,
        speedMultiplier: float = 1.0,
        signalParameters: SignalParameters | None = None,
        configuration: SimulationConfiguration | None = None,
    ) -> None:
        self.configuration = configuration or SimulationConfiguration(
            boardName=board,
            signalProfile=signalProfile,
            outputCount=outputCount,
            speedMultiplier=speedMultiplier,
            autostart=autostart,
            signalParameters=signalParameters or SignalParameters(),
        )
        userId = os.getuid()
        self.endpoints = []
        for index in range(self.configuration.outputCount):
            stableLink = f"/tmp/virtual-cyton-{userId}-{index + 1}" if guiCompatible else None
            self.endpoints.append(SerialEndpoint(index, stableLink))
        self.masterFd = self.endpoints[0].masterFd
        self.slaveFd = self.endpoints[0].slaveFd
        self.port = self.endpoints[0].portName
        self.guiLink = f"/tmp/virtual-cyton-{userId}" if guiCompatible else None
        if self.guiLink is not None:
            temporaryLink = f"{self.guiLink}.{os.getpid()}"
            os.symlink(self.port, temporaryLink)
            os.replace(temporaryLink, self.guiLink)
        self.streaming = self.configuration.autostart
        self.running = True
        self.board = self.configuration.boardName
        self.signalProfile = self.configuration.signalProfile
        self.sampleIndex = 1 if self.board == "daisy" else 0
        self.metrics = SimulatorMetrics()

    @property
    def publishedPorts(self) -> tuple[PublishedPort, ...]:
        return tuple(
            PublishedPort(endpoint.index, endpoint.portName, endpoint.stableLink)
            for endpoint in self.endpoints
        )

    def writeToPorts(self, data: bytes) -> bool:
        wroteToAny = False
        for endpoint in self.endpoints:
            if endpoint.write(data):
                wroteToAny = True
            else:
                self.metrics.droppedWrites += 1
        return wroteToAny

    def handleCommands(self, data: bytes) -> None:
        for command in data:
            if command == ord("b"):
                self.streaming = True
            elif command == ord("s"):
                self.streaming = False
            elif command == ord("v"):
                self.streaming = False
                self.writeToPorts(b"OpenBCI V3 Simulator$$$")
            elif command == ord("?"):
                description = (
                    b"Cyton+Daisy virtual: 16 canales, 125 Hz$$$"
                    if self.board == "daisy"
                    else b"Cyton virtual: 8 canales, 250 Hz$$$"
                )
                self.writeToPorts(description)

    def _buildPacket(self) -> bytes:
        parameters = self.configuration.signalParameters
        if self.board == "daisy":
            return buildDaisyPacket(
                self.sampleIndex,
                profile=self.signalProfile,
                parameters=parameters,
            )
        return buildPacket(
            self.sampleIndex,
            profile=self.signalProfile,
            parameters=parameters,
        )

    def run(self) -> None:
        selector = selectors.DefaultSelector()
        for endpoint in self.endpoints:
            selector.register(endpoint.masterFd, selectors.EVENT_READ)
        stdinFd = sys.stdin.fileno() if sys.stdin.isatty() else None
        if stdinFd is not None:
            selector.register(stdinFd, selectors.EVENT_READ)
        interval = 1.0 / (SAMPLE_RATE * self.configuration.speedMultiplier)
        nextSample = time.monotonic()
        while self.running:
            now = time.monotonic()
            timeout = max(0.0, min(0.05, nextSample - now)) if self.streaming else 0.05
            for key, unusedMask in selector.select(timeout):
                try:
                    commands = os.read(key.fd, 4096)
                    self.handleCommands(commands)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
            now = time.monotonic()
            if self.streaming and now >= nextSample:
                schedulerLag = max(0.0, now - nextSample)
                self.metrics.maximumSchedulerLagSeconds = max(
                    self.metrics.maximumSchedulerLagSeconds,
                    schedulerLag,
                )
                self.writeToPorts(self._buildPacket())
                self.sampleIndex += 1
                self.metrics.generatedPackets += 1
                nextSample += interval
                if nextSample < now - interval:
                    nextSample = now + interval
            elif not self.streaming:
                nextSample = now + interval

    def close(self) -> None:
        self.running = False
        for endpoint in self.endpoints:
            endpoint.close()
        if self.guiLink is not None:
            try:
                if os.path.islink(self.guiLink) and os.readlink(self.guiLink) == self.port:
                    os.unlink(self.guiLink)
            except FileNotFoundError:
                pass


def createArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Simula un dongle OpenBCI Cyton")
    parser.add_argument("--autostart", action="store_true")
    parser.add_argument("--board", choices=("cyton", "daisy"), default="cyton")
    parser.add_argument("--gui-compatible", dest="guiCompatible", action="store_true")
    parser.add_argument("--outputs", type=int, default=2)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--signal-profile", dest="signalProfile", choices=("basic", "realistic"), default="realistic")
    parser.add_argument("--amplitude-scale", dest="amplitudeScale", type=float, default=1.0)
    parser.add_argument("--noise-scale", dest="noiseScale", type=float, default=1.0)
    parser.add_argument("--artifact-scale", dest="artifactScale", type=float, default=1.0)
    parser.add_argument("--mains-frequency", dest="mainsFrequency", type=float, default=50.0)
    parser.add_argument("--alpha-frequency", dest="alphaFrequency", type=float, default=10.2)
    return parser


def main() -> int:
    args = createArgumentParser().parse_args()
    configuration = SimulationConfiguration(
        boardName=args.board,
        signalProfile=args.signalProfile,
        outputCount=args.outputs,
        speedMultiplier=args.speed,
        autostart=args.autostart,
        signalParameters=SignalParameters(
            amplitudeScale=args.amplitudeScale,
            noiseScale=args.noiseScale,
            artifactScale=args.artifactScale,
            mainsFrequency=args.mainsFrequency,
            alphaFrequency=args.alphaFrequency,
        ),
    )
    device = VirtualCyton(configuration=configuration, guiCompatible=args.guiCompatible)

    def stop(unusedSignum: int, unusedFrame: object) -> None:
        device.running = False

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    for publishedPort in device.publishedPorts:
        print(publishedPort.stableLink or publishedPort.portName, flush=True)
    if args.guiCompatible:
        print("Puerto OpenBCI estable: /dev/ttyUSB99", flush=True)
    try:
        device.run()
    finally:
        device.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
