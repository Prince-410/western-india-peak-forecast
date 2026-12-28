"""The rules of the public record: on time, once, forecast before page, never changed."""

from __future__ import annotations

import json
import subprocess
from datetime import date

import pytest

import peakcast_page
from peakcast import clock, config, db, fetch, forecast, grade, jobs, publish, store
from peakcast.models import METHODS

TARGET = date(2027, 1, 12)


def document(target: date = TARGET, mw: int = 25000, notes: list[str] | None = None) -> dict:
    numbers = {"mw": mw, "low": mw - 1000, "high": mw + 1000}
    entry = {
        "headline": "average",
        **numbers,
        "data_through": (target - 2 * clock.DAY).isoformat(),
        "weather_run": None,
        "methods": {m: dict(numbers) for m in METHODS},
    }
    return {
        "target_date": target.isoformat(),
        "status": "official" if target >= config.FIRST_OFFICIAL_DAY else "rehearsal",
        "issued_at": "2027-01-11T19:40+05:30",
        "notes": notes or [],
        "states": {s: json.loads(json.dumps(entry)) for s in config.STATES},
    }


@pytest.mark.parametrize("now", ["2027-01-11 19:30", "2027-01-11 23:59"])
def test_forecasts_are_accepted_between_the_cutoff_and_midnight(at, now: str) -> None:
    publish.check_window(TARGET, at(now))


@pytest.mark.parametrize(
    ("now", "reason"),
    [
        ("2027-01-11 19:29", "too early"),
        ("2027-01-12 00:00", "too late"),
        ("2027-01-12 09:00", "too late"),
        ("2027-01-13 20:00", "too late"),
    ],
)
def test_forecasts_are_refused_at_any_other_time(at, project, fake_github, now, reason) -> None:
    at(now)
    with pytest.raises(publish.Refused, match=reason):
        publish.save_forecast(document(), [])
    assert not fake_github.commits


def test_a_public_forecast_cannot_be_replaced(at, project, fake_github) -> None:
    at("2027-01-11 19:45")
    publish.save_forecast(document(), [])
    with pytest.raises(publish.Refused, match="already public"):
        publish.save_forecast(document(mw=26000), [])
    assert len(fake_github.commits) == 1


@pytest.fixture
def live(at, project, fake_github, monkeypatch):
    """An evening at 19:41 with the slow parts replaced by quick stand-ins."""
    at("2027-01-11 19:41")
    monkeypatch.setattr(fetch, "reports", lambda *a, **k: ([], []))
    monkeypatch.setattr(fetch, "weather_run", lambda *a, **k: ([], []))
    monkeypatch.setattr(forecast, "make", lambda *a, **k: (document(), []))
    return fake_github


def test_the_forecast_is_saved_before_anything_else(live, project) -> None:
    outcome = jobs.evening()
    messages = [message for message, _ in live.commits]
    assert messages == ["Forecast for 2027-01-12", "Index and scores, 2027-01-11"]
    assert "forecasts/2027/2027-01-12.json" in live.commits[0][1]
    assert "forecasts/2027/2027-01-12.json" not in live.commits[1][1]
    assert not outcome.alarms
    line = store.read_file(publish.INDEX)[0]
    assert line["on_time"] == "yes" and line["commit"] == f"{1:040d}"
    assert "25,000" in (project / "_site" / "index.html").read_text(encoding="utf-8")


def test_a_broken_web_page_cannot_hold_up_the_record(live, monkeypatch) -> None:
    def broken(connection):
        raise ZeroDivisionError

    monkeypatch.setattr(peakcast_page, "build", broken)
    with pytest.raises(ZeroDivisionError):  # the job fails, so that somebody looks at it
        jobs.evening()
    assert len(live.commits) == 2  # but the forecast and the index are safe


def test_a_second_run_the_same_evening_changes_nothing(live) -> None:
    jobs.evening()
    before = len(live.commits)
    outcome = jobs.evening()
    assert len(live.commits) == before
    assert "already public" in outcome.said[0]


def test_a_run_that_starts_after_midnight_publishes_nothing(live, at) -> None:
    at("2027-01-12 00:20")
    outcome = jobs.evening()
    assert not live.commits and not outcome.alarms
    assert "too early" in outcome.said[0]  # it would be forecasting the 13th


def test_a_dry_run_saves_nothing(live, project) -> None:
    jobs.evening(dry_run=True)
    assert not live.commits
    assert not (project / "forecasts").exists()


def test_fallbacks_raise_an_alarm(live, monkeypatch) -> None:
    noted = document(notes=["TimesFM 2.5 could not run (ImportError: no module)"])
    monkeypatch.setattr(forecast, "make", lambda *a, **k: (noted, []))
    outcome = jobs.evening()
    assert outcome.alarms == noted["notes"]
    assert len(live.commits) == 2  # it is published all the same


def test_missed_days_stay_missed(live, at) -> None:
    jobs.evening()  # publishes the 12th; nobody published the 11th
    assert grade.missed_days(date(2027, 1, 12)) == ["2027-01-11"]
    assert grade.missed_days(date(2027, 1, 13)) == ["2027-01-11", "2027-01-13"]
    assert grade.missed_days(date(2027, 1, 10)) == []


def test_midday_raises_the_alarm_only_for_real_problems(live, at, monkeypatch) -> None:
    monkeypatch.setattr(publish, "altered_forecasts", lambda: [])
    monkeypatch.setattr(jobs, "_has_report", lambda day, data=None: True)
    at("2027-01-11 14:07")
    assert not jobs.midday().alarms  # nothing has ever been published: not a missed day
    at("2027-01-11 19:41")
    jobs.evening()
    at("2027-01-12 14:07")
    assert not jobs.midday().alarms
    at("2027-01-13 14:07")
    assert jobs.midday().alarms == ["No forecast for 2027-01-13 was published in time"]
    monkeypatch.setattr(jobs, "_has_report", lambda day, data=None: False)
    at("2027-01-12 14:07")
    assert not jobs.midday().alarms  # a report that is not out by 14:07 is nothing unusual
    at("2027-01-12 17:07")
    assert jobs.midday().alarms == ["The official report for 2027-01-11 is still missing"]


@pytest.mark.parametrize(
    ("now", "waiting", "starts"),
    [
        ("2027-01-11 09:00", False, False),  # catching up on a check it missed last night
        ("2027-01-11 15:00", True, False),
        ("2027-01-11 15:00", False, True),
        ("2027-01-11 20:15", True, True),  # past the cut-off and still nothing: do not trust it
    ],
)
def test_the_laptop_starts_the_evening_run_if_nothing_else_has(
    live, at, now, waiting, starts
) -> None:
    at(now)
    live.waiting = waiting
    jobs.start_evening()
    assert live.started == ([("evening.yml", {"dry_run": "false"})] if starts else [])


def test_the_laptop_leaves_a_public_forecast_alone(live, at) -> None:
    jobs.evening()
    at("2027-01-11 20:15")
    assert "is public" in jobs.start_evening()[0] and not live.started


def test_the_evening_run_reports_a_missed_day_too(live, at, monkeypatch) -> None:
    assert not jobs.evening().alarms  # the very first forecast: earlier days were not missed
    assert not jobs.evening().alarms
    at("2027-01-13 19:41")
    monkeypatch.setattr(forecast, "make", lambda *a, **k: (document(date(2027, 1, 14)), []))
    assert jobs.evening().alarms == ["No forecast for 2027-01-13 was published in time"]


def test_grading(project) -> None:
    path = config.ROOT / forecast.file_for(TARGET)
    path.parent.mkdir(parents=True)
    path.write_bytes(forecast.to_json(document()))
    common = {"date": TARGET.isoformat(), "source": "grid-india"}
    store.add(
        "peaks",
        [
            # the first published figure counts, not the later correction
            {**common, "state": "Gujarat", "peak_mw": "26500", "file_id": "10",
             "known_at": "2027-01-13T10:00+05:30"},
            {**common, "state": "Gujarat", "peak_mw": "25000", "file_id": "11",
             "known_at": "2027-01-13T17:00+05:30"},
            {**common, "state": "Goa", "peak_mw": "25250", "file_id": "10",
             "known_at": "2027-01-13T10:00+05:30"},
        ],
    )  # fmt: skip
    rows = grade.graded(db.build())
    head = rows[rows["headline"] == 1].set_index("state")
    assert head.at["Gujarat", "actual"] == 26500
    assert head.at["Gujarat", "miss_mw"] == -1500
    assert head.at["Gujarat", "miss_pct"] == pytest.approx(100 * 1500 / 26500)
    assert head.at["Gujarat", "inside"] == 0 and head.at["Goa", "inside"] == 1
    assert len(rows) == 2 * len(METHODS)
    assert grade.write(rows) and not grade.write(rows)  # writing the same thing again is no change
    assert list(grade.summary(rows)["days"]) == [1, 1]


def test_changed_or_deleted_forecasts_are_found(project) -> None:
    def git(*args: str) -> None:
        command = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args]
        subprocess.run(command, cwd=project, check=True, capture_output=True)

    git("init", "-q")
    for day in ("2027-01-11", "2027-01-12", "2027-01-13"):
        file = project / f"forecasts/2027/{day}.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f'{{"day": "{day}"}}')
        git("add", ".")
        git("commit", "-qm", day)
    assert publish.altered_forecasts() == []
    (project / "forecasts/2027/2027-01-11.json").write_text('{"day": "better"}')
    (project / "forecasts/2027/2027-01-12.json").unlink()
    git("add", "-A")
    git("commit", "-qm", "cheat")
    (project / "forecasts/2027/2027-01-11.json").write_text('{"day": "2027-01-11"}')
    git("add", "-A")
    git("commit", "-qm", "put one back")
    assert publish.altered_forecasts() == [
        "forecasts/2027/2027-01-11.json",
        "forecasts/2027/2027-01-12.json",
    ]


def test_notes_are_shown_as_text_not_as_code(live, project, monkeypatch) -> None:
    noted = document(notes=["<script>alert(1)</script>"])
    monkeypatch.setattr(forecast, "make", lambda *a, **k: (noted, []))
    jobs.evening()
    page = (project / "_site" / "index.html").read_text(encoding="utf-8")
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)" in page
