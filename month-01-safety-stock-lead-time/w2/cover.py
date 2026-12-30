"""When will the next order really land, and will the shelf last until then? Pure functions.

An order that is already late is not due tomorrow. The best guide to how much longer it will
take is what happened to past orders that also took this long.
"""

from collections.abc import Sequence
from math import prod

import numpy as np
from safety_stock import chance_of_lasting


def remaining_waits(observed_days: Sequence[float], waited: float) -> np.ndarray:
    """Days still to wait, for each past order that took longer than `waited` days.

    An empty result means this order is older than any past delivery.
    """
    days = np.asarray(observed_days, dtype=float)
    return days[days > waited] - waited


def first_arrival(waits: list[np.ndarray]) -> list[tuple[float, float]]:
    """(days, probability) for whichever open order lands first.

    `waits` holds one `remaining_waits` array per open order. Orders are treated as
    independent, and each past delivery as equally likely. Empty arrays say nothing about
    when their order will land, so they are left out.
    """
    waits = [w for w in waits if len(w)]
    if not waits:
        return []
    arrivals = []
    still_waiting = 1.0  # chance that nothing has landed yet
    for day in np.unique(np.concatenate(waits)):
        # Nothing has landed after `day` only if every order takes longer than `day`.
        later = prod(float(np.mean(w > day)) for w in waits)
        if still_waiting > later:
            arrivals.append((float(day), still_waiting - later))
        still_waiting = later
    return arrivals


def chance_of_lasting_until(
    arrivals: list[tuple[float, float]], on_hand: float, mean_daily: float, std_daily: float
) -> float:
    """The chance that demand stays within the stock on the shelf until the first order lands."""
    if on_hand <= 0:
        return 0.0  # already empty, and the bell curve would still give it a few percent
    days, probabilities = zip(*arrivals, strict=True)
    chances = chance_of_lasting(on_hand, mean_daily, std_daily, days)
    return float(np.dot(chances, probabilities))
