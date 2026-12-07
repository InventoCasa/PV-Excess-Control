"""Time-weighted net grid power for the appliance switching mode."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from math import fsum, isfinite

GridSample = tuple[datetime, float | None]


def grid_power_average(
    history: Sequence[GridSample], window_seconds: float, max_gap_seconds: float,
) -> float | None:
    """Average a complete trailing window, holding each reading until the next."""
    if len(history) < 2:
        return None

    end, latest = history[-1]
    if latest is None or not isfinite(latest):
        return None

    start = end - timedelta(seconds=window_seconds)
    contributions = []
    microsecond = timedelta(microseconds=1)
    for timestamp, watts in reversed(history[:-1]):
        gap = (end - timestamp).total_seconds()
        if gap <= 0 or gap > max_gap_seconds or watts is None or not isfinite(watts):
            return None
        duration_us = (end - max(timestamp, start)) // microsecond
        contributions.append(watts * duration_us)
        if timestamp <= start:
            return fsum(contributions) / (window_seconds * 1_000_000)
        end = timestamp

    return None
