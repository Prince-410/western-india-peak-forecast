"""Build the public web page: one self-contained HTML file in _site/.

It lives apart from `peakcast` so that the page can be improved during the live run without touching
the code that makes, saves and grades the forecasts.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from jinja2 import Environment, PackageLoader, StrictUndefined

from peakcast import backtest, clock, config, db, forecast, grade, publish, store
from peakcast.models import METHODS

OUT = config.ROOT / "_site"
CHART_DAYS = 60
WORST = 5


def _day(value: str | date) -> str:
    """2026-10-15 -> 15 Oct 2026"""
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{day.day} {day:%b %Y}"


def _score(rows: pd.DataFrame) -> list[dict[str, Any]]:
    """The score table, with an average line at the end."""
    if rows.empty:
        return []
    table = grade.summary(rows)
    lines = [{"state": state, **line} for state, line in table.to_dict("index").items()]
    mean = table[["ours", "last_week", "latest"]].mean().to_dict()
    total = table[["days", "inside"]].sum().to_dict()
    return [*lines, {"state": "All five", **mean, **total}]


def _worst(rows: pd.DataFrame) -> list[dict[str, Any]]:
    head = rows[rows["headline"] == 1].sort_values("miss_pct", ascending=False)
    return [{str(k): v for k, v in row.items()} for row in head.head(WORST).to_dict("records")]


def _charts(
    connection: sqlite3.Connection, index: dict[str, dict[str, str]], last: date
) -> dict[str, list[dict[str, Any]]]:
    """Per state, one entry a day: the official peak and what we had said, where they exist."""
    official = db.official(connection)
    said = pd.read_sql_query("SELECT * FROM forecasts WHERE headline = 1", connection)
    ours = {(r["target_date"], r["state"]): r for r in said.to_dict("records")}
    charts: dict[str, list[dict[str, Any]]] = {}
    for state in config.STATES:
        points = []
        for day in clock.days(last - timedelta(days=CHART_DAYS), last):
            key = day.isoformat()
            moment = pd.Timestamp(day)
            actual = official.at[moment, state] if moment in official.index else None
            mine = ours.get((key, state))
            points.append(
                {
                    "day": key,
                    "official": None if actual is None or pd.isna(actual) else round(actual),
                    "forecast": mine and round(mine["mw"]),
                    "low": mine and round(mine["low"]),
                    "high": mine and round(mine["high"]),
                    "status": mine and mine["status"],
                    "commit": index.get(key, {}).get("commit"),
                }
            )
        charts[state] = points
    return charts


def _newest(index: dict[str, dict[str, str]]) -> dict[str, Any] | None:
    files = sorted(config.FORECASTS.glob("*/*.json"))
    if not files:
        return None
    document: dict[str, Any] = json.loads(files[-1].read_text(encoding="utf-8"))
    entry = index.get(document["target_date"])
    document["commit"] = entry and entry["commit"]
    document["saved_at"] = entry and datetime.fromisoformat(entry["saved_at"])
    return document


def context(connection: sqlite3.Connection) -> dict[str, Any]:
    now = clock.now()
    index = (
        {r["target_date"]: r for r in store.read_file(publish.INDEX)}
        if publish.INDEX.exists()
        else {}
    )
    graded = grade.graded(connection)
    official = graded[graded["status"] == "official"]
    rehearsal = graded[graded["status"] == "rehearsal"]
    newest = _newest(index)
    last = date.fromisoformat(newest["target_date"]) if newest else now.date()
    replay = backtest.history_file("summary").with_suffix(".json")
    return {
        "now": now,
        "newest": newest,
        "tomorrow": now.date() + clock.DAY,
        "launched": now.date() + clock.DAY >= config.FIRST_OFFICIAL_DAY,
        "first_official": config.FIRST_OFFICIAL_DAY,
        "score": _score(official),
        "days": int(official["target_date"].nunique()),
        "rehearsal": _score(rehearsal),
        "rehearsal_days": int(rehearsal["target_date"].nunique()),
        "worst": _worst(official),
        "missed": grade.missed_days(now.date()),
        "replay": json.loads(replay.read_text(encoding="utf-8")) if replay.exists() else None,
        "charts": _charts(connection, index, max(last, now.date())),
        "states": config.STATES,
        "methods": METHODS,
        "headline": METHODS[forecast.Recipe.load().headline],
        "repo": f"https://github.com/{config.REPO}",
    }


def build(connection: sqlite3.Connection, out: Path | None = None) -> Path:
    env = Environment(
        loader=PackageLoader("peakcast_page"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["mw"] = lambda value: f"{value:,.0f}"
    env.filters["day"] = _day
    env.filters["short_day"] = lambda value: _day(value)[:-5]  # without the year
    page = env.get_template("page.html").render(**context(connection))
    target = (out or OUT) / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8", newline="\n")
    return target
