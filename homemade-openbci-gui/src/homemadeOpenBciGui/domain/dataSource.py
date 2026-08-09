"""Strategy contract for acquisition sources."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from .errors import ValidationError
from .signalBlock import RawSignalBlock


class BoardType(str, Enum):
    CYTON = "cyton"
    CYTON_DAISY = "cytonDaisy"

    @property
    def channelCount(self) -> int:
        return 8 if self is BoardType.CYTON else 16

    @property
    def sampleRate(self) -> float:
        return 250.0 if self is BoardType.CYTON else 125.0


@dataclass(frozen=True)
class SourceConfiguration:
    boardType: BoardType
    portName: str
    blockSize: int = 25

    def __post_init__(self) -> None:
        if not self.portName.strip():
            raise ValidationError("Port name cannot be empty")
        if self.blockSize <= 0:
            raise ValidationError("Block size must be positive")


class DataSource(ABC):
    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def readBlock(self) -> RawSignalBlock: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def disconnect(self) -> None: ...
