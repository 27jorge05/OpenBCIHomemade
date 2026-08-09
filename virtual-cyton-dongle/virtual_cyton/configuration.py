"""Validated immutable configuration for the virtual Cyton service."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SignalParameters:
    amplitudeScale: float = 1.0
    noiseScale: float = 1.0
    artifactScale: float = 1.0
    mainsFrequency: float = 50.0
    alphaFrequency: float = 10.2

    def __post_init__(self) -> None:
        for name, value in (
            ("amplitudeScale", self.amplitudeScale),
            ("noiseScale", self.noiseScale),
            ("artifactScale", self.artifactScale),
        ):
            if not 0.0 <= value <= 10.0:
                raise ValueError(f"{name} must be between 0 and 10")
        if not 0.0 <= self.mainsFrequency < 125.0:
            raise ValueError("mainsFrequency must be between 0 and 125 Hz")
        if not 1.0 <= self.alphaFrequency <= 40.0:
            raise ValueError("alphaFrequency must be between 1 and 40 Hz")


@dataclass(frozen=True)
class SimulationConfiguration:
    boardName: str = "cyton"
    signalProfile: str = "realistic"
    outputCount: int = 2
    speedMultiplier: float = 1.0
    autostart: bool = False
    signalParameters: SignalParameters = field(default_factory=SignalParameters)

    def __post_init__(self) -> None:
        if self.boardName not in ("cyton", "daisy"):
            raise ValueError("boardName must be cyton or daisy")
        if self.signalProfile not in ("basic", "realistic"):
            raise ValueError("signalProfile must be basic or realistic")
        if not 1 <= self.outputCount <= 16:
            raise ValueError("outputCount must be between 1 and 16")
        if not 0.1 <= self.speedMultiplier <= 20.0:
            raise ValueError("speedMultiplier must be between 0.1 and 20")
