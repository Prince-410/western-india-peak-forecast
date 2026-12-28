"""The daily jobs: midday, evening, and the laptop's two backups.

Midday and evening return what they did and any alarms. The workflow raises those at the very end,
after everything that could be saved has been saved.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from pathlib import Path

import peakcast_page
from peakcast import clock, config, db, fetch, forecast, github, grade, publish, store
from peakcast.sources import grid_india, mirror

REPORT_IS_LATE = time(17, 0)  # nine reports in ten are out by noon
EVENING_RUNS_FROM = time(14, 0)  # a run started earlier stops at once
EVENING_RUNS_DONE = time(19, 45)  # by now a run that waited for the cut-off has published


@dataclass
class Outcome:
    said: list[str] = field(default_factory=list)
    alarms: list[str] = field(default_factory=list)


def _has_report(day: date, data: Path | None = None) -> bool:
    """Is the official report for this day stored? The public copy does not count."""
    file = store.folder("peaks", data) / f"{day:%Y-%m}.csv"
    rows = store.read_file(file) if file.exists() else []
    return any(r["date"] == day.isoformat() and r["source"] != mirror.SOURCE for r in rows)


def _update_record(just_saved: dict[date, github.Commit] | None = None) -> list[Path]:
    """Refresh the index and the scores. Returns the files that changed."""
    changed = [publish.INDEX] if publish.refresh_index(just_saved) else []
    if grade.write(grade.graded(db.build())):
        changed.append(grade.SCORES)
    return changed


def _missed(today: date) -> list[str]:
    """An alarm if last evening went by without a forecast. It is quiet until the first one."""
    first = min((f.stem for f in config.FORECASTS.glob("*/*.json")), default="9999")
    if first <= today.isoformat() and grade.missed_days(today, first=today):
        return [f"No forecast for {today} was published in time"]
    return []


def evening(dry_run: bool = False) -> Outcome:
    """Forecast tomorrow, save it to GitHub, and only then update the web page."""
    out = Outcome()
    today = clock.now().date()
    target = today + clock.DAY
    saved: dict[date, github.Commit] = {}
    if github.exists(forecast.file_for(target)) and not dry_run:
        out.said.append(f"The forecast for {target} is already public.")
    else:
        if not dry_run:
            try:
                publish.check_window(target, clock.now())
            except publish.Refused as no:
                out.said.append(f"Nothing published: {no}.")
                return out
        reports, notes = fetch.reports(today)
        weather, more = fetch.weather_run(today)
        document, memory = forecast.make(db.build(), today, forecast.Recipe.load(), [*notes, *more])
        out.said += describe(document)
        out.alarms += document["notes"]
        if dry_run:
            out.said.append("Dry run: nothing was saved.")
            return out
        live = forecast.remember(memory)
        saved[target] = publish.save_forecast(document, [*reports, *weather, live])
        out.said.append(f"Saved at {clock.stamp(saved[target].saved_at)}: {saved[target].url}")
        if saved[target].saved_at >= clock.deadline(target):
            out.alarms.append(f"GitHub saved the forecast for {target} after midnight")
        if not saved[target].verified:
            out.alarms.append(f"GitHub did not sign the forecast for {target}")
    if changed := _update_record(saved):
        github.commit(publish.as_files(changed), f"Index and scores, {today}")
    out.alarms += _missed(today)
    peakcast_page.build(db.build())  # last, so that a fault in the page cannot hold up the record
    return out


def midday() -> Outcome:
    """Bring in yesterday's report and today's weather run, grade, and update the page."""
    out = Outcome()
    now = clock.now()
    today, yesterday = now.date(), now.date() - clock.DAY
    reports, notes = fetch.reports(today)
    weather, more = fetch.weather_run(today)
    out.said += [*notes, *more]
    changed = [*reports, *weather, *_update_record()]
    if changed:
        done = github.commit(publish.as_files(changed), f"Official figures and weather, {today}")
        out.said.append(f"Saved {len(changed)} files: {done.url}")
    else:
        out.said.append("Nothing new.")
    peakcast_page.build(db.build())
    if _has_report(yesterday):
        out.said.append(f"The official report for {yesterday} is in.")
    elif now.time() >= REPORT_IS_LATE:
        out.alarms.append(f"The official report for {yesterday} is still missing")
    out.alarms += _missed(today)
    if altered := publish.altered_forecasts():
        out.alarms.append(f"Published forecasts were changed: {', '.join(altered)}")
    return out


def send_report() -> list[str]:
    """Backup from a computer in India: send yesterday's report if the relay could not."""
    today = clock.now().date()
    yesterday = today - clock.DAY
    months = sorted({f"{today - timedelta(days=n):%Y-%m}" for n in (0, 7, 28, 35)})
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder) / "data"
        for name in (f"{table}/{month}.csv" for table in ("peaks", "reports") for month in months):
            if (content := github.read(f"data/{name}")) is not None:
                (data / name).parent.mkdir(parents=True, exist_ok=True)
                (data / name).write_bytes(content)
        if _has_report(yesterday, data):
            return [f"GitHub already has the report for {yesterday}."]
        changed, notes = fetch.reports(today, grid_india.DirectClient(), data)
        if not changed:
            return [*notes, f"The report for {yesterday} is not out yet."]
        files = publish.as_files(changed, Path(folder))
        done = github.commit(files, f"Official figures sent from a laptop, {today}")
    github.start("midday.yml")  # grades the new figures and updates the page
    return [*notes, f"Saved {len(changed)} files: {done.url}"]


def start_evening() -> list[str]:
    """Backup for GitHub's timer: start tonight's run on GitHub if nothing else has."""
    now = clock.now()
    target = now.date() + clock.DAY
    if now.time() < EVENING_RUNS_FROM:
        return []
    if github.exists(forecast.file_for(target)):
        return [f"The forecast for {target} is public."]
    if now.time() < EVENING_RUNS_DONE and github.in_line("evening.yml"):
        return [f"A run for {target} is waiting on GitHub."]
    github.start("evening.yml", dry_run="false")
    return [f"Started the run for {target} on GitHub."]


def describe(document: dict[str, object]) -> list[str]:
    """A forecast as short lines of text."""
    states: dict[str, dict[str, object]] = document["states"]  # type: ignore[assignment]
    lines = [f"Forecast for {document['target_date']} ({document['status']})"]
    for state in config.STATES:
        e = states[state]
        lines.append(f"{state}: {e['mw']:,} MW, likely {e['low']:,} to {e['high']:,}")
    return lines + [f"Note: {note}" for note in document["notes"]]  # type: ignore[attr-defined]
