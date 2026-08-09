"""Session model and persistence Strategy contract."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .channelProcessor import ChannelConfiguration
from .errors import ApplicationEvent, ValidationError
from .signalBlock import ProcessedSignalBlock, RawSignalBlock


@dataclass
class RecordingSession:
    sessionId: str
    channelConfigurations: tuple[ChannelConfiguration, ...]
    startedAt: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    endedAt: datetime | None = None
    rawBlocks: list[RawSignalBlock] = field(default_factory=list)
    processedBlocks: list[ProcessedSignalBlock] = field(default_factory=list)
    events: list[ApplicationEvent] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.sessionId.strip():
            raise ValidationError("Session identifier cannot be empty")
        self.channelConfigurations = tuple(self.channelConfigurations)

    def addRawBlock(self, rawBlock: RawSignalBlock) -> None:
        self._requireActive()
        self.rawBlocks.append(rawBlock)

    def addProcessedBlock(self, processedBlock: ProcessedSignalBlock) -> None:
        self._requireActive()
        self.processedBlocks.append(processedBlock)

    def addEvent(self, event: ApplicationEvent) -> None:
        self.events.append(event)

    def finish(self, endedAt: datetime | None = None) -> None:
        if self.endedAt is None:
            self.endedAt = endedAt or datetime.now(timezone.utc)

    def _requireActive(self) -> None:
        if self.endedAt is not None:
            raise ValidationError("Cannot add signal data to a finished session")


class SessionStorage(ABC):
    @abstractmethod
    def save(self, session: RecordingSession, destination: Path) -> None: ...
