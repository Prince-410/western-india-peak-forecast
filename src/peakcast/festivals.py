"""What each festival did to demand in past years.

On Gujarati New Year's Day, Gujarat's peak has fallen by 28-40% in every year since 2019. A model
that has seen a festival only two or three times cannot learn that well, so we measure it directly:
compare each past festival day with the ordinary days around it, and carry the typical drop forward.

Only festivals at least 300 days older than the day being forecast are used, so the calculation can
never see the future.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from peakcast import config

FIRST_DAY = pd.Timestamp("2018-12-31")
MIN_AGE_DAYS = 300
NEIGHBOUR_DAYS = 21  # how far either side to look for ordinary days
NOISE = 0.04  # day-to-day variation (about 4%) that a single past festival cannot rule out
LOCKDOWN = (pd.Timestamp("2020-03-22"), pd.Timestamp("2020-07-31"))  # nothing was ordinary

# Days affected, counted from the festival itself. Anything not listed affects one day only.
WINDOWS: dict[str, range] = {
    "uttarayan": range(0, 2),
    "holi": range(-1, 2),
    "holi_split_first": range(0, 1),
    "holi_split_second": range(0, 2),
    "janmashtami": range(-1, 3),
    "ganesh_chaturthi": range(0, 3),
    "diwali": range(-3, 1),
    "diwali_new_year": range(0, 7),
}
# States without a listed New Year's Day after Diwali: count the whole week from Diwali itself.
DIWALI_ONLY = range(-3, 7)


def occurrences(holidays: pd.DataFrame) -> pd.DataFrame:
    """One line per state, festival, day offset and year, e.g. Gujarat / holi / +1 / 2026."""
    has_new_year = set(holidays.loc[holidays["festival"] == "diwali_new_year", "state"])
    rows = []
    for item in holidays.itertuples(index=False):
        window = WINDOWS.get(item.festival, range(0, 1))
        if item.festival == "diwali" and item.state not in has_new_year:
            window = DIWALI_ONLY
        rows += [
            (item.state, item.festival, k, item.date + pd.Timedelta(days=k), k == 0) for k in window
        ]
    out = pd.DataFrame(rows, columns=["state", "festival", "offset", "date", "main_day"])
    # The day squeezed between Diwali and New Year (it exists only in some years).
    gaps = []
    for state in sorted(has_new_year):
        mine = holidays[holidays["state"] == state]
        for day in mine.loc[mine["festival"] == "diwali", "date"]:
            later = mine.loc[(mine["festival"] == "diwali_new_year") & (mine["date"] > day), "date"]
            if len(later) and (later.min() - day).days == 2:
                gaps.append((state, "diwali_gap", 0, day + pd.Timedelta(days=1), False))
    return pd.concat([out, pd.DataFrame(gaps, columns=out.columns)], ignore_index=True)


def measured(peaks: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """The effect of every past festival day, as a log ratio to the ordinary days around it."""
    calendar = pd.date_range(peaks.index[0], peaks.index[-1])
    sunday = np.asarray(calendar.day_of_week == 6)
    lockdown = (calendar >= LOCKDOWN[0]) & (calendar <= LOCKDOWN[1])
    results = []
    for state in peaks.columns:
        mine = events[events["state"] == state].copy()
        log = np.log(peaks[state].reindex(calendar).to_numpy(dtype=float))
        ordinary = ~np.isnan(log) & ~calendar.isin(mine["date"])
        effect = np.full(len(mine), np.nan)
        for i, day in enumerate(calendar.get_indexer(mine["date"])):
            if day < 0 or lockdown[day] or np.isnan(log[day]):
                continue
            near = slice(max(0, day - NEIGHBOUR_DAYS), day + NEIGHBOUR_DAYS + 1)
            alike = log[near][ordinary[near] & (sunday[near] == sunday[day])]
            if len(alike) >= 3:  # Sundays are compared with Sundays, other days with other days
                effect[i] = log[day] - np.median(alike)
        mine["effect"] = effect
        results.append(mine)
    return pd.concat(results, ignore_index=True)


def _typical(effects: np.ndarray) -> float:
    """The median past effect, shrunk towards zero when it is not clearly different from noise."""
    n = len(effects)
    if n == 0:
        return 0.0
    middle = float(np.median(effects))
    spread = float(np.std(effects, ddof=1)) if n > 1 else 0.0
    error_squared = max(spread, NOISE) ** 2 / n
    return middle * middle**2 / (middle**2 + error_squared) if middle else 0.0


def expected(peaks: pd.DataFrame, holidays: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Expected festival effect (log ratio) for each day and state, from earlier years only.

    If two festivals fall together, the stronger one counts.
    """
    past = measured(peaks, occurrences(holidays))
    out = np.zeros((len(days), len(config.STATES)))
    column = {state: i for i, state in enumerate(config.STATES)}

    def history(group: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        known = group.dropna(subset=["effect"])
        return known["date"].to_numpy(), known["effect"].to_numpy()

    everywhere = {key: history(group) for key, group in past.groupby(["festival", "offset"])}
    for (state, festival, offset), group in past.groupby(["state", "festival", "offset"]):
        if state not in column:
            continue
        when, effects = history(group)
        all_when, all_effects = everywhere[festival, offset]
        for day, row in zip(group["date"], days.get_indexer(group["date"]), strict=True):
            if row < 0:
                continue
            limit = np.datetime64(day - pd.Timedelta(days=MIN_AGE_DAYS))
            seen = effects[when <= limit]
            if len(seen) < 2:  # too little local history: borrow from the other states
                seen = all_effects[all_when <= limit]
            effect = _typical(seen)
            if abs(effect) > abs(out[row, column[state]]):
                out[row, column[state]] = effect
    return pd.DataFrame(out, index=days, columns=list(config.STATES))
