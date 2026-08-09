"""Framework-independent MVP presenter for the main acquisition state."""

from dataclasses import dataclass
from typing import Protocol

from homemadeOpenBciGui.application.acquisitionState import AcquisitionState


@dataclass(frozen=True)
class MainViewState:
    statusText: str
    canConnect: bool
    canStart: bool
    canStop: bool


class MainView(Protocol):
    def render(self, viewState: MainViewState) -> None: ...

    def showError(self, message: str) -> None: ...


class AcquisitionActions(Protocol):
    def connect(self, portName: str, sourceType: str, boardName: str) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


class MainPresenter:
    def __init__(self, view: MainView, actions: AcquisitionActions) -> None:
        self.view = view
        self.actions = actions
        self.currentState = AcquisitionState.DISCONNECTED

    def updateState(self, state: AcquisitionState) -> None:
        self.currentState = state
        self.view.render(
            MainViewState(
                statusText=state.value,
                canConnect=state in (AcquisitionState.DISCONNECTED, AcquisitionState.ERROR),
                canStart=state is AcquisitionState.CONNECTED,
                canStop=state is AcquisitionState.STREAMING,
            )
        )

    def connectRequested(
        self,
        portName: str,
        sourceType: str = "synthetic",
        boardName: str = "cyton",
    ) -> None:
        if self.currentState not in (AcquisitionState.DISCONNECTED, AcquisitionState.ERROR):
            self.view.showError("Connection is not available in the current state")
            return
        if not portName.strip():
            self.view.showError("A serial port must be selected")
            return
        self.actions.connect(portName, sourceType, boardName)

    def startRequested(self) -> None:
        if self.currentState is not AcquisitionState.CONNECTED:
            self.view.showError("A connected source is required")
            return
        self.actions.start()

    def stopRequested(self) -> None:
        if self.currentState is not AcquisitionState.STREAMING:
            self.view.showError("Acquisition is not running")
            return
        self.actions.stop()
