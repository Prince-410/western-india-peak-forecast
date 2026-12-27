"""Choices rather than code: places, times and paths."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

ROOT = Path(os.environ.get("PEAKCAST_ROOT") or Path(__file__).resolve().parents[2])
DATA = ROOT / "data"
FORECASTS = ROOT / "forecasts"
SCORES = ROOT / "scores"
BUILD = ROOT / "build"

REPO = os.environ.get("GITHUB_REPOSITORY") or "Prince-410/western-india-peak-forecast"
BRANCH = "main"

STATES = ("Gujarat", "Maharashtra", "Madhya Pradesh", "Chhattisgarh", "Goa")
STATE_CODES = {
    "Gujarat": "GJ",
    "Maharashtra": "MH",
    "Madhya Pradesh": "MP",
    "Chhattisgarh": "CG",
    "Goa": "GA",
}

# Nothing that becomes known after this time (IST) may be used for tomorrow's forecast.
CUTOFF = time(19, 30)

# Forecasts for days before this one are rehearsals: published, but not counted in the score.
FIRST_OFFICIAL_DAY = date(2027, 1, 11)

# Grid-India moved its website in spring 2025, so upload times before June 2025 show the date of
# the move, not the date of publication. For those reports we assume noon on the next day.
UPLOAD_TIMES_RELIABLE_FROM = date(2025, 6, 1)
ASSUMED_PUBLICATION = time(12, 0)

FIRST_OFFICIAL_REPORT = date(2024, 1, 1)  # official Excel files are read from here on
FIRST_WEATHER_RUN = date(2024, 3, 14)  # start of the ECMWF single-run archive


@dataclass(frozen=True)
class City:
    name: str
    state: str
    lat: float
    lon: float
    weight: float  # people living in the surrounding region, in millions (2011 Census, rounded)


CITIES = (
    City("Ahmedabad", "Gujarat", 23.02, 72.57, 17.4),
    City("Rajkot", "Gujarat", 22.30, 70.80, 15.4),
    City("Vadodara", "Gujarat", 22.31, 73.18, 13.1),
    City("Surat", "Gujarat", 21.17, 72.83, 12.3),
    City("Bhuj", "Gujarat", 23.24, 69.67, 2.1),
    City("Mumbai", "Maharashtra", 19.08, 72.88, 28.6),
    City("Pune", "Maharashtra", 18.52, 73.86, 23.4),
    City("Nagpur", "Maharashtra", 21.15, 79.09, 23.0),
    City("Chhatrapati Sambhajinagar", "Maharashtra", 19.88, 75.34, 18.7),
    City("Nashik", "Maharashtra", 20.00, 73.79, 18.6),
    City("Indore", "Madhya Pradesh", 22.72, 75.86, 21.2),
    City("Jabalpur", "Madhya Pradesh", 23.18, 79.99, 21.1),
    City("Bhopal", "Madhya Pradesh", 23.26, 77.41, 19.3),
    City("Gwalior", "Madhya Pradesh", 26.22, 78.18, 11.0),
    City("Raipur", "Chhattisgarh", 21.25, 81.63, 11.6),
    City("Bilaspur", "Chhattisgarh", 22.08, 82.14, 10.9),
    City("Jagdalpur", "Chhattisgarh", 19.08, 82.02, 3.1),
    City("Panaji", "Goa", 15.49, 73.83, 1.5),
)
