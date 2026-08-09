import time
import unittest
from pathlib import Path

from homemadeOpenBciGui.application.acquisitionState import AcquisitionState
from homemadeOpenBciGui.application.acquisitionWorker import AcquisitionWorker
from homemadeOpenBciGui.application.boundedPipelineQueue import BoundedPipelineQueue
from homemadeOpenBciGui.application.processingWorker import ProcessingWorker
from homemadeOpenBciGui.domain.channelProcessor import ChannelProcessor
from homemadeOpenBciGui.domain.dataSource import BoardType, SourceConfiguration
from homemadeOpenBciGui.domain.errors import ValidationError
from homemadeOpenBciGui.domain.iirFilters import createDefaultFilterFactory
from homemadeOpenBciGui.domain.session import RecordingSession
from homemadeOpenBciGui.infrastructure.memorySessionStorage import MemorySessionStorage
from homemadeOpenBciGui.infrastructure.syntheticDataSource import SyntheticDataSource
from homemadeOpenBciGui.presentation.mainPresenter import MainPresenter
from homemadeOpenBciGui.presentation.mainView import MainWindow, PYSIDE_AVAILABLE


class FakeView:
    def __init__(self) -> None:
        self.states = []
        self.errors = []

    def render(self, viewState) -> None:
        self.states.append(viewState)

    def showError(self, message: str) -> None:
        self.errors.append(message)


class FakeActions:
    def __init__(self) -> None:
        self.calls = []

    def connect(self, portName: str, sourceType: str, boardName: str) -> None:
        self.calls.append(("connect", portName, sourceType, boardName))

    def start(self) -> None:
        self.calls.append(("start",))

    def stop(self) -> None:
        self.calls.append(("stop",))


class SlowSyntheticDataSource(SyntheticDataSource):
    def readBlock(self):
        time.sleep(0.001)
        return super().readBlock()


class WorkersPresentationSessionTests(unittest.TestCase):
    def testAcquisitionAndProcessingWorkersStopCleanly(self) -> None:
        configuration = SourceConfiguration(BoardType.CYTON, "synthetic", 10)
        rawQueue = BoundedPipelineQueue(capacity=100)
        processedQueue = BoundedPipelineQueue(capacity=100)
        source = SlowSyntheticDataSource(configuration)
        channelNames = tuple(f"CH{index + 1}" for index in range(8))
        processor = ChannelProcessor(250.0, channelNames, createDefaultFilterFactory())
        rawBlocks = []
        processingWorker = ProcessingWorker(
            rawQueue, processedQueue, processor, rawBlocks.append
        )
        acquisitionWorker = AcquisitionWorker(source, rawQueue)
        processingWorker.start()
        acquisitionWorker.start()
        deadline = time.monotonic() + 2.0
        while processedQueue.metrics().acceptedCount < 3 and time.monotonic() < deadline:
            time.sleep(0.005)
        acquisitionWorker.requestStop()
        self.assertTrue(acquisitionWorker.join(1.0))
        processingWorker.requestStop()
        self.assertTrue(processingWorker.join(1.0))
        self.assertGreaterEqual(len(rawBlocks), 3)
        self.assertEqual(acquisitionWorker.stateMachine.currentState, AcquisitionState.DISCONNECTED)
        self.assertEqual(rawQueue.metrics().acceptedCount, rawQueue.metrics().consumedCount)

    def testPresenterRejectsInvalidCommands(self) -> None:
        view = FakeView()
        actions = FakeActions()
        presenter = MainPresenter(view, actions)
        presenter.connectRequested(" ")
        presenter.startRequested()
        self.assertEqual(actions.calls, [])
        self.assertEqual(len(view.errors), 2)
        presenter.connectRequested("/dev/test")
        self.assertEqual(
            actions.calls, [("connect", "/dev/test", "synthetic", "cyton")]
        )
        presenter.updateState(AcquisitionState.CONNECTED)
        presenter.startRequested()
        self.assertEqual(actions.calls[-1], ("start",))

    def testProcessingSaturationReportsPendingBlocks(self) -> None:
        channelNames = tuple(f"CH{index + 1}" for index in range(8))
        source = SyntheticDataSource(
            SourceConfiguration(BoardType.CYTON, "synthetic", 10)
        )
        source.connect()
        source.start()
        rawQueue = BoundedPipelineQueue(capacity=3)
        outputQueue = BoundedPipelineQueue(capacity=1)
        for unusedIndex in range(3):
            rawQueue.put(source.readBlock())
        events = []
        worker = ProcessingWorker(
            rawQueue,
            outputQueue,
            ChannelProcessor(250.0, channelNames, createDefaultFilterFactory()),
            eventHandler=events.append,
        )
        worker.start()
        self.assertTrue(worker.join(1.0))
        self.assertEqual(len(events), 1)
        self.assertGreaterEqual(events[0].context["pendingInputCount"], 1)

    def testMissingPySideHasControlledFailure(self) -> None:
        if PYSIDE_AVAILABLE:
            self.skipTest("PySide6 is installed")
        with self.assertRaisesRegex(RuntimeError, "PySide6 is required"):
            MainWindow()

    def testSessionKeepsRawAndProcessedCollectionsSeparate(self) -> None:
        session = RecordingSession("testSession", ())
        storage = MemorySessionStorage()
        destination = Path("session.test")
        session.finish()
        storage.save(session, destination)
        with self.assertRaises(ValidationError):
            storage.save(session, destination)
        with self.assertRaises(ValidationError):
            session.addRawBlock(None)
        self.assertIsNot(session.rawBlocks, session.processedBlocks)


if __name__ == "__main__":
    unittest.main()
