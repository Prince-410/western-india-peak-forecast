"""Turn a forecast into a range that really does hold the outcome 8 times out of 10.

Each method starts with its own rough range. We look at how that rough range did on the most recent
graded days in the same state, and widen or narrow it by whatever would have made it right 80% of
the time. (This is known as conformal calibration.)
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

COVERAGE = 0.80
WINDOW_DAYS = 90  # graded days to learn from: short enough to follow the seasons
MIN_DAYS = 30


def shortfall(low: np.ndarray, high: np.ndarray, actual: np.ndarray) -> np.ndarray:
    """How much each rough range had to stretch (or could shrink) to just touch the outcome."""
    return np.maximum(np.log(low / actual), np.log(actual / high))


def stretch(past: pd.DataFrame) -> float:
    """The widening, as a log ratio, that would have covered 80% of these past days.

    `past` needs columns low, high and actual, oldest first.
    """
    past = past.dropna(subset=["low", "high", "actual"]).tail(WINDOW_DAYS)
    if len(past) < MIN_DAYS:
        raise ValueError(f"only {len(past)} graded days, at least {MIN_DAYS} are needed")
    needed = shortfall(*(past[c].to_numpy(dtype=float) for c in ("low", "high", "actual")))
    share = min(1.0, math.ceil((len(needed) + 1) * COVERAGE) / len(needed))
    return float(np.quantile(needed, share, method="higher"))


def apply(mw: float, low: float, high: float, by: float) -> tuple[float, float]:
    """The final range. It always contains the forecast itself."""
    return min(mw, low * math.exp(-by)), max(mw, high * math.exp(by))
