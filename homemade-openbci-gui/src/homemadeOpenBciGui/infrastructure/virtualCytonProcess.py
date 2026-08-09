"""Lifecycle controller for the sibling virtual-cyton-dongle process."""

import os
import select
import subprocess
import sys
from pathlib import Path

from homemadeOpenBciGui.domain.errors import InvalidStateError


class VirtualCytonProcess:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.portName: str | None = None

    @property
    def isRunning(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, boardName: str = "cyton") -> str:
        if self.isRunning and self.portName is not None:
            return self.portName
        simulatorDirectory = Path(__file__).resolve().parents[4] / "virtual-cyton-dongle"
        if not simulatorDirectory.is_dir():
            raise InvalidStateError(f"Virtual Cyton simulator was not found: {simulatorDirectory}")
        environment = os.environ.copy()
        existingPythonPath = environment.get("PYTHONPATH", "")
        environment["PYTHONPATH"] = str(simulatorDirectory) + (os.pathsep + existingPythonPath if existingPythonPath else "")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "virtual_cyton.simulator", "--board", boardName],
            cwd=simulatorDirectory,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            readyStreams, unusedWrite, unusedError = select.select([self.process.stdout], [], [], 3.0)
            if not readyStreams:
                raise InvalidStateError("Virtual Cyton simulator did not publish a port")
            self.portName = self.process.stdout.readline().strip()
            if not self.portName.startswith("/dev/"):
                raise InvalidStateError("Virtual Cyton simulator returned an invalid port")
            return self.portName
        except Exception:
            self.stop()
            raise

    def stop(self) -> None:
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=1.0)
            if self.process.stdout is not None:
                self.process.stdout.close()
            if self.process.stderr is not None:
                self.process.stderr.close()
        self.process = None
        self.portName = None
