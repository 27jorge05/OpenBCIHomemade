"""Cooperative acquisition worker that never touches GUI objects."""

from collections.abc import Callable
from threading import Event, Thread
from time import time

from homemadeOpenBciGui.domain.dataSource import DataSource
from homemadeOpenBciGui.domain.errors import (
    ApplicationError,
    ApplicationEvent,
    ErrorCode,
    EventSeverity,
)
from homemadeOpenBciGui.domain.signalBlock import RawSignalBlock

from .acquisitionState import AcquisitionState, AcquisitionStateMachine
from .boundedPipelineQueue import BoundedPipelineQueue


EventHandler = Callable[[ApplicationEvent], None]


class AcquisitionWorker:
    def __init__(
        self,
        dataSource: DataSource,
        outputQueue: BoundedPipelineQueue[RawSignalBlock],
        eventHandler: EventHandler | None = None,
    ) -> None:
        self.dataSource = dataSource
        self.outputQueue = outputQueue
        self.eventHandler = eventHandler or (lambda event: None)
        self.stateMachine = AcquisitionStateMachine()
        self._stopEvent = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopEvent.clear()
        self._thread = Thread(target=self._run, name="acquisitionWorker", daemon=True)
        self._thread.start()

    def requestStop(self) -> None:
        self._stopEvent.set()

    def join(self, timeout: float | None = None) -> bool:
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _run(self) -> None:
        try:
            self.stateMachine.transitionTo(AcquisitionState.CONNECTING)
            self.dataSource.connect()
            self.stateMachine.transitionTo(AcquisitionState.CONNECTED)
            self.dataSource.start()
            self.stateMachine.transitionTo(AcquisitionState.STREAMING)
            while not self._stopEvent.is_set():
                signalBlock = self.dataSource.readBlock()
                self.outputQueue.put(signalBlock, timeout=0.1)
        except ApplicationError as error:
            self._reportError(error.code, error.message)
            self._transitionToError()
        except Exception as error:
            self._reportError(ErrorCode.SOURCE_FAILURE, str(error))
            self._transitionToError()
        finally:
            self._closeSource()

    def _transitionToError(self) -> None:
        try:
            self.stateMachine.transitionTo(AcquisitionState.ERROR)
        except ApplicationError:
            pass

    def _closeSource(self) -> None:
        try:
            if self.stateMachine.currentState is AcquisitionState.STREAMING:
                self.stateMachine.transitionTo(AcquisitionState.STOPPING)
            self.dataSource.stop()
        finally:
            self.dataSource.disconnect()
            if self.stateMachine.currentState is AcquisitionState.STOPPING:
                self.stateMachine.transitionTo(AcquisitionState.DISCONNECTED)
            elif self.stateMachine.currentState is AcquisitionState.CONNECTED:
                self.stateMachine.transitionTo(AcquisitionState.DISCONNECTED)

    def _reportError(self, code: ErrorCode, message: str) -> None:
        self.eventHandler(
            ApplicationEvent(
                severity=EventSeverity.ERROR,
                component="acquisitionWorker",
                message=message,
                timestamp=time(),
                context={"errorCode": code.value},
            )
        )
