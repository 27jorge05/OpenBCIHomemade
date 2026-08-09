import unittest
from dataclasses import FrozenInstanceError

import numpy as np

from homemadeOpenBciGui.application.acquisitionState import (
    AcquisitionState,
    AcquisitionStateMachine,
)
from homemadeOpenBciGui.application.boundedPipelineQueue import BoundedPipelineQueue
from homemadeOpenBciGui.domain.dataSource import BoardType, SourceConfiguration
from homemadeOpenBciGui.domain.errors import (
    ApplicationEvent,
    EventSeverity,
    InvalidStateError,
    PipelineSaturatedError,
    ValidationError,
)
from homemadeOpenBciGui.domain.signalBlock import RawSignalBlock
from homemadeOpenBciGui.infrastructure.syntheticDataSource import SyntheticDataSource


class FoundationTests(unittest.TestCase):
    def testRawBlockOwnsImmutableCopy(self) -> None:
        sourceValues = np.zeros((8, 4))
        block = RawSignalBlock(
            values=sourceValues,
            sampleRate=250.0,
            startSampleIndex=0,
            startTime=0.0,
            channelNames=tuple(f"CH{index + 1}" for index in range(8)),
            missingSamples=np.zeros(4, dtype=np.bool_),
        )
        sourceValues[0, 0] = 99.0
        self.assertEqual(block.values[0, 0], 0.0)
        with self.assertRaises(ValueError):
            block.values[0, 0] = 1.0

    def testRawBlockRejectsUnsupportedChannelCount(self) -> None:
        with self.assertRaises(ValidationError):
            RawSignalBlock(
                values=np.zeros((4, 4)),
                sampleRate=250.0,
                startSampleIndex=0,
                startTime=0.0,
                channelNames=("A", "B", "C", "D"),
                missingSamples=np.zeros(4, dtype=np.bool_),
            )

    def testApplicationEventIsFrozen(self) -> None:
        event = ApplicationEvent(EventSeverity.INFO, "test", "ok", 0.0, {"value": 1})
        with self.assertRaises(FrozenInstanceError):
            event.message = "changed"
        with self.assertRaises(TypeError):
            event.context["value"] = 2

    def testSyntheticSourceSupportsBothBoardTypes(self) -> None:
        for boardType in (BoardType.CYTON, BoardType.CYTON_DAISY):
            source = SyntheticDataSource(SourceConfiguration(boardType, "synthetic", 10))
            source.connect()
            source.start()
            firstBlock = source.readBlock()
            secondBlock = source.readBlock()
            self.assertEqual(firstBlock.values.shape, (boardType.channelCount, 10))
            self.assertEqual(firstBlock.sampleRate, boardType.sampleRate)
            self.assertEqual(secondBlock.startSampleIndex, 10)

    def testStateMachineRejectsInvalidTransition(self) -> None:
        stateMachine = AcquisitionStateMachine()
        with self.assertRaises(InvalidStateError):
            stateMachine.transitionTo(AcquisitionState.STREAMING)
        stateMachine.transitionTo(AcquisitionState.CONNECTING)
        stateMachine.transitionTo(AcquisitionState.CONNECTED)
        stateMachine.transitionTo(AcquisitionState.STREAMING)
        self.assertEqual(stateMachine.currentState, AcquisitionState.STREAMING)

    def testBoundedQueueReportsSaturationWithoutDiscarding(self) -> None:
        pipelineQueue = BoundedPipelineQueue[int](capacity=1)
        pipelineQueue.put(1)
        with self.assertRaises(PipelineSaturatedError):
            pipelineQueue.put(2, timeout=0.0)
        self.assertEqual(pipelineQueue.get(), 1)
        metrics = pipelineQueue.metrics()
        self.assertEqual(metrics.acceptedCount, 1)
        self.assertEqual(metrics.consumedCount, 1)
        self.assertEqual(metrics.saturationCount, 1)


if __name__ == "__main__":
    unittest.main()
