"""Weighted average and error maths, free of Home Assistant so it is easy to test."""

from collections.abc import Iterable
from dataclasses import dataclass
import math

from .const import DIRECTION_NEGATIVE, DIRECTION_POSITIVE


@dataclass(frozen=True, slots=True)
class Reading:
    """The current value and weight of one source."""

    entity_id: str
    value: float | None
    weight: float | None
    # Why the source is left out, or None if it can be counted
    excluded: str | None = None
    # What the value was worked out from, for sources that have a target
    actual: float | None = None
    target: float | None = None
    # The entity that was read, for sources that have a fallback
    read_from: str | None = None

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


def error_size(value: float, direction: str) -> float:
    """Return the size of an error, or 0 if it is in a direction not scored."""
    if direction == DIRECTION_POSITIVE:
        return max(value, 0.0)
    if direction == DIRECTION_NEGATIVE:
        return max(-value, 0.0)
    return abs(value)


def error_score(
    readings: Iterable[Reading], method: str, direction: str
) -> float | None:
    """Score a set of errors, where 0 is perfect.

    A source whose error is in a direction not scored counts as 0 and keeps
    its weight, so the score falls as more sources come right. The score is
    None when no weight is left.
    """
    errors = [
        (error_size(reading.value, direction), reading.weight)
        for reading in readings
        if reading.counted and reading.weight > 0
    ]
    if not errors:
        return None
    if method == "max_absolute":
        return max(size for size, _ in errors)

    total_weight = sum(weight for _, weight in errors)
    if method in ("sum_absolute", "mean_absolute"):
        total = sum(size * weight for size, weight in errors)
    else:
        total = sum(size * size * weight for size, weight in errors)
    if method in ("sum_absolute", "sum_squared"):
        return total
    mean = total / total_weight
    return math.sqrt(mean) if method == "rms" else mean
