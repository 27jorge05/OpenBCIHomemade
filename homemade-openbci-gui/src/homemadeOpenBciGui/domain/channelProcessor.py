"""Independent filter chains owned by each EEG channel."""

from dataclasses import dataclass

import numpy as np

from .errors import ValidationError
from .filterFactory import FilterFactory
from .filterStrategy import FilterConfiguration, FilterStrategy
from .signalBlock import ProcessedSignalBlock, RawSignalBlock


@dataclass(frozen=True)
class ChannelConfiguration:
    channelName: str
    filters: tuple[FilterConfiguration, ...]
    version: int = 1
    isProcessingEnabled: bool = True

    def __post_init__(self) -> None:
        if not self.channelName.strip():
            raise ValidationError("Channel name cannot be empty")
        if self.version <= 0:
            raise ValidationError("Channel configuration version must be positive")
        object.__setattr__(self, "filters", tuple(self.filters))

    def copyForChannel(self, channelName: str, version: int | None = None) -> "ChannelConfiguration":
        return ChannelConfiguration(
            channelName=channelName,
            filters=tuple(item.copyConfiguration() for item in self.filters),
            version=self.version if version is None else version,
            isProcessingEnabled=self.isProcessingEnabled,
        )


class ChannelProcessor:
    def __init__(
        self,
        sampleRate: float,
        channelNames: tuple[str, ...],
        filterFactory: FilterFactory,
    ) -> None:
        self.sampleRate = sampleRate
        self.channelNames = tuple(channelNames)
        self.filterFactory = filterFactory
        self._configurations = {
            channelName: ChannelConfiguration(channelName, ())
            for channelName in self.channelNames
        }
        self._strategies: dict[str, list[FilterStrategy]] = {
            channelName: [] for channelName in self.channelNames
        }

    def applyConfiguration(self, configuration: ChannelConfiguration) -> None:
        if configuration.channelName not in self._configurations:
            raise ValidationError(f"Unknown channel: {configuration.channelName}")
        newStrategies = [
            self.filterFactory.create(filterConfiguration, self.sampleRate)
            for filterConfiguration in configuration.filters
        ]
        safeConfiguration = configuration.copyForChannel(configuration.channelName)
        self._strategies[configuration.channelName] = newStrategies
        self._configurations[configuration.channelName] = safeConfiguration

    def copyConfiguration(self, sourceChannel: str, targetChannel: str) -> None:
        if sourceChannel not in self._configurations:
            raise ValidationError(f"Unknown channel: {sourceChannel}")
        if targetChannel not in self._configurations:
            raise ValidationError(f"Unknown channel: {targetChannel}")
        sourceConfiguration = self._configurations[sourceChannel]
        targetVersion = self._configurations[targetChannel].version + 1
        self.applyConfiguration(
            sourceConfiguration.copyForChannel(targetChannel, targetVersion)
        )

    def configurationFor(self, channelName: str) -> ChannelConfiguration:
        try:
            configuration = self._configurations[channelName]
        except KeyError as error:
            raise ValidationError(f"Unknown channel: {channelName}") from error
        return configuration.copyForChannel(channelName)

    def process(self, rawBlock: RawSignalBlock) -> ProcessedSignalBlock:
        if rawBlock.channelNames != self.channelNames:
            raise ValidationError("Signal block channels do not match the processor")
        if rawBlock.sampleRate != self.sampleRate:
            raise ValidationError("Signal block sample rate does not match the processor")
        outputValues = np.empty_like(rawBlock.values, dtype=np.float64)
        configurationVersions = []
        for channelIndex, channelName in enumerate(self.channelNames):
            configuration = self._configurations[channelName]
            channelValues = np.array(rawBlock.values[channelIndex], copy=True)
            if configuration.isProcessingEnabled:
                for filterStrategy in self._strategies[channelName]:
                    channelValues = filterStrategy.process(channelValues)
            outputValues[channelIndex] = channelValues
            configurationVersions.append(configuration.version)
        return ProcessedSignalBlock(
            values=outputValues,
            sourceStartSampleIndex=rawBlock.startSampleIndex,
            configurationVersions=tuple(configurationVersions),
        )
