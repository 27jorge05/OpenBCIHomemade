"""Processing stage joining raw and processed bounded queues."""

from collections.abc import Callable
from queue import Empty
from threading import Event, Thread
from time import time

from homemadeOpenBciGui.domain.channelProcessor import ChannelProcessor
from homemadeOpenBciGui.domain.errors import (
    ApplicationError,
    ApplicationEvent,
    ErrorCode,
    EventSeverity,
)
from homemadeOpenBciGui.domain.signalBlock import ProcessedSignalBlock, RawSignalBlock

from .boundedPipelineQueue import BoundedPipelineQueue


RawBlockConsumer = Callable[[RawSignalBlock], None]


class ProcessingWorker:
    def __init__(
        self,
        inputQueue: BoundedPipelineQueue[RawSignalBlock],
        outputQueue: BoundedPipelineQueue[ProcessedSignalBlock],
        channelProcessor: ChannelProcessor,
        rawBlockConsumer: RawBlockConsumer | None = None,
        eventHandler: Callable[[ApplicationEvent], None] | None = None,
    ) -> None:
        self.inputQueue = inputQueue
        self.outputQueue = outputQueue
        self.channelProcessor = channelProcessor
        self.rawBlockConsumer = rawBlockConsumer or (lambda block: None)
        self.eventHandler = eventHandler or (lambda event: None)
        self._stopEvent = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopEvent.clear()
        self._thread = Thread(target=self._run, name="processingWorker", daemon=True)
        self._thread.start()

    def requestStop(self) -> None:
        self._stopEvent.set()

    def join(self, timeout: float | None = None) -> bool:
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _run(self) -> None:
        while not self._stopEvent.is_set() or not self.inputQueue.isEmpty():
            try:
                rawBlock = self.inputQueue.get(timeout=0.05)
            except Empty:
                continue
            try:
                self.rawBlockConsumer(rawBlock)
                processedBlock = self.channelProcessor.process(rawBlock)
                self.outputQueue.put(processedBlock, timeout=0.1)
            except ApplicationError as error:
                self._reportError(error.code, error.message)
                self._stopEvent.set()
                break
            except Exception as error:
                self._reportError(ErrorCode.INVALID_STATE, str(error))
                self._stopEvent.set()
                break
            finally:
                self.inputQueue.taskDone()

    def _reportError(self, code: ErrorCode, message: str) -> None:
        self.eventHandler(
            ApplicationEvent(
                severity=EventSeverity.ERROR,
                component="processingWorker",
                message=message,
                timestamp=time(),
                context={
                    "errorCode": code.value,
                    "pendingInputCount": self.inputQueue.metrics().currentSize,
                },
            )
        )
