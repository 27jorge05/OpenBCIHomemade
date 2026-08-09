"""Stateful float64 IIR filter strategies for continuous EEG blocks."""

import numpy as np
from numpy.typing import NDArray
from scipy.signal import butter, iirnotch, sosfilt, tf2sos

from .errors import ValidationError
from .filterFactory import FilterFactory
from .filterStrategy import FilterConfiguration, FilterStrategy


def _requireParameter(parameters: dict[str, float], name: str) -> float:
    try:
        return parameters[name]
    except KeyError as error:
        raise ValidationError(f"Missing filter parameter: {name}") from error


def _validateFrequency(frequency: float, sampleRate: float, name: str) -> None:
    nyquistFrequency = sampleRate / 2.0
    if not 0.0 < frequency < nyquistFrequency:
        raise ValidationError(
            f"{name} must be greater than 0 and below Nyquist ({nyquistFrequency:g} Hz)"
        )


class IirFilterStrategy(FilterStrategy):
    def __init__(
        self,
        configuration: FilterConfiguration,
        sampleRate: float,
        secondOrderSections: NDArray[np.float64],
    ) -> None:
        super().__init__(configuration, sampleRate)
        self._secondOrderSections = np.asarray(secondOrderSections, dtype=np.float64)
        self._filterState = np.zeros((self._secondOrderSections.shape[0], 2), dtype=np.float64)

    def process(self, values: NDArray[np.float64]) -> NDArray[np.float64]:
        inputValues = np.asarray(values, dtype=np.float64)
        if inputValues.ndim != 1:
            raise ValidationError("A channel filter expects a one-dimensional signal")
        if not self.configuration.isEnabled:
            return np.array(inputValues, dtype=np.float64, copy=True)
        outputValues, self._filterState = sosfilt(
            self._secondOrderSections, inputValues, zi=self._filterState
        )
        return np.asarray(outputValues, dtype=np.float64)

    def reset(self) -> None:
        self._filterState.fill(0.0)


def createHighPass(
    configuration: FilterConfiguration, sampleRate: float
) -> IirFilterStrategy:
    parameters = dict(configuration.parameterMap())
    cutoff = _requireParameter(parameters, "cutoff")
    order = int(_requireParameter(parameters, "order"))
    _validateFrequency(cutoff, sampleRate, "High-pass cutoff")
    if order < 1 or float(order) != parameters["order"]:
        raise ValidationError("Filter order must be a positive integer")
    sections = butter(order, cutoff, btype="highpass", fs=sampleRate, output="sos")
    return IirFilterStrategy(configuration, sampleRate, sections)


def createLowPass(
    configuration: FilterConfiguration, sampleRate: float
) -> IirFilterStrategy:
    parameters = dict(configuration.parameterMap())
    cutoff = _requireParameter(parameters, "cutoff")
    order = int(_requireParameter(parameters, "order"))
    _validateFrequency(cutoff, sampleRate, "Low-pass cutoff")
    if order < 1 or float(order) != parameters["order"]:
        raise ValidationError("Filter order must be a positive integer")
    sections = butter(order, cutoff, btype="lowpass", fs=sampleRate, output="sos")
    return IirFilterStrategy(configuration, sampleRate, sections)


def createBandPass(
    configuration: FilterConfiguration, sampleRate: float
) -> IirFilterStrategy:
    parameters = dict(configuration.parameterMap())
    lowCutoff = _requireParameter(parameters, "lowCutoff")
    highCutoff = _requireParameter(parameters, "highCutoff")
    order = int(_requireParameter(parameters, "order"))
    _validateFrequency(lowCutoff, sampleRate, "Band-pass low cutoff")
    _validateFrequency(highCutoff, sampleRate, "Band-pass high cutoff")
    if lowCutoff >= highCutoff:
        raise ValidationError("Band-pass low cutoff must be below high cutoff")
    if order < 1 or float(order) != parameters["order"]:
        raise ValidationError("Filter order must be a positive integer")
    sections = butter(
        order,
        (lowCutoff, highCutoff),
        btype="bandpass",
        fs=sampleRate,
        output="sos",
    )
    return IirFilterStrategy(configuration, sampleRate, sections)


def createNotch(configuration: FilterConfiguration, sampleRate: float) -> IirFilterStrategy:
    parameters = dict(configuration.parameterMap())
    centerFrequency = _requireParameter(parameters, "centerFrequency")
    qualityFactor = _requireParameter(parameters, "qualityFactor")
    _validateFrequency(centerFrequency, sampleRate, "Notch center frequency")
    if qualityFactor <= 0.0:
        raise ValidationError("Notch quality factor must be positive")
    numerator, denominator = iirnotch(centerFrequency, qualityFactor, fs=sampleRate)
    return IirFilterStrategy(
        configuration, sampleRate, tf2sos(numerator, denominator)
    )


def createDefaultFilterFactory() -> FilterFactory:
    filterFactory = FilterFactory()
    filterFactory.register("highPass", createHighPass)
    filterFactory.register("lowPass", createLowPass)
    filterFactory.register("bandPass", createBandPass)
    filterFactory.register("notch", createNotch)
    return filterFactory
