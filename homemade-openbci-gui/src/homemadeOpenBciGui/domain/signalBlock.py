"""Immutable signal blocks passed through the acquisition pipeline."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from .errors import ValidationError


FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]


def _immutableCopy(values: NDArray, dataType: np.dtype) -> NDArray:
    copiedValues = np.array(values, dtype=dataType, copy=True)
    copiedValues.setflags(write=False)
    return copiedValues


@dataclass(frozen=True)
class RawSignalBlock:
    values: FloatArray
    sampleRate: float
    startSampleIndex: int
    startTime: float
    channelNames: tuple[str, ...]
    missingSamples: BoolArray
    unit: str = "uV"

    def __post_init__(self) -> None:
        immutableValues = _immutableCopy(self.values, np.dtype(np.float64))
        immutableMissing = _immutableCopy(self.missingSamples, np.dtype(np.bool_))
        if immutableValues.ndim != 2:
            raise ValidationError("Signal values must be a channels-by-samples matrix")
        channelCount, sampleCount = immutableValues.shape
        if channelCount not in (8, 16):
            raise ValidationError("Signal blocks must contain 8 or 16 channels")
        if len(self.channelNames) != channelCount:
            raise ValidationError("Channel names must match the signal channel count")
        if immutableMissing.shape != (sampleCount,):
            raise ValidationError("Missing-sample flags must match the sample count")
        if self.sampleRate <= 0 or not np.isfinite(self.sampleRate):
            raise ValidationError("Sample rate must be finite and positive")
        if self.startSampleIndex < 0:
            raise ValidationError("Start sample index cannot be negative")
        object.__setattr__(self, "values", immutableValues)
        object.__setattr__(self, "missingSamples", immutableMissing)
        object.__setattr__(self, "channelNames", tuple(self.channelNames))

    @property
    def channelCount(self) -> int:
        return self.values.shape[0]

    @property
    def sampleCount(self) -> int:
        return self.values.shape[1]


@dataclass(frozen=True)
class ProcessedSignalBlock:
    values: FloatArray
    sourceStartSampleIndex: int
    configurationVersions: tuple[int, ...]

    def __post_init__(self) -> None:
        immutableValues = _immutableCopy(self.values, np.dtype(np.float64))
        if immutableValues.ndim != 2:
            raise ValidationError("Processed values must be a channels-by-samples matrix")
        if len(self.configurationVersions) != immutableValues.shape[0]:
            raise ValidationError("Each processed channel needs a configuration version")
        object.__setattr__(self, "values", immutableValues)
        object.__setattr__(self, "configurationVersions", tuple(self.configurationVersions))
