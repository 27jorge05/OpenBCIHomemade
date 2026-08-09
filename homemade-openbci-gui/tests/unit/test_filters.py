import unittest

import numpy as np

from homemadeOpenBciGui.domain.channelProcessor import (
    ChannelConfiguration,
    ChannelProcessor,
)
from homemadeOpenBciGui.domain.errors import ValidationError
from homemadeOpenBciGui.domain.filterFactory import FilterFactory
from homemadeOpenBciGui.domain.filterStrategy import FilterConfiguration
from homemadeOpenBciGui.domain.iirFilters import createDefaultFilterFactory
from homemadeOpenBciGui.domain.signalBlock import RawSignalBlock


def filterConfig(filterType: str, **parameters: float) -> FilterConfiguration:
    return FilterConfiguration(filterType, tuple(parameters.items()))


class FilterTests(unittest.TestCase):
    def testFactoryRejectsUnknownAndDuplicateTypes(self) -> None:
        filterFactory = FilterFactory()
        filterFactory.register("known", lambda configuration, sampleRate: None)
        with self.assertRaises(ValidationError):
            filterFactory.register("known", lambda configuration, sampleRate: None)
        with self.assertRaises(ValidationError):
            filterFactory.create(filterConfig("unknown"), 250.0)

    def testLowPassAttenuatesHighFrequency(self) -> None:
        sampleRate = 250.0
        sampleCount = 5000
        timeValues = np.arange(sampleCount) / sampleRate
        inputValues = np.sin(2 * np.pi * 40.0 * timeValues)
        filterFactory = createDefaultFilterFactory()
        filterStrategy = filterFactory.create(
            filterConfig("lowPass", cutoff=10.0, order=4.0), sampleRate
        )
        outputValues = filterStrategy.process(inputValues)
        stableOutput = outputValues[500:]
        self.assertLess(np.sqrt(np.mean(stableOutput**2)), 0.02)
        self.assertEqual(outputValues.dtype, np.float64)

    def testNotchAttenuatesTargetFrequency(self) -> None:
        sampleRate = 250.0
        timeValues = np.arange(5000) / sampleRate
        inputValues = np.sin(2 * np.pi * 50.0 * timeValues)
        filterStrategy = createDefaultFilterFactory().create(
            filterConfig("notch", centerFrequency=50.0, qualityFactor=30.0),
            sampleRate,
        )
        outputValues = filterStrategy.process(inputValues)
        self.assertLess(np.sqrt(np.mean(outputValues[1000:] ** 2)), 0.001)

    def testBandPassKeepsBandAndAttenuatesOutside(self) -> None:
        sampleRate = 250.0
        timeValues = np.arange(5000) / sampleRate
        inBandValues = np.sin(2 * np.pi * 10.0 * timeValues)
        outOfBandValues = np.sin(2 * np.pi * 60.0 * timeValues)
        configuration = filterConfig(
            "bandPass", lowCutoff=5.0, highCutoff=20.0, order=4.0
        )
        inBandFilter = createDefaultFilterFactory().create(configuration, sampleRate)
        outOfBandFilter = createDefaultFilterFactory().create(configuration, sampleRate)
        inBandOutput = inBandFilter.process(inBandValues)[1000:]
        outOfBandOutput = outOfBandFilter.process(outOfBandValues)[1000:]
        self.assertGreater(np.sqrt(np.mean(inBandOutput**2)), 0.65)
        self.assertLess(np.sqrt(np.mean(outOfBandOutput**2)), 0.01)

    def testAllFiltersRejectFrequenciesAtOrAboveNyquist(self) -> None:
        filterFactory = createDefaultFilterFactory()
        invalidConfigurations = (
            filterConfig("highPass", cutoff=125.0, order=2.0),
            filterConfig("lowPass", cutoff=125.0, order=2.0),
            filterConfig("bandPass", lowCutoff=5.0, highCutoff=125.0, order=2.0),
            filterConfig("notch", centerFrequency=125.0, qualityFactor=30.0),
        )
        for configuration in invalidConfigurations:
            with self.subTest(filterType=configuration.filterType):
                with self.assertRaises(ValidationError):
                    filterFactory.create(configuration, 250.0)

    def testContinuousBlocksMatchSingleBlock(self) -> None:
        sampleRate = 250.0
        randomGenerator = np.random.default_rng(42)
        inputValues = randomGenerator.normal(size=1000)
        configuration = filterConfig("highPass", cutoff=1.0, order=4.0)
        filterFactory = createDefaultFilterFactory()
        singleFilter = filterFactory.create(configuration, sampleRate)
        blockFilter = filterFactory.create(configuration, sampleRate)
        expectedValues = singleFilter.process(inputValues)
        actualValues = np.concatenate(
            [blockFilter.process(inputValues[:400]), blockFilter.process(inputValues[400:])]
        )
        np.testing.assert_allclose(actualValues, expectedValues, rtol=1e-13, atol=1e-13)

    def testChannelConfigurationsAndStateAreIndependent(self) -> None:
        channelNames = tuple(f"CH{index + 1}" for index in range(8))
        filterFactory = createDefaultFilterFactory()
        processor = ChannelProcessor(250.0, channelNames, filterFactory)
        originalConfiguration = ChannelConfiguration(
            "CH1", (filterConfig("lowPass", cutoff=10.0, order=4.0),)
        )
        processor.applyConfiguration(originalConfiguration)
        processor.copyConfiguration("CH1", "CH2")
        self.assertEqual(processor.configurationFor("CH2").version, 2)
        self.assertIsNot(
            processor._strategies["CH1"][0], processor._strategies["CH2"][0]
        )

        rawValues = np.tile(np.arange(100, dtype=np.float64), (8, 1))
        rawSnapshot = rawValues.copy()
        rawBlock = RawSignalBlock(
            rawValues,
            250.0,
            0,
            0.0,
            channelNames,
            np.zeros(100, dtype=np.bool_),
        )
        processedBlock = processor.process(rawBlock)
        np.testing.assert_array_equal(rawValues, rawSnapshot)
        self.assertEqual(processedBlock.values.shape, rawBlock.values.shape)

    def testInvalidReplacementKeepsPreviousConfiguration(self) -> None:
        channelNames = tuple(f"CH{index + 1}" for index in range(8))
        processor = ChannelProcessor(
            250.0, channelNames, createDefaultFilterFactory()
        )
        validConfiguration = ChannelConfiguration(
            "CH1", (filterConfig("lowPass", cutoff=10.0, order=2.0),), version=2
        )
        processor.applyConfiguration(validConfiguration)
        invalidConfiguration = ChannelConfiguration(
            "CH1", (filterConfig("lowPass", cutoff=130.0, order=2.0),), version=3
        )
        with self.assertRaises(ValidationError):
            processor.applyConfiguration(invalidConfiguration)
        self.assertEqual(processor.configurationFor("CH1"), validConfiguration)


if __name__ == "__main__":
    unittest.main()
