"""Ranges, festivals and the calendar estimate."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from peakcast import clock, db, features, festivals, ranges
from peakcast.sources import holidays


def test_ranges_hold_eight_times_out_of_ten() -> None:
    rng = np.random.default_rng(1)
    actual = np.exp(rng.normal(10, 0.05, 3000))
    guess = np.full(3000, np.exp(10.0))
    # a rough range that is far too narrow
    frame = pd.DataFrame({"low": guess * 0.99, "high": guess * 1.01, "actual": actual})
    held = []
    for i in range(200, 3000, 10):
        by = ranges.stretch(frame.iloc[:i])
        low, high = ranges.apply(guess[i], guess[i] * 0.99, guess[i] * 1.01, by)
        held.append(low <= actual[i] <= high)
    assert 0.74 < np.mean(held) < 0.86


def test_a_range_always_contains_its_own_forecast() -> None:
    low, high = ranges.apply(100.0, 90.0, 110.0, by=-1.0)
    assert low <= 100.0 <= high


def test_a_range_needs_enough_graded_days() -> None:
    frame = pd.DataFrame({"low": [1.0] * 10, "high": [2.0] * 10, "actual": [1.5] * 10})
    with pytest.raises(ValueError, match="10 graded days"):
        ranges.stretch(frame)


def test_new_year_after_diwali_is_expected_to_cut_gujarats_peak(real) -> None:
    peaks = db.official(real)
    days = pd.DatetimeIndex(["2026-11-10", "2027-01-14"])
    effect = np.expm1(festivals.expected(peaks, db.holidays(real), days)["Gujarat"])
    assert -0.40 < effect["2026-11-10"] < -0.28
    assert -0.30 < effect["2027-01-14"] < -0.15  # Uttarayan


def test_a_festival_never_learns_from_itself(real) -> None:
    peaks = db.official(real).copy()
    days = pd.DatetimeIndex(["2026-11-10"])
    before = festivals.expected(peaks, db.holidays(real), days)
    peaks.loc["2026-01-15":] = 1.0
    pd.testing.assert_frame_equal(before, festivals.expected(peaks, db.holidays(real), days))


def test_the_calendar_estimate_beats_last_week_on_sundays_and_after_festivals(real) -> None:
    table = features.table(real, clock.days(date(2026, 11, 9), date(2026, 11, 19)))
    actual = db.official(real).stack().reindex(table.index)
    miss = lambda name: (table[name] / actual - 1).abs().mean()  # noqa: E731
    assert miss("expected") < miss("last_week")


def test_holiday_dates_that_the_package_gets_wrong(real) -> None:
    listed = {(h.state, h.festival, h.date) for h in db.holidays(real).itertuples()}
    day = pd.Timestamp
    assert ("Gujarat", "uttarayan", day("2027-01-14")) in listed
    assert ("Goa", "holi_split_first", day("2027-03-22")) in listed
    assert ("Gujarat", "holi_split_second", day("2027-03-23")) in listed
    assert ("Gujarat", "diwali_new_year", day("2026-11-10")) in listed


def test_the_holiday_file_matches_its_sources() -> None:
    pytest.importorskip("holidays")
    from peakcast import config, store

    assert holidays.build() == store.read_file(config.DATA / "holidays.csv")
