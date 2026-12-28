"""What could be known on a given evening, and nothing else.

`table` rebuilds that view for one evening or a thousand. The backtest and the live job both call
it, so a forecast made tonight is prepared exactly like the ones we test on.

For each state it also works out an "expected" peak from the calendar alone:

    recent level  x  weekday effect  x  festival effect

The models only have to predict how far tomorrow will land from that.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

from peakcast import clock, config, db, festivals

WEATHER = ("tmax", "tmean", "tmin", "dew", "rh", "cloud", "sun", "rain", "wind")
LEVEL_DAYS = 14
LEVEL_DECAY = 0.7  # each day further back counts 30% less towards the recent level
YEAR = 364  # 52 whole weeks

STATES = list(config.STATES)


def _level(clean: np.ndarray) -> np.ndarray:
    """Recent level per state, newest day last. Days without a report are skipped."""
    weights = LEVEL_DECAY ** np.arange(len(clean) - 1, -1, -1, dtype=float)[:, None]
    weights = np.where(np.isnan(clean), 0.0, weights)
    return np.nansum(np.nan_to_num(clean) * weights, axis=0) / weights.sum(axis=0)


def _weekday_effect(calm: np.ndarray, first_weekday: int) -> np.ndarray:
    """How each weekday differs from the week around it, as a 7 x states table of log ratios."""
    weeks = np.lib.stride_tricks.sliding_window_view(calm, 7, axis=0)
    gap = calm[3:-3] - weeks.mean(axis=-1)  # missing days make their whole week missing
    weekday = (np.arange(len(gap)) + 3 + first_weekday) % 7
    with np.errstate(all="ignore"):
        return np.array([np.nan_to_num(np.nanmedian(gap[weekday == d], axis=0)) for d in range(7)])


class _WeatherBook:
    """Weather forecasts arranged for quick look-up by day of issue."""

    def __init__(self, rows: pd.DataFrame, days: pd.DatetimeIndex) -> None:
        shape = (len(days), 3, len(STATES), len(WEATHER))
        self.values = np.full(shape, np.nan)  # [day described, lead, state, variable]
        rows = rows[rows["date"].isin(days)]
        if rows.empty:  # no weather at all: every value stays "missing"
            return
        at = days.get_indexer(rows["date"])
        state = rows["state"].map({s: i for i, s in enumerate(STATES)}).to_numpy()
        self.values[at, rows["lead"].to_numpy(), state] = rows[list(WEATHER)].to_numpy()

    def best(self, day: int, evening: int) -> tuple[np.ndarray, int]:
        """The freshest forecast for a day that was already out on the given evening."""
        for lead in range(3):
            if day - lead <= evening and not np.isnan(self.values[day, lead]).any():
                return self.values[day, lead], lead
        return np.full((len(STATES), len(WEATHER)), np.nan), -1


def table(connection: sqlite3.Connection, evenings: Sequence[date]) -> pd.DataFrame:
    """One row per evening and state. Each uses only what was public by 19:30 IST that evening."""
    evenings = sorted(evenings)
    last = evenings[-1]
    days = pd.date_range(festivals.FIRST_DAY, pd.Timestamp(last) + pd.Timedelta(days=1))
    versions = db.peak_versions(connection, clock.cutoff(last))
    holidays = db.holidays(connection)
    book = _WeatherBook(db.state_weather(connection, clock.cutoff(last)), days)

    newest = versions.drop_duplicates(["date", "state"], keep="last")
    peaks = newest.pivot(index="date", columns="state", values="peak_mw")
    peaks = peaks.reindex(index=days, columns=STATES)
    first_needed = days.get_loc(pd.Timestamp(evenings[0])) - YEAR - 40
    festival = festivals.expected(peaks, holidays, days[max(first_needed, 0) :])
    effect = festival.reindex(days, fill_value=0.0).to_numpy()
    listed = np.zeros((len(days), len(STATES)))
    for item in holidays.itertuples(index=False):
        if item.date in days:
            listed[days.get_loc(item.date), STATES.index(item.state)] = 1.0

    day_of = days.get_indexer(versions["date"])
    state_of = versions["state"].map({s: i for i, s in enumerate(STATES)}).to_numpy()
    logs = np.log(versions["peak_mw"].to_numpy())
    published = versions["known_at"].to_numpy(dtype=str)

    known = np.full((len(days), len(STATES)), np.nan)  # fills up as the evenings go by
    applied = 0
    rows = []
    for evening in evenings:
        upto = int(np.searchsorted(published, clock.stamp(clock.cutoff(evening)), side="right"))
        for j in range(applied, upto):
            known[day_of[j], state_of[j]] = logs[j]
        applied = upto
        now = int(days.get_loc(pd.Timestamp(evening)))
        rows += _evening_rows(days, now, known, effect, listed, book)
    out = pd.DataFrame(rows)
    out.index = pd.MultiIndex.from_frame(out[["target", "state"]], names=["day", "place"])
    out["state"] = pd.Categorical(out["state"], categories=STATES)
    return out


def _evening_rows(
    days: pd.DatetimeIndex,
    now: int,
    known: np.ndarray,
    effect: np.ndarray,
    listed: np.ndarray,
    book: _WeatherBook,
) -> list[dict[str, object]]:
    target = now + 1
    calm = known - effect
    year = calm[now - 1 - YEAR - 6 : now]
    weekday = _weekday_effect(year, days[now - 1 - YEAR - 6].day_of_week)
    recent = np.arange(now - 28, now)  # up to yesterday, the newest day that can be official
    clean = calm[recent] - weekday[days[recent].day_of_week]
    level = _level(clean[-LEVEL_DAYS:])
    gap = np.where(np.isnan(clean), 0.0, clean - level)  # a missing report counts as "no news"
    with np.errstate(all="ignore"):
        restless = np.nan_to_num(np.nanstd(clean[-LEVEL_DAYS:], axis=0))

    ahead, lead = book.best(target, now)
    today, _ = book.best(now, now)
    before = np.stack([book.best(d, d)[0] for d in range(now - 7, now)])  # the last 7 official days
    moment = days[target]
    angle = 2 * np.pi * moment.day_of_year / 365.25

    rows = []
    for s, state in enumerate(STATES):
        official = np.flatnonzero(~np.isnan(known[:now, s]))
        last_week = next(d for d in (target - 7, target - 14, target - 21) if d in official)
        calendar = level[s] + effect[target, s] + weekday[moment.day_of_week, s]
        row: dict[str, object] = {
            "target": moment,
            "state": state,
            "data_through": days[official[-1]],
            "weather_run": days[target - lead] if lead >= 0 else pd.NaT,
            "last_week": float(np.exp(known[last_week, s])),
            "latest": float(np.exp(known[official[-1], s])),
            "expected": float(np.exp(calendar)),
            # calendar
            "weekday": float(moment.day_of_week),
            "weekday_effect": weekday[moment.day_of_week, s],
            "season_sin": np.sin(angle),
            "season_cos": np.cos(angle),
            "festival": effect[target, s],
            "festival_today": effect[now, s],
            "festival_latest": effect[now - 1, s],
            "festival_week": effect[now - 7 : now, s].mean(),
            "holiday": listed[target, s],
            # recent demand, compared with the recent level
            "age": float(now - official[-1]),
            "gap_1": gap[-1, s],
            "gap_2": gap[-2, s],
            "gap_3": gap[-3, s],
            "gap_6": gap[-6, s],
            "gap_7": gap[-7, s],
            "gap_14_days": gap[-14:, s].mean(),
            "gap_28_days": gap[:, s].mean(),
            "restless": restless[s],
        }
        # weather: tomorrow's forecast, and how it differs from the days behind the recent level
        for v, name in enumerate(WEATHER):
            row[name] = ahead[s, v]
            row[f"{name}_vs_latest"] = ahead[s, v] - before[-1, s, v]
            row[f"{name}_vs_week"] = ahead[s, v] - before[:, s, v].mean()
        rain = WEATHER.index("rain")
        row["rain_today"] = today[s, rain]
        row["rain_week"] = before[:, s, rain].sum()
        row["tmean_today_vs_latest"] = (today - before[-1])[s, WEATHER.index("tmean")]
        rows.append(row)
    return rows


NOT_INPUTS = ("target", "state", "data_through", "weather_run", "last_week", "latest", "expected")


def inputs(rows: pd.DataFrame) -> list[str]:
    """The columns a model may learn from."""
    return [c for c in rows.columns if c not in NOT_INPUTS]
