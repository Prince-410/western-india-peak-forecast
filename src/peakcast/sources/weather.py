"""Weather forecasts exactly as they stood on each day, from Open-Meteo's single-run archive.

We use one model run per day: ECMWF's global forecast started at 00 UTC (05:30 IST). It is out by
about noon IST, well before the 19:30 cut-off, both today and in the archive. Open-Meteo's simpler
"previous day" archive is not safe here: for hours after 17:30 IST it holds a later run that is
only published late that night.

Weather data by Open-Meteo.com (CC BY 4.0), from ECMWF.
"""

from __future__ import annotations

import json
import statistics
import time
from collections import deque
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from peakcast import clock, config

URL = "https://single-runs-api.open-meteo.com/v1/forecast"
SOURCE = "ecmwf_ifs 00z"
LEADS = (0, 1, 2)  # today, tomorrow and the day after, counted from the day of the run
VARIABLES = {
    "temperature_2m": "temp",
    "dew_point_2m": "dew",
    "relative_humidity_2m": "rh",
    "cloud_cover": "cloud",
    "shortwave_radiation": "sun",
    "precipitation": "rain",
    "wind_speed_10m": "wind",
}


class WeatherError(Exception):
    pass


class LimitReached(WeatherError):
    """Open-Meteo asked us to slow down."""


class Pacer:
    """Keeps a long download inside the free limits, counting each city as one call."""

    LIMITS = (
        (60, 540),
        (3600, 4860),
        (86_400, 9720),
    )  # seconds, calls (a little under the real cap)

    def __init__(self, path: Path) -> None:
        self.path = path
        self.calls: deque[tuple[float, int]] = deque()
        if path.exists():
            self.calls.extend((t, n) for t, n in json.loads(path.read_text()))

    def wait(self, cost: int) -> None:
        while pause := self.pause(cost, time.time()):
            time.sleep(min(pause, 60))
        self.calls.append((time.time(), cost))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(list(self.calls)))

    def pause(self, cost: int, now: float) -> float:
        """Seconds until another request of this size fits under every limit."""
        while self.calls and self.calls[0][0] < now - 86_400:
            self.calls.popleft()
        longest = 0.0
        for window, limit in self.LIMITS:
            recent = [(t, n) for t, n in self.calls if t > now - window]
            excess = sum(n for _, n in recent) + cost - limit
            for t, n in recent:
                if excess <= 0:
                    break
                excess -= n
                longest = max(longest, t + window - now)
        return longest


def request_run(
    run_day: date, cities: Iterable[config.City] = config.CITIES
) -> list[dict[str, Any]]:
    cities = tuple(cities)
    params = {
        "latitude": ",".join(str(c.lat) for c in cities),
        "longitude": ",".join(str(c.lon) for c in cities),
        "hourly": ",".join(VARIABLES),
        "run": f"{run_day.isoformat()}T00:00",
        "models": "ecmwf_ifs",
        "forecast_days": str(max(LEADS) + 2),
        "timezone": "Asia/Kolkata",
    }
    for attempt in range(5):
        try:
            response = requests.get(
                URL, params=params, timeout=60, headers={"User-Agent": "peakcast"}
            )
        except requests.RequestException as err:
            problem = f"{type(err).__name__}"
        else:
            if response.ok:
                body = response.json()
                return body if isinstance(body, list) else [body]
            reason = (
                response.json().get("reason", "")
                if "json" in response.headers.get("content-type", "")
                else ""
            )
            problem = f"HTTP {response.status_code} {reason}".strip()
            if "limit exceeded" in reason.lower():
                raise LimitReached(problem)
            if response.status_code == 400 and "concurrent" not in reason.lower():
                raise WeatherError(problem)  # for example, the run is not out yet
        time.sleep(2 * 2**attempt)
    raise WeatherError(problem)


def daily_rows(
    run_day: date, answers: list[dict[str, Any]], cities: Iterable[config.City] = config.CITIES
) -> list[dict[str, str]]:
    """Turn hourly values into one line per city and day. Days run midnight to midnight IST."""
    rows = []
    for city, answer in zip(tuple(cities), answers, strict=True):
        hourly = answer["hourly"]
        stamps = [datetime.fromisoformat(t) for t in hourly["time"]]
        for lead in LEADS:
            day = run_day + timedelta(days=lead)
            hours = [i for i, t in enumerate(stamps) if t.date() == day]
            value = {
                short: [v for i in hours if (v := hourly[name][i]) is not None]
                for name, short in VARIABLES.items()
            }
            if len(value["temp"]) < (18 if lead == 0 else 24) or not all(value.values()):
                raise WeatherError(f"{city.name}: incomplete forecast for {day}")
            mean = {k: statistics.fmean(v) for k, v in value.items()}
            rows.append(
                {
                    "run_date": run_day.isoformat(),
                    "city": city.name,
                    "date": day.isoformat(),
                    "lead": str(lead),
                    "tmax": f"{max(value['temp']):.1f}",
                    "tmean": f"{mean['temp']:.1f}",
                    "tmin": f"{min(value['temp']):.1f}",
                    "dew": f"{mean['dew']:.1f}",
                    "rh": f"{mean['rh']:.0f}",
                    "cloud": f"{mean['cloud']:.0f}",
                    "sun": f"{sum(value['sun']) * 0.0036:.1f}",  # W/m2 each hour -> MJ/m2 a day
                    "rain": f"{sum(value['rain']):.1f}",
                    "wind": f"{mean['wind']:.1f}",
                    "source": SOURCE,
                }
            )
    return rows


def fetch_run(run_day: date) -> list[dict[str, str]]:
    return daily_rows(run_day, request_run(run_day))


def known_at(run_day: date) -> datetime:
    """The 00 UTC run is published about six hours after it starts; we allow an hour more."""
    return datetime.combine(run_day, datetime.min.time(), clock.IST) + timedelta(
        hours=12, minutes=30
    )
