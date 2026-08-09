"""Data source that owns the sibling virtual-cyton simulator process."""

from homemadeOpenBciGui.domain.dataSource import DataSource, SourceConfiguration
from homemadeOpenBciGui.domain.errors import InvalidStateError

from .serialDataSource import SerialDataSource
from .virtualCytonProcess import VirtualCytonProcess


class VirtualCytonDataSource(DataSource):
    def __init__(self, configuration: SourceConfiguration) -> None:
        self.configuration = configuration
        self._simulator = VirtualCytonProcess()
        self._serialSource: SerialDataSource | None = None

    def connect(self) -> None:
        if self._simulator.isRunning:
            return
        boardName = "daisy" if self.configuration.boardType.channelCount == 16 else "cyton"
        try:
            portName = self._simulator.start(boardName)
            serialConfiguration = SourceConfiguration(
                self.configuration.boardType,
                portName,
                self.configuration.blockSize,
            )
            self._serialSource = SerialDataSource(serialConfiguration)
            self._serialSource.connect()
        except Exception:
            self.disconnect()
            raise

    def start(self) -> None:
        if self._serialSource is None:
            raise InvalidStateError("Virtual Cyton source must be connected before starting")
        self._serialSource.start()

    def readBlock(self):
        if self._serialSource is None:
            raise InvalidStateError("Virtual Cyton source must be connected before reading")
        return self._serialSource.readBlock()

    def stop(self) -> None:
        if self._serialSource is not None:
            self._serialSource.stop()

    def disconnect(self) -> None:
        if self._serialSource is not None:
            self._serialSource.disconnect()
            self._serialSource = None
        self._simulator.stop()
