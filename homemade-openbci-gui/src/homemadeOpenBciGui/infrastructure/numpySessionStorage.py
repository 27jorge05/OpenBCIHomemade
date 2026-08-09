"""Portable session storage: compressed numeric data plus readable JSON metadata."""

import json
from pathlib import Path

import numpy as np

from homemadeOpenBciGui.domain.errors import ValidationError
from homemadeOpenBciGui.domain.session import RecordingSession, SessionStorage


class NumpySessionStorage(SessionStorage):
    def save(self, session: RecordingSession, destination: Path) -> None:
        destination = destination.resolve()
        metadataPath = destination.with_suffix(".json")
        dataPath = destination.with_suffix(".npz")
        if metadataPath.exists() or dataPath.exists():
            raise ValidationError("Session destination already exists")
        destination.parent.mkdir(parents=True, exist_ok=True)
        rawValues = self._joinValues(session.rawBlocks)
        processedValues = self._joinValues(session.processedBlocks)
        missingSamples = (
            np.concatenate([block.missingSamples for block in session.rawBlocks])
            if session.rawBlocks
            else np.empty(0, dtype=np.bool_)
        )
        np.savez_compressed(
            dataPath,
            rawValues=rawValues,
            processedValues=processedValues,
            missingSamples=missingSamples,
        )
        metadata = {
            "schemaVersion": 1,
            "sessionId": session.sessionId,
            "startedAt": session.startedAt.isoformat(),
            "endedAt": session.endedAt.isoformat() if session.endedAt else None,
            "channelCount": int(rawValues.shape[0]) if rawValues.ndim == 2 else 0,
            "sampleRate": session.rawBlocks[0].sampleRate if session.rawBlocks else None,
            "sampleCount": int(rawValues.shape[1]) if rawValues.ndim == 2 else 0,
            "channelConfigurations": [self._configurationData(item) for item in session.channelConfigurations],
            "events": [
                {
                    "severity": event.severity.value,
                    "component": event.component,
                    "message": event.message,
                    "timestamp": event.timestamp,
                    "context": dict(event.context),
                }
                for event in session.events
            ],
        }
        try:
            metadataPath.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        except Exception:
            dataPath.unlink(missing_ok=True)
            raise

    @staticmethod
    def _joinValues(blocks: list) -> np.ndarray:
        if not blocks:
            return np.empty((0, 0), dtype=np.float64)
        return np.concatenate([block.values for block in blocks], axis=1)

    @staticmethod
    def _configurationData(configuration) -> dict:
        return {
            "channelName": configuration.channelName,
            "version": configuration.version,
            "isProcessingEnabled": configuration.isProcessingEnabled,
            "filters": [
                {
                    "filterType": item.filterType,
                    "parameters": dict(item.parameters),
                    "isEnabled": item.isEnabled,
                    "schemaVersion": item.schemaVersion,
                }
                for item in configuration.filters
            ],
        }
