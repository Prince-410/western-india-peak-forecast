"""Bring in the newest official report and today's weather run.

Reports are tried in this order: Grid-India (through the relay, or directly from India), then the
public copy. Whatever goes wrong is noted, not hidden: the notes are saved with the forecast.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from peakcast import clock, config, store
from peakcast.sources import grid_india, mirror, weather

LOOK_BACK_DAYS = 7  # late or re-issued reports are picked up for a week


def _typical_peaks(before: date, data: Path | None = None) -> dict[str, float]:
    recent: dict[str, list[float]] = {s: [] for s in config.STATES}
    earliest = (before - timedelta(days=28)).isoformat()
    for row in store.read("peaks", data):
        if row["state"] in recent and earliest <= row["date"] < before.isoformat():
            recent[row["state"]].append(float(row["peak_mw"]))
    return {s: float(np.median(v)) for s, v in recent.items() if v}


def implausible(report: grid_india.Report, data: Path | None = None) -> str | None:
    """A report far outside the last month is more likely a typing error than a real day."""
    for state, usual in _typical_peaks(report.day, data).items():
        peak = report.states[state].peak_mw
        if not 0.4 * usual <= peak <= 1.8 * usual:
            return f"{state} shows {peak:,.0f} MW, but the recent norm is {usual:,.0f} MW"
    return None


def reports(
    today: date, client: grid_india.Client | None = None, data: Path | None = None
) -> tuple[list[Path], list[str]]:
    """Store every report we do not have yet. Returns changed files and notes."""
    changed: list[Path] = []
    notes: list[str] = []
    first, last = today - timedelta(days=LOOK_BACK_DAYS), today - clock.DAY
    try:
        client = client or grid_india.default_client()
        have = {row["file_id"] for row in store.read("reports", data)}
        for file in grid_india.list_reports(client, first, last):
            if str(file.file_id) in have:
                continue
            try:
                content = client.fetch(file.path)
                report = grid_india.parse(content)
                if doubt := implausible(report, data):
                    raise grid_india.ReportError(doubt)
                listing, peaks = grid_india.to_rows(file, content, report, client.source)
            except grid_india.ReportError as err:
                notes.append(f"Report for {file.day} was set aside: {err}")
                continue
            changed += store.add("peaks", peaks, data) + store.add("reports", [listing], data)
    except Exception as err:  # the evening must go on without Grid-India
        notes.append(f"Grid-India could not be reached ({type(err).__name__})")

    wanted = {d.isoformat() for d in clock.days(first, last)}
    if missing := wanted - {
        r["date"] for r in store.read("peaks", data) if r["state"] == "Gujarat"
    }:
        try:
            copy = mirror.rows_for(mirror.fetch(), first, last, fetched=clock.now())
            copy = [row for row in copy if row["date"] in missing]
            changed += store.add("peaks", copy, data)
            if days := sorted({row["date"] for row in copy}):
                notes.append(f"Figures for {', '.join(days)} came from the public copy")
        except Exception as err:
            notes.append(f"The public copy could not be reached ({type(err).__name__})")
    return sorted(set(changed)), notes


def weather_run(
    today: date, download: Callable[[date], list[dict[str, str]]] = weather.fetch_run
) -> tuple[list[Path], list[str]]:
    """Store today's run, and yesterday's if it was missed."""
    changed: list[Path] = []
    notes: list[str] = []
    have = {row["run_date"] for row in store.read("weather")}
    for day in (today - clock.DAY, today):
        if day.isoformat() in have:
            continue
        try:
            changed += store.add("weather", download(day))
        except Exception as err:
            notes.append(f"Weather run of {day} is not available ({err or type(err).__name__})")
    return sorted(set(changed)), notes
