"""A public copy of the same reports: the MIT-licensed Grid-Sentinel project.

Used for 2019-2023 history, which Grid-India only publishes as PDFs, and as a last resort if
neither the relay nor the laptop can deliver a report.
https://github.com/HalcyonVector/Grid-Sentinel
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

import requests

from peakcast import clock, config
from peakcast.sources import grid_india

URL = (
    "https://raw.githubusercontent.com/HalcyonVector/Grid-Sentinel/{ref}/Dataset/study3_states.csv"
)
SOURCE = "grid-sentinel copy"


def fetch(ref: str = "main") -> list[dict[str, str]]:
    response = requests.get(URL.format(ref=ref), timeout=60, headers={"User-Agent": "peakcast"})
    response.raise_for_status()
    return list(csv.DictReader(io.StringIO(response.text)))


def rows_for(
    copy: list[dict[str, str]], first: date, last: date, fetched: datetime | None = None
) -> list[dict[str, str]]:
    """Peaks table lines for these days.

    History counts as known at noon on the next day. For live use, pass the time we fetched the
    copy: we cannot prove we knew the figure any earlier than that.
    """
    out = []
    for row in copy:
        day = date.fromisoformat(row["date"])
        peak = grid_india._number(row["max_demand_met_mw"])
        if not first <= day <= last or not peak or peak <= 0:
            continue
        noon = datetime.combine(day + clock.DAY, config.ASSUMED_PUBLICATION, clock.IST)
        name = row["state"].strip()
        out.append(
            {
                "date": day.isoformat(),
                "state": grid_india.FULL_NAMES.get(name, name),
                "peak_mw": grid_india._plain(peak),
                "shortage_mw": grid_india._plain(
                    grid_india._number(row.get("shortage_max_demand_mw", ""))
                ),
                "energy_mu": grid_india._plain(grid_india._number(row.get("energy_met_mu", ""))),
                "file_id": "copy",
                "known_at": clock.stamp(max(fetched, noon) if fetched else noon),
                "source": SOURCE,
            }
        )
    return out
