"""Deterministic DataSource adapter for tests and development."""

import numpy as np
from time import monotonic, sleep

from homemadeOpenBciGui.domain.dataSource import DataSource, SourceConfiguration
from homemadeOpenBciGui.domain.errors import InvalidStateError
from homemadeOpenBciGui.domain.signalBlock import RawSignalBlock


class SyntheticDataSource(DataSource):
    def __init__(self, configuration: SourceConfiguration) -> None:
        self.configuration = configuration
        self.isConnected = False
        self.isStreaming = False
        self.nextSampleIndex = 0

    def connect(self) -> None:
        self.isConnected = True

    def start(self) -> None:
        if not self.isConnected:
            raise InvalidStateError("Source must be connected before starting")
        self.isStreaming = True

    def readBlock(self) -> RawSignalBlock:
        if not self.isStreaming:
            raise InvalidStateError("Source must be streaming before reading")
        boardType = self.configuration.boardType
        sampleRate = boardType.sampleRate
        sampleIndices = np.arange(
            self.nextSampleIndex,
            self.nextSampleIndex + self.configuration.blockSize,
            dtype=np.float64,
        )
        timeValues = sampleIndices / sampleRate
        channelRows = []
        for channelIndex in range(boardType.channelCount):
            frequency = float(channelIndex + 1)
            channelRows.append(np.sin(2.0 * np.pi * frequency * timeValues))
        values = np.vstack(channelRows).astype(np.float64, copy=False)
        channelNames = tuple(
            f"CH{channelIndex + 1}" for channelIndex in range(boardType.channelCount)
        )
        block = RawSignalBlock(
            values=values,
            sampleRate=sampleRate,
            startSampleIndex=self.nextSampleIndex,
            startTime=self.nextSampleIndex / sampleRate,
            channelNames=channelNames,
            missingSamples=np.zeros(self.configuration.blockSize, dtype=np.bool_),
        )
        self.nextSampleIndex += self.configuration.blockSize
        return block

    def stop(self) -> None:
        self.isStreaming = False

    def disconnect(self) -> None:
        self.isStreaming = False
        self.isConnected = False


class RealtimeSyntheticDataSource(SyntheticDataSource):
    """Synthetic adapter paced according to the configured sample rate."""

    def __init__(self, configuration: SourceConfiguration) -> None:
        super().__init__(configuration)
        self._nextDeadline: float | None = None

    def start(self) -> None:
        super().start()
        self._nextDeadline = monotonic()

    def readBlock(self) -> RawSignalBlock:
        blockDuration = (
            self.configuration.blockSize / self.configuration.boardType.sampleRate
        )
        if self._nextDeadline is None:
            raise InvalidStateError("Source must be streaming before reading")
        self._nextDeadline += blockDuration
        remainingTime = self._nextDeadline - monotonic()
        if remainingTime > 0.0:
            sleep(remainingTime)
        return super().readBlock()
