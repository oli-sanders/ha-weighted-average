"""Weighted average maths, free of Home Assistant so it is easy to test."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Reading:
    """The current value and weight of one source."""

    entity_id: str
    value: float | None
    weight: float | None
    # Why the source is left out, or None if it can be counted
    excluded: str | None = None

    @property
    def counted(self) -> bool:
        """Return whether the source contributes to the average."""
        return self.excluded is None


@dataclass(frozen=True, slots=True)
class Result:
    """A weighted average and the totals behind it."""

    average: float | None
    weighted_sum: float
    total_weight: float


def weighted_average(readings: Iterable[Reading]) -> Result:
    """Return sum(value * weight) / sum(weight) over the counted readings.

    An excluded source leaves both sums, so it never drags the average
    towards zero. The average is None when no weight is left.
    """
    weighted_sum = 0.0
    total_weight = 0.0
    for reading in readings:
        if reading.counted:
            weighted_sum += reading.value * reading.weight
            total_weight += reading.weight
    average = weighted_sum / total_weight if total_weight > 0 else None
    return Result(average, weighted_sum, total_weight)
