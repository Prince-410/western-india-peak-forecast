"""Fetching: every source can fail, and the evening still goes on."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from conftest import load_sample

from peakcast import clock, config, fetch, forecast, jobs, store
from peakcast.models import lgbm
from peakcast.sources import grid_india, mirror, weather

DAY = date(2026, 10, 15)


class Client:
    """Grid-India with a single report, or none at all."""

    source = "grid-india"

    def __init__(self, down: bool = False, empty: bool = False) -> None:
        self.down, self.empty = down, empty

    def list_month(self, year: str, month: str) -> list[dict]:
        if self.down:
            raise ConnectionError("refused")
        line = {
            "Id": 48900,
            "Title_": "15.10.26_NLDC_PSP",
            "FilePath": "files/grdw/x.xls",
            "CreatedOn": "16-10-2026 10:47",
        }
        return [line] if month == "10" and not self.empty else []

    def fetch(self, path: str) -> bytes:
        return b"the file"


@pytest.fixture
def parsed(monkeypatch):
    report = grid_india.parse_rows(load_sample("2026-10-15")["rows"])
    monkeypatch.setattr(grid_india, "parse", lambda content: report)
    return report


@pytest.fixture
def copy(monkeypatch):
    rows = [{"date": "2026-10-15", "state": s, "max_demand_met_mw": "20000"} for s in config.STATES]
    monkeypatch.setattr(mirror, "fetch", lambda ref="main": rows)


def test_a_new_report_is_stored_once(project, parsed, copy) -> None:
    changed, notes = fetch.reports(date(2026, 10, 16), Client())
    assert {p.name for p in changed} == {"2026-10.csv"} and not notes
    assert fetch.reports(date(2026, 10, 16), Client()) == ([], [])
    rows = [r for r in store.read("peaks") if r["state"] == "Gujarat"]
    assert [(r["peak_mw"], r["known_at"]) for r in rows] == [("29822", "2026-10-16T10:47+05:30")]


def test_the_public_copy_steps_in_and_says_so(at, project, copy) -> None:
    at("2026-10-16 14:07")
    _, notes = fetch.reports(date(2026, 10, 16), Client(down=True))
    assert "could not be reached" in notes[0] and "public copy" in notes[1]
    row = store.read("peaks")[0]
    assert row["source"] == mirror.SOURCE and row["known_at"] == "2026-10-16T14:07+05:30"
    assert not jobs._has_report(DAY)  # we keep looking for the official one


def test_the_official_report_replaces_the_copy_for_grading(at, project, parsed, copy, tmp_path):
    from peakcast import db

    at("2026-10-16 14:07")
    fetch.reports(date(2026, 10, 16), Client(empty=True))
    assert db.official(db.build()).at[pd.Timestamp(DAY), "Gujarat"] == 20000
    fetch.reports(date(2026, 10, 16), Client())
    assert db.official(db.build()).at[pd.Timestamp(DAY), "Gujarat"] == 29822


def test_an_absurd_report_is_set_aside(project, parsed, monkeypatch) -> None:
    store.add(
        "peaks",
        [
            {"date": f"2026-10-{d:02d}", "state": "Goa", "peak_mw": "79", "file_id": str(d),
             "known_at": "2026-10-14T12:00+05:30", "source": "grid-india"}
            for d in range(1, 14)
        ],
    )  # fmt: skip
    monkeypatch.setattr(mirror, "fetch", lambda ref="main": [])
    changed, notes = fetch.reports(date(2026, 10, 16), Client())
    assert not changed and "set aside: Goa shows 791 MW" in notes[0]


def test_everything_down_still_gives_a_forecast(scratch, monkeypatch) -> None:
    """No weather at all, no TimesFM, and no report for five days."""
    monkeypatch.setattr(lgbm, "ROUNDS", 5)
    monkeypatch.setattr(config, "FIRST_WEATHER_RUN", date(2026, 3, 1))  # less to train on: quicker
    evening = date(2026, 12, 20)
    scratch.execute("DELETE FROM weather")
    scratch.execute("DELETE FROM peaks WHERE date >= '2026-12-15'")

    def broken(*args, **kwargs):
        raise ImportError("no module named timesfm")

    document, memory = forecast.make(
        scratch, evening, forecast.Recipe.load(), ["Grid-India could not be reached"], broken
    )
    for entry in document["states"].values():
        assert entry["headline"] == "latest"
        assert entry["low"] <= entry["mw"] <= entry["high"]
        assert entry["data_through"] == "2026-12-14"
    text = " ".join(document["notes"])
    for expected in ("could not be reached", "LightGBM could not run", "TimesFM 2.5 could not run"):
        assert expected in text
    assert "fallback method: Latest official figure" in text
    assert "The report for 2026-12-19 was not out" in text
    assert memory == []
    json.dumps(document)


def hours(run_day: date, cities: int = 1) -> list[dict]:
    """A made-up forecast: temperature equals the hour of the day, in Indian time."""
    start = datetime.combine(run_day, datetime.min.time()) + timedelta(hours=5)
    times = [start + timedelta(hours=h) for h in range(91)]
    hourly = {name: [1.0] * len(times) for name in weather.VARIABLES}
    hourly["temperature_2m"] = [t.hour + 100.0 * (t.date() - run_day).days for t in times]
    return [{"hourly": {"time": [t.isoformat() for t in times], **hourly}}] * cities


def test_weather_days_run_from_midnight_to_midnight_in_india() -> None:
    city = config.CITIES[:1]
    rows = weather.daily_rows(date(2026, 10, 14), hours(date(2026, 10, 14)), city)
    tomorrow = rows[1]
    assert (tomorrow["date"], tomorrow["lead"]) == ("2026-10-15", "1")
    assert (tomorrow["tmin"], tomorrow["tmean"], tomorrow["tmax"]) == ("100.0", "111.5", "123.0")
    assert tomorrow["rain"] == "24.0"


def test_a_half_finished_weather_run_is_refused() -> None:
    answer = hours(date(2026, 10, 14))
    answer[0]["hourly"]["temperature_2m"][30:] = [None] * 61
    with pytest.raises(weather.WeatherError, match="incomplete"):
        weather.daily_rows(date(2026, 10, 14), answer, config.CITIES[:1])


def test_yesterdays_run_is_fetched_if_it_was_missed(project) -> None:
    today = date(2026, 10, 14)

    def download(day: date) -> list[dict[str, str]]:
        if day == today:
            raise weather.WeatherError("HTTP 400 not available")
        return weather.daily_rows(day, hours(day, len(config.CITIES)))

    changed, notes = fetch.weather_run(today, download)
    assert len(changed) == 1 and "2026-10-14 is not available" in notes[0]
    assert {r["run_date"] for r in store.read("weather")} == {"2026-10-13"}


def test_the_pacer_never_exceeds_a_limit(tmp_path) -> None:
    pacer = weather.Pacer(tmp_path / "calls.json")
    now, made = 1_000_000.0, []
    for _ in range(900):
        now += pacer.pause(18, now)
        pacer.calls.append((now, 18))
        made.append(now)
    for window, limit in weather.Pacer.LIMITS:
        busiest = max(sum(18 for t in made if s <= t < s + window) for s in made)
        assert busiest <= limit


def test_the_laptop_only_helps_when_github_has_no_report(
    at, fake_github, parsed, copy, monkeypatch
) -> None:
    at("2026-10-16 15:00")
    monkeypatch.setattr(grid_india, "DirectClient", Client)
    assert "Saved 2 files" in jobs.send_report()[0]
    assert [m for m, _ in fake_github.commits] == [
        "Official figures sent from a laptop, 2026-10-16"
    ]
    assert set(fake_github.files) == {"data/peaks/2026-10.csv", "data/reports/2026-10.csv"}
    assert fake_github.started == [("midday.yml", {})]  # so that the new figures get graded
    assert "already has the report" in jobs.send_report()[0]
    assert len(fake_github.commits) == 1


def test_clock_works_in_indian_time() -> None:
    utc = datetime.fromisoformat("2026-10-14T18:45:00+00:00")
    assert clock.stamp(utc) == "2026-10-15T00:15+05:30"
