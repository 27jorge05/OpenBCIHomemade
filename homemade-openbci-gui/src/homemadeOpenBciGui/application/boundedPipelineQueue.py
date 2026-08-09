"""Bounded FIFO queue with explicit saturation and metrics."""

from dataclasses import dataclass
from queue import Empty, Full, Queue
from threading import Lock
from typing import Generic, TypeVar

from homemadeOpenBciGui.domain.errors import PipelineSaturatedError


ItemType = TypeVar("ItemType")


@dataclass(frozen=True)
class QueueMetrics:
    acceptedCount: int
    consumedCount: int
    saturationCount: int
    currentSize: int
    capacity: int


class BoundedPipelineQueue(Generic[ItemType]):
    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("Queue capacity must be positive")
        self._queue: Queue[ItemType] = Queue(maxsize=capacity)
        self._capacity = capacity
        self._acceptedCount = 0
        self._consumedCount = 0
        self._saturationCount = 0
        self._lock = Lock()

    def put(self, item: ItemType, timeout: float = 0.1) -> None:
        try:
            self._queue.put(item, timeout=timeout)
        except Full as error:
            with self._lock:
                self._saturationCount += 1
            raise PipelineSaturatedError("Pipeline queue reached its capacity") from error
        with self._lock:
            self._acceptedCount += 1

    def get(self, timeout: float = 0.1) -> ItemType:
        try:
            item = self._queue.get(timeout=timeout)
        except Empty:
            raise
        with self._lock:
            self._consumedCount += 1
        return item

    def taskDone(self) -> None:
        self._queue.task_done()

    def isEmpty(self) -> bool:
        return self._queue.empty()

    def metrics(self) -> QueueMetrics:
        with self._lock:
            return QueueMetrics(
                acceptedCount=self._acceptedCount,
                consumedCount=self._consumedCount,
                saturationCount=self._saturationCount,
                currentSize=self._queue.qsize(),
                capacity=self._capacity,
            )
