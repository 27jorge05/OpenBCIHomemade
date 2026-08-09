"""Friendly PySide6 dashboard inspired by the core OpenBCI GUI plots."""

from .mainPresenter import MainPresenter, MainViewState
from .signalDisplayModel import DisplayMode, SignalDisplayModel, SignalMode


try:
    import pyqtgraph as plotGraph
    from PySide6.QtCore import Qt, Slot
    from PySide6.QtWidgets import (
        QComboBox,
        QDoubleSpinBox,
        QFormLayout,
        QGroupBox,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QSplitter,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError:
    PYSIDE_AVAILABLE = False

    class MainWindow:
        def __init__(self) -> None:
            raise RuntimeError("PySide6 is required to create the GUI; install project dependencies")
else:
    PYSIDE_AVAILABLE = True

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.presenter: MainPresenter | None = None
            self.rawCurves = []
            self.processedCurves = []
            self.channelPlots = []
            self.setWindowTitle("Homemade OpenBCI GUI")
            self.resize(1280, 780)
            self._buildInterface()

        def _buildInterface(self) -> None:
            self.sourceSelect = QComboBox()
            self.sourceSelect.addItem("Virtual Cyton simulator", "virtual")
            self.sourceSelect.addItem("Synthetic demo (internal)", "synthetic")
            self.sourceSelect.addItem("Cyton serial / virtual dongle", "serial")
            self.boardSelect = QComboBox()
            self.boardSelect.addItem("Cyton — 8 channels / 250 Hz", "cyton")
            self.boardSelect.addItem("Daisy — 16 channels / 125 Hz", "daisy")
            self.portInput = QComboBox()
            self.portInput.setEditable(True)
            self.portInput.addItem("synthetic")
            self.portInput.lineEdit().setPlaceholderText("/dev/ttyUSB0 or /dev/pts/N")
            self.connectButton = QPushButton("Connect")
            self.startButton = QPushButton("Start")
            self.stopButton = QPushButton("Stop")
            self.saveButton = QPushButton("Save session")
            self.saveButton.setEnabled(False)
            self.statusLabel = QLabel("disconnected")

            self.simulatorStartButton = QPushButton("Turn simulator on")
            self.simulatorStopButton = QPushButton("Turn simulator off")
            self.simulatorStopButton.setEnabled(False)
            self.simulatorStatusLabel = QLabel("off")
            simulatorGroup = QGroupBox("Virtual Cyton simulator")
            simulatorLayout = QFormLayout(simulatorGroup)
            simulatorButtons = QHBoxLayout()
            simulatorButtons.addWidget(self.simulatorStartButton)
            simulatorButtons.addWidget(self.simulatorStopButton)
            simulatorLayout.addRow(simulatorButtons)
            simulatorLayout.addRow("Simulator status", self.simulatorStatusLabel)

            connectionGroup = QGroupBox("Acquisition")
            connectionLayout = QFormLayout(connectionGroup)
            connectionLayout.addRow("Source", self.sourceSelect)
            connectionLayout.addRow("Board", self.boardSelect)
            connectionLayout.addRow("Port / endpoint", self.portInput)
            buttonRow = QHBoxLayout()
            for button in (self.connectButton, self.startButton, self.stopButton):
                buttonRow.addWidget(button)
            connectionLayout.addRow(buttonRow)
            connectionLayout.addRow("Status", self.statusLabel)

            self.channelList = QListWidget()
            filterGroup = QGroupBox("Channels")
            filterLayout = QVBoxLayout(filterGroup)
            filterLayout.addWidget(self.channelList)
            filterLayout.addWidget(QLabel("Processing: band-pass 1–40 Hz → notch 50 Hz"))

            displayGroup = QGroupBox("Display")
            displayLayout = QFormLayout(displayGroup)
            self.plotTypeSelect = QComboBox()
            self.plotTypeSelect.addItem("Time series", DisplayMode.TIME_SERIES)
            self.plotTypeSelect.addItem("FFT spectrum", DisplayMode.FFT)
            self.plotTypeSelect.addItem("Band power", DisplayMode.BAND_POWER)
            self.signalTypeSelect = QComboBox()
            self.signalTypeSelect.addItem("Processed", SignalMode.PROCESSED)
            self.signalTypeSelect.addItem("Raw", SignalMode.RAW)
            self.signalTypeSelect.addItem("Raw + processed", SignalMode.BOTH)
            self.windowSeconds = QDoubleSpinBox()
            self.windowSeconds.setRange(0.5, 30.0)
            self.windowSeconds.setValue(5.0)
            self.windowSeconds.setSuffix(" s")
            self.verticalScale = QComboBox()
            for scaleValue in (25, 50, 100, 200, 500, 1000):
                self.verticalScale.addItem(f"±{scaleValue} µV", float(scaleValue))
            self.verticalScale.setCurrentIndex(2)
            displayLayout.addRow("Plot", self.plotTypeSelect)
            displayLayout.addRow("Signal", self.signalTypeSelect)
            displayLayout.addRow("Window", self.windowSeconds)
            displayLayout.addRow("Suggested scale", self.verticalScale)

            leftPanel = QWidget()
            leftLayout = QVBoxLayout(leftPanel)
            leftLayout.addWidget(simulatorGroup)
            leftLayout.addWidget(connectionGroup)
            leftLayout.addWidget(filterGroup)
            leftLayout.addWidget(displayGroup)
            leftLayout.addWidget(self.saveButton)

            self.plotContainer = QWidget()
            self.plotGrid = QGridLayout(self.plotContainer)
            self.plotGrid.setContentsMargins(2, 2, 2, 2)
            self.plotGrid.setSpacing(4)
            self.plotScroll = QScrollArea()
            self.plotScroll.setWidgetResizable(True)
            self.plotScroll.setWidget(self.plotContainer)
            self.sampleStatus = QLabel("No signal blocks received")
            rightPanel = QWidget()
            rightLayout = QVBoxLayout(rightPanel)
            rightLayout.addWidget(self.plotScroll)
            rightLayout.addWidget(self.sampleStatus)

            splitter = QSplitter()
            splitter.addWidget(leftPanel)
            splitter.addWidget(rightPanel)
            splitter.setStretchFactor(1, 1)
            self.setCentralWidget(splitter)

        def bindPresenter(self, presenter: MainPresenter) -> None:
            self.presenter = presenter
            self.connectButton.clicked.connect(self._connectRequested)
            self.startButton.clicked.connect(presenter.startRequested)
            self.stopButton.clicked.connect(presenter.stopRequested)
            presenter.updateState(presenter.currentState)

        @Slot()
        def _connectRequested(self) -> None:
            if self.presenter is not None:
                self.presenter.connectRequested(self.portInput.currentText(), self.sourceSelect.currentData(), self.boardSelect.currentData())

        def configurePorts(self, portNames: tuple[str, ...]) -> None:
            currentPort = self.portInput.currentText()
            self.portInput.clear()
            self.portInput.addItem("synthetic")
            self.portInput.addItems(portNames)
            self.portInput.setCurrentText(currentPort)

        def configureChannels(self, channelNames: tuple[str, ...]) -> None:
            self.channelList.clear()
            for channelName in channelNames:
                item = QListWidgetItem(channelName)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
                self.channelList.addItem(item)
            while self.plotGrid.count():
                layoutItem = self.plotGrid.takeAt(0)
                if layoutItem.widget() is not None:
                    layoutItem.widget().deleteLater()
            self.channelPlots = []
            self.rawCurves = []
            self.processedCurves = []
            columnCount = 2 if len(channelNames) <= 8 else 4
            for index, channelName in enumerate(channelNames):
                channelPlot = plotGraph.PlotWidget(title=channelName)
                channelPlot.showGrid(x=True, y=True, alpha=0.2)
                channelPlot.setMinimumHeight(170)
                channelPlot.disableAutoRange()
                color = plotGraph.intColor(index, len(channelNames))
                self.channelPlots.append(channelPlot)
                self.rawCurves.append(channelPlot.plot(pen=plotGraph.mkPen(color, width=1, style=Qt.DashLine)))
                self.processedCurves.append(channelPlot.plot(pen=plotGraph.mkPen(color, width=2)))
                self.plotGrid.addWidget(channelPlot, index // columnCount, index % columnCount)

        def displaySignals(self, displayModel: SignalDisplayModel) -> None:
            displayModel.setWindowSeconds(self.windowSeconds.value())
            displayMode = DisplayMode(self.plotTypeSelect.currentData())
            signalMode = SignalMode(self.signalTypeSelect.currentData())
            for index, (channelPlot, rawCurve, processedCurve) in enumerate(zip(self.channelPlots, self.rawCurves, self.processedCurves)):
                visible = self.channelList.item(index).checkState() == Qt.Checked
                series = displayModel.series(index, displayMode, signalMode)
                channelPlot.setVisible(visible)
                self._setCurve(rawCurve, series.xValues, series.rawValues, 0.0, visible)
                self._setCurve(processedCurve, series.xValues, series.processedValues, 0.0, visible)
                self._configureAxes(channelPlot, displayMode)
            self.sampleStatus.setText(
                f"Channels: {displayModel.channelCount} | Sample rate: {displayModel.sampleRate:g} Hz | Window: {displayModel.windowSeconds:g} s"
            )

        @staticmethod
        def _setCurve(curve, xValues, yValues, offset: float, visible: bool) -> None:
            curve.setVisible(visible and yValues is not None)
            if visible and yValues is not None:
                curve.setData(xValues, yValues + offset)

        def _configureAxes(self, signalPlot, displayMode: DisplayMode) -> None:
            if displayMode is DisplayMode.TIME_SERIES:
                scaleValue = self.verticalScale.currentData()
                signalPlot.disableAutoRange()
                signalPlot.setLabel("bottom", "Time", units="s")
                signalPlot.setLabel("left", "Amplitude", units="µV")
                signalPlot.setYRange(-scaleValue, scaleValue, padding=0.0)
                signalPlot.setXRange(-self.windowSeconds.value(), 0.0, padding=0.0)
            elif displayMode is DisplayMode.FFT:
                signalPlot.enableAutoRange()
                signalPlot.setLabel("bottom", "Frequency", units="Hz")
                signalPlot.setLabel("left", "Magnitude", units="µV")
            else:
                signalPlot.enableAutoRange()
                signalPlot.setLabel("bottom", "δ θ α β γ")
                signalPlot.setLabel("left", "Power")

        @Slot(object)
        def render(self, viewState: MainViewState) -> None:
            self.statusLabel.setText(viewState.statusText)
            self.connectButton.setEnabled(viewState.canConnect)
            self.startButton.setEnabled(viewState.canStart)
            self.stopButton.setEnabled(viewState.canStop)
            for widget in (self.sourceSelect, self.boardSelect, self.portInput):
                widget.setEnabled(viewState.canConnect)

        @Slot(str)
        def showError(self, message: str) -> None:
            QMessageBox.critical(self, "Homemade OpenBCI GUI", message)
