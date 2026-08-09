"""Structured project errors and observable events."""

from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Mapping


class ErrorCode(str, Enum):
    INVALID_CONFIGURATION = "invalidConfiguration"
    INVALID_STATE = "invalidState"
    SOURCE_FAILURE = "sourceFailure"
    PIPELINE_SATURATED = "pipelineSaturated"
    STORAGE_FAILURE = "storageFailure"


class ApplicationError(Exception):
    """Base error carrying a stable code and safe user-facing message."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ValidationError(ApplicationError):
    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.INVALID_CONFIGURATION, message)


class InvalidStateError(ApplicationError):
    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.INVALID_STATE, message)


class PipelineSaturatedError(ApplicationError):
    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.PIPELINE_SATURATED, message)


class EventSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class ApplicationEvent:
    severity: EventSeverity
    component: str
    message: str
    timestamp: float
    context: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "context", MappingProxyType(dict(self.context)))
