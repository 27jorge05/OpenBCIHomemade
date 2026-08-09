"""PySerial adapter for physical and virtual OpenBCI Cyton ports."""

from collections import deque
from typing import Protocol
import os
import select
import termios
import tty

import numpy as np

from homemadeOpenBciGui.domain.dataSource import BoardType, DataSource, SourceConfiguration
from homemadeOpenBciGui.domain.errors import InvalidStateError, ValidationError
from homemadeOpenBciGui.domain.signalBlock import RawSignalBlock

from .cytonPacketDecoder import CytonPacket, CytonStreamDecoder


class SerialTransport(Protocol):
    def read(self, size: int) -> bytes: ...
    def write(self, data: bytes) -> int: ...
    def close(self) -> None: ...


class PosixSerialTransport:
    """Small dependency-free transport used for Linux PTYs and serial devices."""

    def __init__(self, portName: str, timeout: float = 1.0) -> None:
        try:
            self._fileDescriptor = os.open(portName, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            tty.setraw(self._fileDescriptor, termios.TCSANOW)
        except OSError as error:
            raise InvalidStateError(f"Cannot open serial port: {error}") from error
        self.timeout = timeout

    def read(self, size: int) -> bytes:
        readyStreams, unusedWrite, unusedError = select.select([self._fileDescriptor], [], [], self.timeout)
        return os.read(self._fileDescriptor, size) if readyStreams else b""

    def write(self, data: bytes) -> int:
        return os.write(self._fileDescriptor, data)

    def close(self) -> None:
        if self._fileDescriptor >= 0:
            os.close(self._fileDescriptor)
            self._fileDescriptor = -1


def availableSerialPorts() -> tuple[str, ...]:
    try:
        from serial.tools import list_ports
    except ModuleNotFoundError:
        return ()
    return tuple(sorted(port.device for port in list_ports.comports()))


class SerialDataSource(DataSource):
    def __init__(self, configuration: SourceConfiguration, transport: SerialTransport | None = None) -> None:
        self.configuration = configuration
        self._transport = transport
        self._ownsTransport = transport is None
        self._decoder = CytonStreamDecoder()
        self._packets: deque[CytonPacket] = deque()
        self._streaming = False
        self._nextSampleIndex = 0
        self._previousPacketNumber: int | None = None
        self._pendingLowerBank: CytonPacket | None = None

    def connect(self) -> None:
        if self._transport is not None:
            return
        try:
            import serial
            self._transport = serial.Serial(self.configuration.portName, 115200, timeout=1.0)
        except ModuleNotFoundError:
            if os.name != "posix":
                raise InvalidStateError("pyserial is required for a serial source")
            self._transport = PosixSerialTransport(self.configuration.portName)
        except Exception as error:
            raise InvalidStateError(f"Cannot open serial port: {error}") from error

    def start(self) -> None:
        if self._transport is None:
            raise InvalidStateError("Serial source must be connected before starting")
        self._transport.write(b"b")
        self._streaming = True

    def _readPacket(self) -> CytonPacket:
        if self._transport is None or not self._streaming:
            raise InvalidStateError("Serial source must be streaming before reading")
        while not self._packets:
            data = self._transport.read(PACKET_READ_SIZE)
            if not data:
                raise InvalidStateError("Timed out while waiting for Cyton data")
            self._packets.extend(self._decoder.feed(data))
        return self._packets.popleft()

    def _packetWasLost(self, packetNumber: int) -> bool:
        wasLost = False
        if self._previousPacketNumber is not None:
            expected = (self._previousPacketNumber + 1) & 0xFF
            wasLost = packetNumber != expected
        self._previousPacketNumber = packetNumber
        return wasLost

    def _readCytonSample(self) -> tuple[np.ndarray, bool]:
        packet = self._readPacket()
        return packet.channelValues, self._packetWasLost(packet.packetNumber)

    def _readDaisySample(self) -> tuple[np.ndarray, bool]:
        while True:
            packet = self._readPacket()
            packetLost = self._packetWasLost(packet.packetNumber)
            if packet.packetNumber & 1:
                self._pendingLowerBank = packet
                continue
            if self._pendingLowerBank is None:
                continue
            lower = self._pendingLowerBank
            self._pendingLowerBank = None
            paired = ((lower.packetNumber + 1) & 0xFF) == packet.packetNumber
            return np.concatenate((lower.channelValues, packet.channelValues)), packetLost or not paired

    def readBlock(self) -> RawSignalBlock:
        sampleReader = self._readCytonSample if self.configuration.boardType is BoardType.CYTON else self._readDaisySample
        samples = [sampleReader() for unusedIndex in range(self.configuration.blockSize)]
        values = np.column_stack([sample[0] for sample in samples])
        missingSamples = np.asarray([sample[1] for sample in samples], dtype=np.bool_)
        boardType = self.configuration.boardType
        block = RawSignalBlock(
            values=values,
            sampleRate=boardType.sampleRate,
            startSampleIndex=self._nextSampleIndex,
            startTime=self._nextSampleIndex / boardType.sampleRate,
            channelNames=tuple(f"CH{index + 1}" for index in range(boardType.channelCount)),
            missingSamples=missingSamples,
        )
        self._nextSampleIndex += self.configuration.blockSize
        return block

    def stop(self) -> None:
        if self._transport is not None and self._streaming:
            self._transport.write(b"s")
        self._streaming = False

    def disconnect(self) -> None:
        self.stop()
        if self._transport is not None and self._ownsTransport:
            self._transport.close()
            self._transport = None


PACKET_READ_SIZE = 256
