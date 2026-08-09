"""Explicit acquisition state machine."""

from enum import Enum

from homemadeOpenBciGui.domain.errors import InvalidStateError


class AcquisitionState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    STREAMING = "streaming"
    STOPPING = "stopping"
    ERROR = "error"


class AcquisitionStateMachine:
    _allowedTransitions = {
        AcquisitionState.DISCONNECTED: {AcquisitionState.CONNECTING},
        AcquisitionState.CONNECTING: {
            AcquisitionState.CONNECTED,
            AcquisitionState.ERROR,
            AcquisitionState.DISCONNECTED,
        },
        AcquisitionState.CONNECTED: {
            AcquisitionState.STREAMING,
            AcquisitionState.DISCONNECTED,
            AcquisitionState.ERROR,
        },
        AcquisitionState.STREAMING: {
            AcquisitionState.STOPPING,
            AcquisitionState.ERROR,
        },
        AcquisitionState.STOPPING: {
            AcquisitionState.CONNECTED,
            AcquisitionState.DISCONNECTED,
            AcquisitionState.ERROR,
        },
        AcquisitionState.ERROR: {AcquisitionState.DISCONNECTED, AcquisitionState.CONNECTING},
    }

    def __init__(self) -> None:
        self.currentState = AcquisitionState.DISCONNECTED

    def transitionTo(self, nextState: AcquisitionState) -> None:
        if nextState is self.currentState:
            return
        allowedStates = self._allowedTransitions[self.currentState]
        if nextState not in allowedStates:
            raise InvalidStateError(
                f"Cannot transition from {self.currentState.value} to {nextState.value}"
            )
        self.currentState = nextState
