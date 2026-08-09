"""Independent PySide6 control panel for the virtual Cyton service."""

from __future__ import annotations

import threading

from .configuration import SignalParameters, SimulationConfiguration
from .simulator import VirtualCyton


def runControlPanel() -> int:
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import (
            QApplication, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
            QLabel, QMainWindow, QMessageBox, QPushButton, QSpinBox,
            QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
        )
    except ModuleNotFoundError as error:
        raise RuntimeError("PySide6 is required for the simulator control panel") from error

    class SimulatorControlWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.device: VirtualCyton | None = None
            self.worker: threading.Thread | None = None
            self.setWindowTitle("Virtual Cyton Control")
            self.resize(720, 560)
            self._buildInterface()
            self.metricsTimer = QTimer(self)
            self.metricsTimer.setInterval(250)
            self.metricsTimer.timeout.connect(self._refreshMetrics)

        def _buildInterface(self) -> None:
            self.boardSelect = QComboBox()
            self.boardSelect.addItem("Cyton — 8 channels / 250 Hz", "cyton")
            self.boardSelect.addItem("Daisy — 16 channels / 125 Hz", "daisy")
            self.profileSelect = QComboBox()
            self.profileSelect.addItem("Realistic EEG + artifacts", "realistic")
            self.profileSelect.addItem("Basic deterministic waves", "basic")
            self.outputCount = QSpinBox()
            self.outputCount.setRange(1, 16)
            self.outputCount.setValue(2)
            self.speedMultiplier = self._doubleControl(0.1, 20.0, 1.0, 0.1)
            self.amplitudeScale = self._doubleControl(0.0, 10.0, 1.0, 0.1)
            self.noiseScale = self._doubleControl(0.0, 10.0, 1.0, 0.1)
            self.artifactScale = self._doubleControl(0.0, 10.0, 1.0, 0.1)
            self.mainsFrequency = self._doubleControl(0.0, 124.0, 50.0, 10.0)
            self.alphaFrequency = self._doubleControl(1.0, 40.0, 10.2, 0.1)
            configurationLayout = QFormLayout()
            for label, control in (
                ("Board", self.boardSelect), ("Profile", self.profileSelect),
                ("Independent outputs", self.outputCount), ("Speed multiplier", self.speedMultiplier),
                ("Signal amplitude", self.amplitudeScale), ("Noise", self.noiseScale),
                ("Artifacts", self.artifactScale), ("Mains frequency (Hz)", self.mainsFrequency),
                ("Alpha frequency (Hz)", self.alphaFrequency),
            ):
                configurationLayout.addRow(label, control)
            self.startButton = QPushButton("Start simulation")
            self.stopButton = QPushButton("Stop simulation")
            self.stopButton.setEnabled(False)
            self.startButton.clicked.connect(self.startSimulation)
            self.stopButton.clicked.connect(self.stopSimulation)
            buttonLayout = QHBoxLayout()
            buttonLayout.addWidget(self.startButton)
            buttonLayout.addWidget(self.stopButton)
            self.statusLabel = QLabel("Stopped")
            self.metricsLabel = QLabel("Packets: 0 | Dropped writes: 0 | Scheduler lag: 0 ms")
            self.portTable = QTableWidget(0, 3)
            self.portTable.setHorizontalHeaderLabels(("Output", "Stable link", "PTY target"))
            self.portTable.horizontalHeader().setStretchLastSection(True)
            rootLayout = QVBoxLayout()
            rootLayout.addLayout(configurationLayout)
            rootLayout.addLayout(buttonLayout)
            rootLayout.addWidget(self.statusLabel)
            rootLayout.addWidget(self.metricsLabel)
            rootLayout.addWidget(self.portTable)
            container = QWidget()
            container.setLayout(rootLayout)
            self.setCentralWidget(container)

        @staticmethod
        def _doubleControl(minimum: float, maximum: float, value: float, step: float):
            control = QDoubleSpinBox()
            control.setRange(minimum, maximum)
            control.setValue(value)
            control.setSingleStep(step)
            control.setDecimals(2)
            return control

        def _configuration(self) -> SimulationConfiguration:
            return SimulationConfiguration(
                boardName=self.boardSelect.currentData(), signalProfile=self.profileSelect.currentData(),
                outputCount=self.outputCount.value(), speedMultiplier=self.speedMultiplier.value(),
                signalParameters=SignalParameters(
                    amplitudeScale=self.amplitudeScale.value(), noiseScale=self.noiseScale.value(),
                    artifactScale=self.artifactScale.value(), mainsFrequency=self.mainsFrequency.value(),
                    alphaFrequency=self.alphaFrequency.value(),
                ),
            )

        def startSimulation(self) -> None:
            if self.device is not None:
                return
            try:
                self.device = VirtualCyton(configuration=self._configuration(), guiCompatible=True)
            except Exception as error:
                self.device = None
                QMessageBox.critical(self, "Simulator error", str(error))
                return
            self.worker = threading.Thread(target=self.device.run, name="virtualCyton", daemon=True)
            self.worker.start()
            self._renderPorts()
            self._setConfigurationEnabled(False)
            self.startButton.setEnabled(False)
            self.stopButton.setEnabled(True)
            self.statusLabel.setText("Running — clients control streaming with b/s")
            self.metricsTimer.start()

        def stopSimulation(self) -> None:
            device = self.device
            if device is None:
                return
            device.running = False
            if self.worker is not None:
                self.worker.join(timeout=2.0)
            device.close()
            self.device = None
            self.worker = None
            self.metricsTimer.stop()
            self._setConfigurationEnabled(True)
            self.startButton.setEnabled(True)
            self.stopButton.setEnabled(False)
            self.statusLabel.setText("Stopped")
            self.portTable.setRowCount(0)

        def _setConfigurationEnabled(self, enabled: bool) -> None:
            for control in (self.boardSelect, self.profileSelect, self.outputCount, self.speedMultiplier,
                            self.amplitudeScale, self.noiseScale, self.artifactScale,
                            self.mainsFrequency, self.alphaFrequency):
                control.setEnabled(enabled)

        def _renderPorts(self) -> None:
            if self.device is None:
                return
            ports = self.device.publishedPorts
            self.portTable.setRowCount(len(ports))
            for row, port in enumerate(ports):
                self.portTable.setItem(row, 0, QTableWidgetItem(str(port.index + 1)))
                self.portTable.setItem(row, 1, QTableWidgetItem(port.stableLink or ""))
                self.portTable.setItem(row, 2, QTableWidgetItem(port.portName))

        def _refreshMetrics(self) -> None:
            if self.device is None:
                return
            metrics = self.device.metrics
            self.metricsLabel.setText(
                f"Packets: {metrics.generatedPackets} | Dropped writes: {metrics.droppedWrites} | "
                f"Scheduler lag: {metrics.maximumSchedulerLagSeconds * 1000:.2f} ms"
            )

        def closeEvent(self, event) -> None:
            self.stopSimulation()
            super().closeEvent(event)

    application = QApplication.instance() or QApplication([])
    window = SimulatorControlWindow()
    window.show()
    return application.exec()


def main() -> int:
    return runControlPanel()


if __name__ == "__main__":
    raise SystemExit(main())
