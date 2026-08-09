"""Framework-independent rolling data model for OpenBCI-style plots."""

from dataclasses import dataclass
from enum import Enum

import numpy as np

from homemadeOpenBciGui.domain.signalBlock import ProcessedSignalBlock, RawSignalBlock


class DisplayMode(str, Enum):
    TIME_SERIES = "timeSeries"
    FFT = "fft"
    BAND_POWER = "bandPower"


class SignalMode(str, Enum):
    RAW = "raw"
    PROCESSED = "processed"
    BOTH = "both"


@dataclass(frozen=True)
class DisplaySeries:
    xValues: np.ndarray
    rawValues: np.ndarray | None
    processedValues: np.ndarray | None


class SignalDisplayModel:
    def __init__(self, channelCount: int, sampleRate: float, windowSeconds: float = 5.0) -> None:
        self.channelCount = channelCount
        self.sampleRate = sampleRate
        self.windowSeconds = windowSeconds
        self._rawValues = np.empty((channelCount, 0), dtype=np.float64)
        self._processedValues = np.empty((channelCount, 0), dtype=np.float64)

    def setWindowSeconds(self, windowSeconds: float) -> None:
        if not 0.5 <= windowSeconds <= 30.0:
            raise ValueError("Visible window must be between 0.5 and 30 seconds")
        self.windowSeconds = windowSeconds
        self._trim()

    def append(self, rawBlock: RawSignalBlock, processedBlock: ProcessedSignalBlock) -> None:
        if rawBlock.values.shape != processedBlock.values.shape:
            raise ValueError("Raw and processed blocks must have matching shapes")
        if rawBlock.channelCount != self.channelCount or rawBlock.sampleRate != self.sampleRate:
            raise ValueError("Signal block does not match the display configuration")
        self._rawValues = np.concatenate((self._rawValues, rawBlock.values), axis=1)
        self._processedValues = np.concatenate((self._processedValues, processedBlock.values), axis=1)
        self._trim()

    def series(self, channelIndex: int, displayMode: DisplayMode, signalMode: SignalMode) -> DisplaySeries:
        rawValues = self._selectSignal(self._rawValues, signalMode in (SignalMode.RAW, SignalMode.BOTH))
        processedValues = self._selectSignal(self._processedValues, signalMode in (SignalMode.PROCESSED, SignalMode.BOTH))
        if displayMode is DisplayMode.TIME_SERIES:
            sampleCount = self._rawValues.shape[1]
            xValues = np.arange(sampleCount, dtype=np.float64) / self.sampleRate - sampleCount / self.sampleRate
            return DisplaySeries(xValues, self._row(rawValues, channelIndex), self._row(processedValues, channelIndex))
        if displayMode is DisplayMode.FFT:
            signal = self._processedValues[channelIndex]
            if signal.size == 0:
                return DisplaySeries(np.empty(0), self._row(rawValues, channelIndex), self._row(processedValues, channelIndex))
            xValues = np.fft.rfftfreq(signal.size, 1.0 / self.sampleRate)
            rawSpectrum = self._spectrum(self._row(rawValues, channelIndex))
            processedSpectrum = self._spectrum(self._row(processedValues, channelIndex))
            return DisplaySeries(xValues, rawSpectrum, processedSpectrum)
        bands = (("Delta", 1.0, 4.0), ("Theta", 4.0, 8.0), ("Alpha", 8.0, 13.0), ("Beta", 13.0, 30.0), ("Gamma", 30.0, min(50.0, self.sampleRate / 2.0)))
        return DisplaySeries(
            np.arange(len(bands), dtype=np.float64),
            self._bandPower(self._row(rawValues, channelIndex), bands),
            self._bandPower(self._row(processedValues, channelIndex), bands),
        )

    def _trim(self) -> None:
        maximumSamples = round(self.windowSeconds * self.sampleRate)
        self._rawValues = self._rawValues[:, -maximumSamples:]
        self._processedValues = self._processedValues[:, -maximumSamples:]

    @staticmethod
    def _selectSignal(values: np.ndarray, selected: bool) -> np.ndarray | None:
        return values if selected else None

    @staticmethod
    def _row(values: np.ndarray | None, channelIndex: int) -> np.ndarray | None:
        return None if values is None else values[channelIndex]

    @staticmethod
    def _spectrum(values: np.ndarray | None) -> np.ndarray | None:
        if values is None or values.size == 0:
            return None
        window = np.hanning(values.size)
        return np.abs(np.fft.rfft((values - np.mean(values)) * window)) * 2.0 / max(1, values.size)

    def _bandPower(self, values: np.ndarray | None, bands: tuple) -> np.ndarray | None:
        if values is None or values.size == 0:
            return None
        spectrum = np.abs(np.fft.rfft(values - np.mean(values))) ** 2
        frequencies = np.fft.rfftfreq(values.size, 1.0 / self.sampleRate)
        return np.asarray([np.sum(spectrum[(frequencies >= low) & (frequencies < high)]) / max(1, values.size) for unusedName, low, high in bands])
