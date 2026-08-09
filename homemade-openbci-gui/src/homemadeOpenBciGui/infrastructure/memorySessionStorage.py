"""In-memory SessionStorage test double; no file format decision implied."""

from pathlib import Path

from homemadeOpenBciGui.domain.errors import ValidationError
from homemadeOpenBciGui.domain.session import RecordingSession, SessionStorage


class MemorySessionStorage(SessionStorage):
    def __init__(self) -> None:
        self.savedSessions: dict[Path, RecordingSession] = {}

    def save(self, session: RecordingSession, destination: Path) -> None:
        normalizedDestination = destination.resolve()
        if normalizedDestination in self.savedSessions:
            raise ValidationError("Session destination already exists")
        self.savedSessions[normalizedDestination] = session
