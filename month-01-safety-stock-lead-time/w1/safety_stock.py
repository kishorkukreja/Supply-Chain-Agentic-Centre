"""Safety stock and reorder point solver. Pure functions: numbers in, numbers out.

Service level here means cycle service level: the chance that one replenishment arrives
before the shelf is empty. It is not fill rate. Stock is reviewed continuously, so if you
review once a week, add 7 days to every lead time you pass in.
"""

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm


class Buffer(NamedTuple):
    lead_time_demand: float  # expected demand while waiting for the order
    safety_stock: float

    @property
    def reorder_point(self) -> float:
        return self.lead_time_demand + self.safety_stock


def buffer_from_promise(
    mean_daily: float, std_daily: float, promised_days: float, service_level: float
) -> Buffer:
    """The common planning-system formula: z * sigma_d * sqrt(L). Lead time never varies."""
    _check(mean_daily, std_daily, [promised_days])
    z = _z(service_level)
    return Buffer(mean_daily * promised_days, z * std_daily * promised_days**0.5)


def buffer_from_mean_and_std(
    mean_daily: float, std_daily: float, observed_days: Sequence[float], service_level: float
) -> Buffer:
    """The textbook formula: z * sqrt(L * sigma_d^2 + d^2 * sigma_L^2)."""
    days = _check(mean_daily, std_daily, observed_days, minimum=2)
    z = _z(service_level)
    variance = days.mean() * std_daily**2 + mean_daily**2 * days.var(ddof=1)
    return Buffer(mean_daily * days.mean(), z * variance**0.5)


def buffer_from_distribution(
    mean_daily: float, std_daily: float, observed_days: Sequence[float], service_level: float
) -> Buffer:
    """Use every observed lead time instead of squashing them into a mean and a sigma.

    Finds the reorder point whose `service_from_reorder_point` equals the target.
    """
    days = _check(mean_daily, std_daily, observed_days)
    z = _z(service_level)
    # The answer lies between the reorder points for the shortest and longest lead times.
    per_order = mean_daily * days + z * std_daily * np.sqrt(days)
    low, high = per_order.min(), per_order.max()
    reorder_point = (
        low
        if low == high
        else brentq(
            lambda r: service_from_reorder_point(r, mean_daily, std_daily, days) - service_level,
            low - 1,
            high + 1,
        )
    )
    expected = mean_daily * days.mean()
    return Buffer(expected, reorder_point - expected)


def chance_of_lasting(
    reorder_point: float, mean_daily: float, std_daily: float, days: Sequence[float]
) -> np.ndarray:
    """For each lead time, the chance that demand while waiting stays within the reorder point."""
    days = _check(mean_daily, std_daily, days)
    return norm.cdf(reorder_point, mean_daily * days, std_daily * np.sqrt(days))


def service_from_reorder_point(
    reorder_point: float, mean_daily: float, std_daily: float, observed_days: Sequence[float]
) -> float:
    """Service level a reorder point really buys, averaged over the observed lead times."""
    return float(chance_of_lasting(reorder_point, mean_daily, std_daily, observed_days).mean())


def _z(service_level: float) -> float:
    if not 0.5 <= service_level < 1:
        raise ValueError(
            f"service_level must be from 0.5 up to but not including 1, got {service_level}"
        )
    return float(norm.ppf(service_level))


def _check(
    mean_daily: float, std_daily: float, days: Sequence[float], minimum: int = 1
) -> np.ndarray:
    days = np.asarray(days, dtype=float)
    if not (np.isfinite(mean_daily) and mean_daily >= 0):
        raise ValueError(f"mean_daily must be zero or more, got {mean_daily}")
    if not (np.isfinite(std_daily) and std_daily > 0):
        raise ValueError(f"std_daily must be above zero, got {std_daily}")
    if days.size < minimum or not (np.isfinite(days).all() and (days > 0).all()):
        raise ValueError(f"need at least {minimum} lead times, all above zero")
    return days
