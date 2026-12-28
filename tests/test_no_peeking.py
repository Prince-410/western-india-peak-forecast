"""The most important promise: a forecast uses nothing published after 19:30 that evening.

We replace everything published later with nonsense. If any of it reaches a forecast, the forecast
changes and the test fails.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import date

import numpy as np
import pandas as pd
import pytest

from peakcast import backtest, clock, config, features, forecast
from peakcast.models import lgbm, timesfm

FIRST, LAST = date(2025, 7, 1), date(2026, 12, 20)
_pick = random.Random(20270111)
EVENINGS = sorted(
    {FIRST + clock.DAY * _pick.randrange((LAST - FIRST).days) for _ in range(4)}
    | {date(2025, 6, 18), date(2026, 10, 14), date(2026, 11, 9)}  # late report, record, Diwali
)


def poison(connection: sqlite3.Connection, evening: date) -> None:
    limit = clock.stamp(clock.cutoff(evening))
    for sql in (
        "UPDATE peaks SET peak_mw = 7 * peak_mw + 1234 WHERE known_at > ?",
        "UPDATE weather SET tmax = 77, tmean = 66, tmin = 55, rain = 999, sun = 0 "
        "WHERE known_at > ?",
    ):
        changed = connection.execute(sql, [limit]).rowcount
        assert changed > 0


@pytest.mark.parametrize("evening", EVENINGS, ids=str)
def test_inputs_do_not_change(real, scratch, evening: date) -> None:
    poison(scratch, evening)
    pd.testing.assert_frame_equal(
        features.table(real, [evening]), features.table(scratch, [evening])
    )


@pytest.mark.parametrize("calendar", [False, True])
def test_the_history_given_to_timesfm_does_not_change(real, scratch, calendar: bool) -> None:
    evening = date(2026, 10, 14)
    poison(scratch, evening)
    before = timesfm.histories(real, [evening], calendar)
    after = timesfm.histories(scratch, [evening], calendar)
    assert before[0] == after[0] and before[2:] == after[2:]
    for one, other in zip(before[1], after[1], strict=True):
        np.testing.assert_array_equal(one, other)


def last_value(connection, evenings, model=None, calendar=False) -> pd.DataFrame:
    """Stands in for TimesFM, which is too big for a test: repeats the last value it is given."""
    keys, series, _, _ = timesfm.histories(connection, evenings, calendar)
    ends = np.array([s[~np.isnan(s)][-1] for s in series])
    index = pd.MultiIndex.from_tuples(keys, names=["day", "place"])
    return pd.DataFrame({"mw": ends, "low": ends * 0.95, "high": ends * 1.05}, index=index)


def test_the_published_forecast_does_not_change(real, scratch, monkeypatch) -> None:
    monkeypatch.setattr(lgbm, "ROUNDS", 15)
    monkeypatch.setattr(config, "FIRST_WEATHER_RUN", date(2026, 3, 1))  # less to train on: quicker
    monkeypatch.setattr(clock, "now", lambda: clock.cutoff(date(2026, 10, 14)))
    evening = date(2026, 10, 14)
    poison(scratch, evening)
    recipe = forecast.Recipe.load()
    before = forecast.make(real, evening, recipe, run_timesfm=last_value)
    after = forecast.make(scratch, evening, recipe, run_timesfm=last_value)
    assert before == after
    assert set(before[0]["states"]) == set(config.STATES)


def test_training_uses_only_days_already_graded(real) -> None:
    evening = date(2026, 10, 14)
    rows = features.table(real, clock.days(date(2026, 10, 1), evening))
    outcome = backtest.labels(real, rows)
    known = outcome["known_at"] <= clock.stamp(clock.cutoff(evening))
    assert rows.loc[known, "target"].max() == pd.Timestamp("2026-10-13")


def test_every_row_used_was_published_by_the_cutoff(real) -> None:
    table = features.table(real, clock.days(date(2025, 6, 1), date(2025, 8, 15)))
    for (target, state), row in table.iterrows():
        limit = clock.stamp(clock.cutoff((target - pd.Timedelta(days=1)).date()))
        known = real.execute(
            "SELECT MIN(known_at) FROM peaks WHERE date = ? AND state = ?",
            [row["data_through"].date().isoformat(), state],
        ).fetchone()[0]
        assert known <= limit
