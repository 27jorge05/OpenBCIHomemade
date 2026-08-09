import time
import unittest

import numpy as np

from homemadeOpenBciGui.application.acquisitionState import AcquisitionState
from homemadeOpenBciGui.application.acquisitionWorker import AcquisitionWorker
from homemadeOpenBciGui.application.boundedPipelineQueue import BoundedPipelineQueue
from homemadeOpenBciGui.application.processingWorker import ProcessingWorker
from homemadeOpenBciGui.domain.channelProcessor import (
    ChannelConfiguration,
    ChannelProcessor,
)
from homemadeOpenBciGui.domain.dataSource import BoardType, SourceConfiguration
from homemadeOpenBciGui.domain.filterStrategy import FilterConfiguration
from homemadeOpenBciGui.domain.iirFilters import createDefaultFilterFactory
from homemadeOpenBciGui.infrastructure.syntheticDataSource import SyntheticDataSource


class PacedSyntheticDataSource(SyntheticDataSource):
    def readBlock(self):
        time.sleep(0.001)
        return super().readBlock()


def createFilterConfiguration(filterType: str, **parameters: float):
    return FilterConfiguration(filterType, tuple(parameters.items()))


class PipelineModeTests(unittest.TestCase):
    def runMode(self, boardType: BoardType, targetBlockCount: int) -> None:
        configuration = SourceConfiguration(boardType, "synthetic", blockSize=16)
        source = PacedSyntheticDataSource(configuration)
        channelNames = tuple(
            f"CH{channelIndex + 1}" for channelIndex in range(boardType.channelCount)
        )
        channelProcessor = ChannelProcessor(
            boardType.sampleRate, channelNames, createDefaultFilterFactory()
        )
        channelProcessor.applyConfiguration(
            ChannelConfiguration(
                "CH1",
                (
                    createFilterConfiguration(
                        "lowPass", cutoff=20.0, order=4.0
                    ),
                ),
                version=2,
            )
        )
        channelProcessor.applyConfiguration(
            ChannelConfiguration(
                "CH2",
                (
                    createFilterConfiguration(
                        "highPass", cutoff=5.0, order=4.0
                    ),
                ),
                version=3,
            )
        )

        rawQueue = BoundedPipelineQueue(capacity=128)
        processedQueue = BoundedPipelineQueue(capacity=128)
        rawBlocks = []
        workerEvents = []
        acquisitionHolder = {}

        def preserveRawBlock(rawBlock) -> None:
            rawBlocks.append(rawBlock)
            if len(rawBlocks) >= targetBlockCount:
                acquisitionHolder["worker"].requestStop()

        processingWorker = ProcessingWorker(
            rawQueue,
            processedQueue,
            channelProcessor,
            rawBlockConsumer=preserveRawBlock,
            eventHandler=workerEvents.append,
        )
        acquisitionWorker = AcquisitionWorker(source, rawQueue, workerEvents.append)
        acquisitionHolder["worker"] = acquisitionWorker

        processingWorker.start()
        acquisitionWorker.start()
        self.assertTrue(acquisitionWorker.join(3.0))
        processingWorker.requestStop()
        self.assertTrue(processingWorker.join(3.0))

        self.assertEqual(workerEvents, [])
        self.assertEqual(
            acquisitionWorker.stateMachine.currentState, AcquisitionState.DISCONNECTED
        )
        self.assertGreaterEqual(len(rawBlocks), targetBlockCount)
        self.assertEqual(rawQueue.metrics().acceptedCount, rawQueue.metrics().consumedCount)
        self.assertEqual(processedQueue.metrics().acceptedCount, len(rawBlocks))

        processedBlocks = []
        while not processedQueue.isEmpty():
            processedBlocks.append(processedQueue.get(timeout=0.1))
        self.assertEqual(len(processedBlocks), len(rawBlocks))

        for blockIndex, (rawBlock, processedBlock) in enumerate(
            zip(rawBlocks, processedBlocks)
        ):
            expectedStartIndex = blockIndex * configuration.blockSize
            self.assertEqual(rawBlock.startSampleIndex, expectedStartIndex)
            self.assertEqual(processedBlock.sourceStartSampleIndex, expectedStartIndex)
            self.assertEqual(
                rawBlock.values.shape,
                (boardType.channelCount, configuration.blockSize),
            )
            self.assertEqual(processedBlock.values.shape, rawBlock.values.shape)
            self.assertFalse(rawBlock.values.flags.writeable)
            self.assertEqual(processedBlock.configurationVersions[0], 2)
            self.assertEqual(processedBlock.configurationVersions[1], 3)

        firstRawBlock = rawBlocks[0]
        expectedTime = np.arange(configuration.blockSize) / boardType.sampleRate
        expectedFirstChannel = np.sin(2.0 * np.pi * expectedTime)
        np.testing.assert_allclose(
            firstRawBlock.values[0], expectedFirstChannel, rtol=0.0, atol=1e-15
        )
        self.assertFalse(
            np.array_equal(processedBlocks[-1].values[0], rawBlocks[-1].values[0])
        )
        self.assertFalse(
            np.array_equal(processedBlocks[-1].values[1], rawBlocks[-1].values[1])
        )

    def testCytonEightChannelPipeline(self) -> None:
        self.runMode(BoardType.CYTON, targetBlockCount=20)

    def testDaisySixteenChannelPipeline(self) -> None:
        self.runMode(BoardType.CYTON_DAISY, targetBlockCount=20)


if __name__ == "__main__":
    unittest.main()
