"""Filter Strategy contracts and immutable configuration descriptions."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Mapping

import numpy as np
from numpy.typing import NDArray

from .errors import ValidationError


@dataclass(frozen=True)
class FilterConfiguration:
    filterType: str
    parameters: tuple[tuple[str, float], ...]
    isEnabled: bool = True
    schemaVersion: int = 1

    def __post_init__(self) -> None:
        if not self.filterType.strip():
            raise ValidationError("Filter type cannot be empty")
        if self.schemaVersion <= 0:
            raise ValidationError("Filter schema version must be positive")
        parameterNames = [name for name, value in self.parameters]
        if len(parameterNames) != len(set(parameterNames)):
            raise ValidationError("Filter parameter names must be unique")
        for parameterName, parameterValue in self.parameters:
            if not parameterName.strip() or not np.isfinite(parameterValue):
                raise ValidationError("Filter parameters must have names and finite values")
        object.__setattr__(self, "parameters", tuple(self.parameters))

    def parameterMap(self) -> Mapping[str, float]:
        return dict(self.parameters)

    def copyConfiguration(self) -> "FilterConfiguration":
        return FilterConfiguration(
            filterType=self.filterType,
            parameters=tuple((name, value) for name, value in self.parameters),
            isEnabled=self.isEnabled,
            schemaVersion=self.schemaVersion,
        )


class FilterStrategy(ABC):
    def __init__(self, configuration: FilterConfiguration, sampleRate: float) -> None:
        self.configuration = configuration
        self.sampleRate = sampleRate

    @abstractmethod
    def process(self, values: NDArray[np.float64]) -> NDArray[np.float64]: ...

    @abstractmethod
    def reset(self) -> None: ...
