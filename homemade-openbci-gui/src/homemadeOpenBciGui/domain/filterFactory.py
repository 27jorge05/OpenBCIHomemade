"""Factory and registry for Filter Strategy construction."""

from collections.abc import Callable

from .errors import ValidationError
from .filterStrategy import FilterConfiguration, FilterStrategy


FilterBuilder = Callable[[FilterConfiguration, float], FilterStrategy]


class FilterFactory:
    def __init__(self) -> None:
        self._builders: dict[str, FilterBuilder] = {}

    def register(self, filterType: str, builder: FilterBuilder) -> None:
        normalizedType = filterType.strip()
        if not normalizedType:
            raise ValidationError("Registered filter type cannot be empty")
        if normalizedType in self._builders:
            raise ValidationError(f"Filter type is already registered: {normalizedType}")
        self._builders[normalizedType] = builder

    def create(
        self, configuration: FilterConfiguration, sampleRate: float
    ) -> FilterStrategy:
        try:
            builder = self._builders[configuration.filterType]
        except KeyError as error:
            raise ValidationError(
                f"Unknown filter type: {configuration.filterType}"
            ) from error
        return builder(configuration, sampleRate)

    def availableTypes(self) -> tuple[str, ...]:
        return tuple(sorted(self._builders))
