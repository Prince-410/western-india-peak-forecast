"""Put together one evening's forecast: five states, five methods, one headline."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from importlib.resources import files
from pathlib import Path
from typing import Any

import pandas as pd

from peakcast import backtest, clock, config, features, ranges, store
from peakcast.models import CONTENDERS, METHODS, lgbm, timesfm

LIVE_HISTORY = "live"  # data/history/live.csv: what the models said each evening since launch
PARTS = ("mw", "low", "high")
type Numbers = pd.DataFrame  # columns mw, low, high; one row per day and state


@dataclass(frozen=True)
class Recipe:
    """The choices frozen at launch (recipe.json)."""

    version: str
    headline: str
    timesfm: str  # "calendar" or "plain"

    @classmethod
    def load(cls) -> Recipe:
        text = files("peakcast").joinpath("recipe.json").read_text(encoding="utf-8")
        recipe = cls(**json.loads(text))
        if recipe.headline not in CONTENDERS or recipe.timesfm not in ("calendar", "plain"):
            raise ValueError(f"recipe.json is not valid: {recipe}")
        return recipe


def code_fingerprint() -> str:
    """Git's own hash of the src folder. It stays the same for as long as the code does."""
    done = subprocess.run(
        ["git", "rev-parse", "HEAD:src"], cwd=config.ROOT, capture_output=True, text=True
    )
    return done.stdout.strip() if done.returncode == 0 else "unknown"


def _points(values: pd.Series) -> Numbers:
    return pd.DataFrame({part: values for part in PARTS})


def past_forecasts(recipe: Recipe, rows: pd.DataFrame) -> dict[str, Numbers]:
    """What each method said about earlier days: first the replay, then the live evenings."""
    past = {"last_week": _points(rows["last_week"]), "latest": _points(rows["latest"])}
    live = backtest.history_file(LIVE_HISTORY)
    said = pd.read_csv(live, parse_dates=["date"]) if live.exists() else None
    for method, name in (("lightgbm", "lightgbm"), ("timesfm", f"timesfm_{recipe.timesfm}")):
        parts = [backtest.load(name)] if backtest.history_file(name).exists() else []
        if said is not None:
            mine = said[said["method"] == method].set_index(["date", "state"])[list(PARTS)]
            parts.append(mine.rename_axis(["day", "place"]))
        if parts:
            joined = pd.concat(parts)
            past[method] = joined[~joined.index.duplicated(keep="last")].sort_index()
    if "lightgbm" in past and "timesfm" in past:
        past["average"] = backtest.average(past["lightgbm"], past["timesfm"])
    return past


def _attempt(method: str, make: Callable[[], Numbers], notes: list[str]) -> Numbers | None:
    try:
        numbers = make()
        if numbers.empty or numbers[list(PARTS)].isna().any(axis=None):
            raise ValueError("some values are missing")
        return numbers
    except Exception as err:  # one broken method must not stop the evening
        notes.append(f"{METHODS[method]} could not run ({type(err).__name__}: {err})")
        return None


def make(
    connection: sqlite3.Connection,
    evening: date,
    recipe: Recipe,
    notes: list[str] | None = None,
    run_timesfm: Callable[..., Numbers] = timesfm.predict,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """The document to publish, and the models' raw numbers, kept to set future ranges."""
    notes = list(notes or [])
    target = pd.Timestamp(evening) + pd.Timedelta(days=1)
    rows = features.table(connection, clock.days(config.FIRST_WEATHER_RUN, evening))
    tomorrow = rows[rows["target"] == target]
    outcome = backtest.labels(connection, rows)
    graded = (outcome["known_at"] <= clock.stamp(clock.cutoff(evening))).to_numpy(dtype=bool)

    def run_lightgbm() -> Numbers:
        if tomorrow["tmax"].isna().any():
            raise ValueError("no weather forecast for tomorrow")
        train = graded & rows["tmax"].notna().to_numpy()
        return lgbm.predict(lgbm.fit(rows[train], outcome.loc[train, "peak_mw"]), tomorrow)

    raw = {"last_week": _points(tomorrow["last_week"]), "latest": _points(tomorrow["latest"])}
    for method, run in (
        ("lightgbm", run_lightgbm),
        (
            "timesfm",
            lambda: run_timesfm(connection, [evening], calendar=recipe.timesfm == "calendar"),
        ),
    ):
        if (numbers := _attempt(method, run, notes)) is not None:
            raw[method] = numbers
    if "lightgbm" in raw and "timesfm" in raw:
        raw["average"] = backtest.average(raw["lightgbm"], raw["timesfm"])

    past = past_forecasts(recipe, rows)
    truth = outcome.loc[graded, "peak_mw"].rename("actual")
    states: dict[str, Any] = {}
    for state in config.STATES:
        mine = truth.xs(state, level="place")
        methods: dict[str, dict[str, int]] = {}
        for method in METHODS:
            if method not in raw:
                continue
            if method not in past:
                notes.append(f"{METHODS[method]} has no past forecasts to set a range from")
                continue
            before = past[method].xs(state, level="place").join(mine, how="inner").sort_index()
            mw, low, high = (float(raw[method].at[(target, state), part]) for part in PARTS)
            try:
                low, high = ranges.apply(mw, low, high, ranges.stretch(before[:target]))
            except ValueError as err:
                notes.append(f"{METHODS[method]} has no range for {state} ({err})")
                continue
            methods[method] = {"mw": round(mw), "low": round(low), "high": round(high)}
        headline = next(
            m for m in (recipe.headline, "lightgbm", "timesfm", "latest") if m in methods
        )
        if headline != recipe.headline:
            notes.append(f"{state} uses the fallback method: {METHODS[headline]}")
        row = tomorrow.loc[(target, state)]
        states[state] = {
            "headline": headline,
            **methods[headline],
            "data_through": row["data_through"].date().isoformat(),
            "weather_run": None
            if pd.isna(row["weather_run"])
            else f"{row['weather_run'].date().isoformat()}T00:00Z",
            "methods": methods,
        }
    newest = min(entry["data_through"] for entry in states.values())
    if newest < (evening - clock.DAY).isoformat():
        notes.append(f"The report for {evening - clock.DAY} was not out by the cut-off")
    document = {
        "target_date": target.date().isoformat(),
        "status": "official" if target.date() >= config.FIRST_OFFICIAL_DAY else "rehearsal",
        "issued_at": clock.stamp(clock.now()),
        "data_cutoff": clock.stamp(clock.cutoff(evening)),
        "deadline": clock.stamp(clock.deadline(target.date())),
        "recipe": recipe.version,
        "code": code_fingerprint(),
        "range_holds": f"{ranges.COVERAGE:.0%} of days",
        "notes": list(dict.fromkeys(notes)),
        "states": states,
    }
    memory = [
        {
            "date": target.date().isoformat(),
            "state": state,
            "method": method,
            **{part: f"{raw[method].at[(target, state), part]:.1f}" for part in PARTS},
        }
        for method in ("lightgbm", "timesfm")
        if method in raw
        for state in config.STATES
    ]
    return document, memory


def remember(memory: list[dict[str, str]]) -> Path:
    """Add tonight's raw numbers to data/history/live.csv."""
    path = backtest.history_file(LIVE_HISTORY)
    old = store.read_file(path) if path.exists() else []
    merged = {(r["date"], r["state"], r["method"]): r for r in [*old, *memory]}
    store.write_file(path, backtest.COLUMNS, [merged[k] for k in sorted(merged)])
    return path


def file_for(target: date) -> str:
    """Where a forecast lives in the repository."""
    return f"forecasts/{target.year}/{target.isoformat()}.json"


def to_json(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode()
