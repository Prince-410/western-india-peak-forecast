"""One-off loading of history. Safe to stop and restart: finished days are skipped."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from peakcast import clock, config, store
from peakcast.sources import grid_india, weather


def _say(text: str) -> None:
    print(f"{clock.now():%H:%M:%S} {text}", flush=True)


def reports(first: date, last: date, workers: int = 3) -> int:
    """Load official reports month by month, newest month first."""
    client = grid_india.default_client()
    done = {row["file_id"] for row in store.read("reports")}
    files = [f for f in grid_india.list_reports(client, first, last) if str(f.file_id) not in done]
    _say(f"{len(files)} report files to load")

    def load(file: grid_india.ReportFile):  # type: ignore[no-untyped-def]
        try:
            content = client.fetch(file.path)
            return grid_india.to_rows(file, content, grid_india.parse(content), client.source)
        except Exception as err:
            return f"{file.day} (file {file.file_id}): {type(err).__name__}: {err}"

    problems = 0
    for month in sorted({f.day.strftime("%Y-%m") for f in files}, reverse=True):
        batch = [f for f in files if f.day.strftime("%Y-%m") == month]
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(load, batch))
        good = [r for r in results if not isinstance(r, str)]
        store.add("peaks", [row for _, peaks in good for row in peaks])
        store.add("reports", [listing for listing, _ in good])  # last, so it marks completion
        for text in (r for r in results if isinstance(r, str)):
            problems += 1
            _say(f"PROBLEM {text}")
        _say(f"{month}: {len(good)} of {len(batch)} files stored")
    return problems


def weather_runs(first: date, last: date) -> None:
    """Load one forecast run per day, newest first, at the pace the free service allows."""
    done = {row["run_date"] for row in store.read("weather")}
    todo = [d for d in reversed(clock.days(first, last)) if d.isoformat() not in done]
    pacer = weather.Pacer(config.BUILD / "open_meteo_calls.json")
    _say(f"{len(todo)} weather runs to load")
    batch: list[dict[str, str]] = []
    for i, day in enumerate(todo, 1):
        pacer.wait(len(config.CITIES))
        try:
            batch += weather.fetch_run(day)
        except weather.LimitReached as err:
            _say(f"stopped at {day}: {err}")
            break
        except weather.WeatherError as err:
            _say(f"PROBLEM {day}: {err}")
        if i % 15 == 0 or i == len(todo):
            store.add("weather", batch)
            batch = []
            _say(f"{i} of {len(todo)} done, back to {day}")
    store.add("weather", batch)


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "reports":
        sys.exit(1 if reports(config.FIRST_OFFICIAL_REPORT, clock.now().date() - clock.DAY) else 0)
    if what == "weather":
        weather_runs(config.FIRST_WEATHER_RUN, clock.now().date())
