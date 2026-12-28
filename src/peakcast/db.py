"""Build the SQLite database from the files kept in git, and ask it questions."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

import pandas as pd

from peakcast import clock, config, store
from peakcast.sources import weather


def _insert(db: sqlite3.Connection, table: str, rows: Iterable[Mapping[str, Any]]) -> None:
    rows = list(rows)
    if rows:
        names = list(rows[0])
        marks = ", ".join(f":{n}" for n in names)
        db.executemany(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({marks})", rows)


def forecast_rows(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One published forecast file, flattened to a line per state and method."""
    return [
        {
            "target_date": document["target_date"],
            "state": state,
            "method": method,
            "mw": numbers["mw"],
            "low": numbers["low"],
            "high": numbers["high"],
            "headline": int(method == entry["headline"]),
            "status": document["status"],
            "issued_at": document["issued_at"],
            "data_through": entry["data_through"],
        }
        for state, entry in document["states"].items()
        for method, numbers in entry["methods"].items()
    ]


def build(
    path: Path | str = ":memory:", data: Path | None = None, forecasts: Path | None = None
) -> sqlite3.Connection:
    data = data or config.DATA
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(files("peakcast").joinpath("schema.sql").read_text(encoding="utf-8"))
    _insert(
        db,
        "cities",
        [
            {"city": c.name, "state": c.state, "lat": c.lat, "lon": c.lon, "weight": c.weight}
            for c in config.CITIES
        ],
    )
    _insert(db, "reports", store.read("reports", data))
    _insert(
        db,
        "peaks",
        [
            {
                **row,
                "shortage_mw": row["shortage_mw"] or None,
                "energy_mu": row["energy_mu"] or None,
            }
            for row in store.read("peaks", data)
        ],
    )
    _insert(
        db,
        "weather",
        [
            {**row, "known_at": clock.stamp(weather.known_at(date.fromisoformat(row["run_date"])))}
            for row in store.read("weather", data)
        ],
    )
    if (data / "holidays.csv").exists():
        _insert(db, "holidays", store.read_file(data / "holidays.csv"))
    for file in sorted((forecasts or config.FORECASTS).glob("*/*.json")):
        _insert(db, "forecasts", forecast_rows(json.loads(file.read_text(encoding="utf-8"))))
    db.commit()
    return db


def peak_versions(db: sqlite3.Connection, until: datetime) -> pd.DataFrame:
    """Every official figure published by `until`, in the order it was published."""
    marks = ", ".join("?" for _ in config.STATES)
    return pd.read_sql_query(
        f"""
        SELECT date, state, peak_mw, known_at
        FROM peaks
        WHERE known_at <= ? AND state IN ({marks})
        ORDER BY known_at, source LIKE '%copy%' DESC, CAST(file_id AS INTEGER)
        """,
        db,
        params=[clock.stamp(until), *config.STATES],
        parse_dates=["date"],
    )


def state_weather(db: sqlite3.Connection, until: datetime) -> pd.DataFrame:
    """Every weather forecast published by `until`, averaged to states."""
    return pd.read_sql_query(
        "SELECT * FROM state_weather WHERE known_at <= ? ORDER BY run_date, lead, state",
        db,
        params=[clock.stamp(until)],
        parse_dates=["run_date", "date"],
    )


def holidays(db: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM holidays ORDER BY date", db, parse_dates=["date"])


def official(db: sqlite3.Connection) -> pd.DataFrame:
    """Official peaks as a table of days by states, for grading only."""
    rows = pd.read_sql_query("SELECT date, state, peak_mw FROM official", db, parse_dates=["date"])
    rows = rows[rows["state"].isin(config.STATES)]
    table = rows.pivot(index="date", columns="state", values="peak_mw")
    return table.reindex(columns=list(config.STATES))
