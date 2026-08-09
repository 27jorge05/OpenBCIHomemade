"""Command-line entry point for quick verification and GUI startup."""

import argparse
import sys

import numpy as np

from homemadeOpenBciGui.domain.channelProcessor import (
    ChannelConfiguration,
    ChannelProcessor,
)
from homemadeOpenBciGui.domain.dataSource import BoardType, SourceConfiguration
from homemadeOpenBciGui.domain.filterStrategy import FilterConfiguration
from homemadeOpenBciGui.domain.iirFilters import createDefaultFilterFactory
from homemadeOpenBciGui.infrastructure.syntheticDataSource import SyntheticDataSource


def createArgumentParser() -> argparse.ArgumentParser:
    argumentParser = argparse.ArgumentParser(description="Homemade OpenBCI GUI")
    argumentParser.add_argument(
        "--gui", action="store_true", help="Open the PySide6 graphical interface"
    )
    argumentParser.add_argument(
        "--board",
        choices=("cyton", "daisy"),
        default="cyton",
        help="Board mode used by the quick pipeline test",
    )
    return argumentParser


def runQuickCheck(boardName: str) -> int:
    boardType = BoardType.CYTON if boardName == "cyton" else BoardType.CYTON_DAISY
    sourceConfiguration = SourceConfiguration(
        boardType=boardType,
        portName="synthetic",
        blockSize=250 if boardType is BoardType.CYTON else 125,
    )
    dataSource = SyntheticDataSource(sourceConfiguration)
    channelNames = tuple(
        f"CH{channelIndex + 1}" for channelIndex in range(boardType.channelCount)
    )
    channelProcessor = ChannelProcessor(
        sampleRate=boardType.sampleRate,
        channelNames=channelNames,
        filterFactory=createDefaultFilterFactory(),
    )
    channelProcessor.applyConfiguration(
        ChannelConfiguration(
            channelName="CH1",
            filters=(
                FilterConfiguration(
                    filterType="bandPass",
                    parameters=(
                        ("lowCutoff", 1.0),
                        ("highCutoff", 40.0),
                        ("order", 4.0),
                    ),
                ),
                FilterConfiguration(
                    filterType="notch",
                    parameters=(("centerFrequency", 50.0), ("qualityFactor", 30.0)),
                ),
            ),
            version=2,
        )
    )

    dataSource.connect()
    dataSource.start()
    try:
        rawBlock = dataSource.readBlock()
        processedBlock = channelProcessor.process(rawBlock)
    finally:
        dataSource.stop()
        dataSource.disconnect()

    if rawBlock.values.shape != processedBlock.values.shape:
        print("Quick check failed: output shape changed", file=sys.stderr)
        return 1
    if rawBlock.values.flags.writeable:
        print("Quick check failed: raw data is mutable", file=sys.stderr)
        return 1
    if not np.all(np.isfinite(processedBlock.values)):
        print("Quick check failed: processed data contains invalid values", file=sys.stderr)
        return 1

    print("Homemade OpenBCI GUI quick check: PASS")
    print(f"Board: {boardType.value}")
    print(f"Channels: {rawBlock.channelCount}")
    print(f"Sample rate: {rawBlock.sampleRate:g} Hz")
    print(f"Samples processed: {rawBlock.sampleCount}")
    print("CH1 filters: bandPass 1-40 Hz -> notch 50 Hz")
    print("Raw data: immutable and preserved")
    return 0


def runGui() -> int:
    try:
        from queue import Empty

        from PySide6.QtCore import QObject, QTimer, Signal
        from PySide6.QtWidgets import QApplication, QFileDialog

        from homemadeOpenBciGui.application.acquisitionState import AcquisitionState
        from homemadeOpenBciGui.application.acquisitionWorker import AcquisitionWorker
        from homemadeOpenBciGui.application.boundedPipelineQueue import BoundedPipelineQueue
        from homemadeOpenBciGui.application.processingWorker import ProcessingWorker
        from homemadeOpenBciGui.infrastructure.syntheticDataSource import (
            RealtimeSyntheticDataSource,
        )
        from homemadeOpenBciGui.infrastructure.serialDataSource import SerialDataSource, availableSerialPorts
        from homemadeOpenBciGui.infrastructure.numpySessionStorage import NumpySessionStorage
        from homemadeOpenBciGui.infrastructure.virtualCytonProcess import VirtualCytonProcess
        from homemadeOpenBciGui.domain.session import RecordingSession
        from homemadeOpenBciGui.presentation.signalDisplayModel import SignalDisplayModel
        from homemadeOpenBciGui.presentation.mainPresenter import MainPresenter
        from homemadeOpenBciGui.presentation.mainView import MainWindow
    except ModuleNotFoundError:
        print(
            "PySide6 is not installed. Run without --gui for the quick check.",
            file=sys.stderr,
        )
        return 2

    class GuiEventBridge(QObject):
        errorSignal = Signal(str)

    class GuiRuntimeActions:
        def __init__(self, mainWindow: MainWindow) -> None:
            self.mainWindow = mainWindow
            self.presenter: MainPresenter | None = None
            self.sourceConfiguration: SourceConfiguration | None = None
            self.rawQueue = None
            self.processedQueue = None
            self.acquisitionWorker = None
            self.processingWorker = None
            self.channelProcessor = None
            self.sourceType = "synthetic"
            self.rawBlocksByIndex = {}
            self.session = None
            self.displayModel = None
            self.updateTimer = QTimer()
            self.updateTimer.setInterval(30)
            self.updateTimer.timeout.connect(self._displayNewestBlock)
            self.eventBridge = GuiEventBridge()
            self.eventBridge.errorSignal.connect(self.mainWindow.showError)
            self.mainWindow.saveButton.clicked.connect(self.saveSession)
            self.simulatorProcess = VirtualCytonProcess()
            self.mainWindow.simulatorStartButton.clicked.connect(self.startSimulator)
            self.mainWindow.simulatorStopButton.clicked.connect(self.stopSimulator)

        def connect(self, portName: str, sourceType: str, boardName: str) -> None:
            boardType = (
                BoardType.CYTON if boardName == "cyton" else BoardType.CYTON_DAISY
            )
            if sourceType == "virtual":
                if not self.simulatorProcess.isRunning or self.simulatorProcess.portName is None:
                    self.mainWindow.showError("Turn the virtual simulator on before connecting")
                    return
                portName = self.simulatorProcess.portName
            self.sourceConfiguration = SourceConfiguration(boardType=boardType, portName=portName, blockSize=25)
            channelNames = tuple(
                f"CH{channelIndex + 1}"
                for channelIndex in range(boardType.channelCount)
            )
            self.mainWindow.configureChannels(channelNames)
            self.sourceType = sourceType
            self.displayModel = SignalDisplayModel(boardType.channelCount, boardType.sampleRate)
            self.presenter.updateState(AcquisitionState.CONNECTED)

        def start(self) -> None:
            if self.sourceConfiguration is None:
                self.mainWindow.showError("Connect a source before starting")
                return
            boardType = self.sourceConfiguration.boardType
            channelNames = tuple(
                f"CH{channelIndex + 1}"
                for channelIndex in range(boardType.channelCount)
            )
            self.channelProcessor = ChannelProcessor(
                boardType.sampleRate, channelNames, createDefaultFilterFactory()
            )
            for channelName in channelNames:
                self.channelProcessor.applyConfiguration(
                    ChannelConfiguration(
                    channelName,
                    (
                        FilterConfiguration(
                            "bandPass",
                            (("lowCutoff", 1.0), ("highCutoff", 40.0), ("order", 4.0)),
                        ),
                        FilterConfiguration(
                            "notch",
                            (("centerFrequency", 50.0), ("qualityFactor", 30.0)),
                        ),
                    ),
                    version=2,
                    )
                )
            self.rawQueue = BoundedPipelineQueue(capacity=32)
            self.processedQueue = BoundedPipelineQueue(capacity=32)
            source = (
                RealtimeSyntheticDataSource(self.sourceConfiguration)
                if self.sourceType == "synthetic"
                else SerialDataSource(self.sourceConfiguration)
            )
            self.rawBlocksByIndex = {}
            self.session = RecordingSession(
                f"openbci-{int(__import__('time').time())}",
                tuple(self.channelProcessor.configurationFor(name) for name in channelNames),
            )
            self.processingWorker = ProcessingWorker(
                self.rawQueue,
                self.processedQueue,
                self.channelProcessor,
                rawBlockConsumer=self._preserveRawBlock,
                eventHandler=lambda event: self.eventBridge.errorSignal.emit(event.message),
            )
            self.acquisitionWorker = AcquisitionWorker(
                source,
                self.rawQueue,
                eventHandler=lambda event: self.eventBridge.errorSignal.emit(event.message),
            )
            self.processingWorker.start()
            self.acquisitionWorker.start()
            self.updateTimer.start()
            self.presenter.updateState(AcquisitionState.STREAMING)
            self.mainWindow.saveButton.setEnabled(False)

        def stop(self) -> None:
            self.updateTimer.stop()
            if self.acquisitionWorker is not None:
                self.acquisitionWorker.requestStop()
                self.acquisitionWorker.join(2.0)
            if self.processingWorker is not None:
                self.processingWorker.requestStop()
                self.processingWorker.join(2.0)
            self._displayNewestBlock()
            if self.session is not None:
                self.session.finish()
                self.mainWindow.saveButton.setEnabled(bool(self.session.rawBlocks))
            self.presenter.updateState(AcquisitionState.CONNECTED)

        def shutdown(self) -> None:
            if self.presenter is not None and self.presenter.currentState is AcquisitionState.STREAMING:
                self.stop()
            self.simulatorProcess.stop()

        def startSimulator(self) -> None:
            if self.simulatorProcess.isRunning:
                return
            boardName = self.mainWindow.boardSelect.currentData()
            try:
                portName = self.simulatorProcess.start(boardName)
                self.mainWindow.portInput.setCurrentText(portName)
                self.mainWindow.simulatorStatusLabel.setText(f"on — {portName}")
                self.mainWindow.simulatorStartButton.setEnabled(False)
                self.mainWindow.simulatorStopButton.setEnabled(True)
                self.mainWindow.boardSelect.setEnabled(False)
            except Exception as error:
                self.mainWindow.showError(str(error))

        def stopSimulator(self) -> None:
            if self.presenter is not None and self.presenter.currentState is AcquisitionState.STREAMING:
                self.mainWindow.showError("Stop acquisition before turning the simulator off")
                return
            self.simulatorProcess.stop()
            self.mainWindow.simulatorStatusLabel.setText("off")
            self.mainWindow.simulatorStartButton.setEnabled(True)
            self.mainWindow.simulatorStopButton.setEnabled(False)
            self.mainWindow.boardSelect.setEnabled(True)

        def _displayNewestBlock(self) -> None:
            if self.processedQueue is None:
                return
            receivedBlock = False
            while not self.processedQueue.isEmpty():
                try:
                    processedBlock = self.processedQueue.get(timeout=0.0)
                    self.processedQueue.taskDone()
                except Empty:
                    break
                rawBlock = self.rawBlocksByIndex.pop(processedBlock.sourceStartSampleIndex, None)
                if rawBlock is not None and self.displayModel is not None:
                    self.displayModel.append(rawBlock, processedBlock)
                    if self.session is not None:
                        self.session.addProcessedBlock(processedBlock)
                    receivedBlock = True
            if receivedBlock:
                self.mainWindow.displaySignals(self.displayModel)

        def _preserveRawBlock(self, rawBlock) -> None:
            self.rawBlocksByIndex[rawBlock.startSampleIndex] = rawBlock
            if self.session is not None:
                self.session.addRawBlock(rawBlock)

        def saveSession(self) -> None:
            if self.session is None or self.session.endedAt is None:
                self.mainWindow.showError("Stop acquisition before saving the session")
                return
            destination, unusedFilter = QFileDialog.getSaveFileName(
                self.mainWindow, "Save OpenBCI session", self.session.sessionId, "OpenBCI session (*.npz)"
            )
            if not destination:
                return
            try:
                from pathlib import Path
                NumpySessionStorage().save(self.session, Path(destination).with_suffix(""))
                self.mainWindow.statusLabel.setText("session saved")
                self.mainWindow.saveButton.setEnabled(False)
            except Exception as error:
                self.mainWindow.showError(str(error))

    application = QApplication(sys.argv)
    mainWindow = MainWindow()
    mainWindow.configurePorts(availableSerialPorts())
    runtimeActions = GuiRuntimeActions(mainWindow)
    presenter = MainPresenter(mainWindow, runtimeActions)
    runtimeActions.presenter = presenter
    mainWindow.bindPresenter(presenter)
    application.aboutToQuit.connect(runtimeActions.shutdown)
    mainWindow.show()
    return application.exec()


def main() -> int:
    arguments = createArgumentParser().parse_args()
    if arguments.gui:
        return runGui()
    return runQuickCheck(arguments.board)


if __name__ == "__main__":
    raise SystemExit(main())
