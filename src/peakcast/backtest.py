"""Replay past evenings: what would each method have said, using only what was known then?

    python -m peakcast.backtest timesfm      on GitHub's machines (the model is about 1 GB)
    python -m peakcast.backtest lightgbm     refits every evening, like the live job
    python -m peakcast.backtest report       compares all methods

Results go to data/history/. They also serve the live job, which needs recent misses to set its
ranges.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from peakcast import clock, config, db, features, store
from peakcast.models import CONTENDERS, METHODS, lgbm, timesfm

FIRST_TARGET = date(2025, 1, 1)  # January-March 2025 only warms up the ranges
SCORED_FROM = date(2025, 4, 1)
CHOOSE_UNTIL = date(2026, 3, 31)  # the headline is chosen on April 2025 - March 2026 ...
CHECK_UNTIL = date(2026, 12, 26)  # ... and checked once on April - December 2026
COLUMNS = ("date", "state", "method", "mw", "low", "high")


def history_file(name: str) -> Path:
    return config.DATA / "history" / f"{name}.csv"


def save(name: str, frame: pd.DataFrame, method: str) -> None:
    rows = [
        {
            "date": day.date().isoformat(),
            "state": state,
            "method": method,
            **{c: f"{value:.1f}" for c, value in zip(("mw", "low", "high"), values, strict=True)},
        }
        for (day, state), values in zip(
            frame.index, frame[["mw", "low", "high"]].to_numpy(), strict=True
        )
    ]
    store.write_file(history_file(name), COLUMNS, rows)
    print(f"{len(rows)} lines saved to {history_file(name).name}", flush=True)


def load(name: str) -> pd.DataFrame:
    frame = pd.read_csv(history_file(name), parse_dates=["date"])
    return frame.set_index(["date", "state"])[["mw", "low", "high"]].rename_axis(["day", "place"])


def labels(connection: object, rows: pd.DataFrame) -> pd.DataFrame:
    """The official outcome of each row, and when it became known."""
    published = pd.read_sql_query("SELECT date, state, peak_mw, known_at FROM official", connection)
    published["date"] = pd.to_datetime(published["date"])
    found = published.set_index(["date", "state"]).reindex(
        pd.MultiIndex.from_arrays([rows["target"], rows["state"].astype(str)])
    )
    return found.set_index(rows.index)


def _one_block(job: tuple[pd.DataFrame, pd.DataFrame, list[pd.Timestamp], int]) -> pd.DataFrame:
    rows, outcome, targets, threads = job
    parts = []
    for target in targets:
        evening = (target - pd.Timedelta(days=1)).date()
        known = (outcome["known_at"] <= clock.stamp(clock.cutoff(evening))).to_numpy()
        train = known & (rows["target"] < target).to_numpy() & rows["tmax"].notna().to_numpy()
        model = lgbm.fit(rows[train], outcome.loc[train, "peak_mw"], threads=threads)
        parts.append(lgbm.predict(model, rows[(rows["target"] == target).to_numpy()]))
    return pd.concat(parts)


def run_lightgbm(first: date, last: date, workers: int = 4, threads: int = 2) -> pd.DataFrame:
    """Refit for every single evening, exactly like the live job."""
    connection = db.build()
    evenings = clock.days(config.FIRST_WEATHER_RUN, last - clock.DAY)
    rows = features.table(connection, evenings)
    outcome = labels(connection, rows)
    usable = rows.loc[rows["tmax"].notna(), "target"]
    targets = [t for t in pd.date_range(first, last) if t in set(usable)]
    blocks = [targets[i::workers] for i in range(workers)]
    with ProcessPoolExecutor(workers) as pool:
        parts = list(pool.map(_one_block, [(rows, outcome, b, threads) for b in blocks if b]))
    return pd.concat(parts).sort_index()


def run_timesfm(first: date, last: date) -> dict[str, pd.DataFrame]:
    connection = db.build()
    evenings = [d - clock.DAY for d in clock.days(first, last)]
    model = timesfm.load()
    return {
        name: timesfm.predict(connection, evenings, model, calendar=calendar)
        for name, calendar in (("timesfm_plain", False), ("timesfm_calendar", True))
    }


def average(one: pd.DataFrame, other: pd.DataFrame) -> pd.DataFrame:
    both = one.index.intersection(other.index)
    return (one.loc[both] + other.loc[both]) / 2


def compare(methods: dict[str, pd.Series], actual: pd.Series, days: Sequence[date]) -> pd.DataFrame:
    """Average miss in percent, per method and state, over the same days for every method."""
    span = pd.date_range(days[0], days[-1])
    index = pd.MultiIndex.from_product([span, features.STATES])
    table = pd.DataFrame({m: s.reindex(index) for m, s in methods.items()})
    truth = actual.reindex(index)
    table = table[truth.notna() & table.notna().all(axis=1)]
    miss = (table.div(truth[table.index], axis=0) - 1).abs() * 100
    out = miss.groupby(level=1).mean().T[features.STATES]
    out["All five"] = out.mean(axis=1)
    out.attrs["days"] = len(miss) // len(features.STATES)
    return out


def report() -> None:
    connection = db.build()
    actual = db.official(connection).stack()
    evenings = clock.days(FIRST_TARGET - clock.DAY, CHECK_UNTIL - clock.DAY)
    rows = features.table(connection, evenings)
    light = load("lightgbm")
    methods = {
        "last_week": rows["last_week"],
        "latest": rows["latest"],
        "calendar only": rows["expected"],
        "lightgbm": light["mw"],
    }
    for name in ("timesfm_plain", "timesfm_calendar"):
        if history_file(name).exists():
            frame = load(name)
            methods[name] = frame["mw"]
            methods[f"average with {name}"] = average(light, frame)["mw"]
    print({m: METHODS[m] for m in CONTENDERS})
    for title, span in (
        ("CHOOSING PERIOD", (SCORED_FROM, CHOOSE_UNTIL)),
        ("CHECKING PERIOD", (CHOOSE_UNTIL + timedelta(days=1), CHECK_UNTIL)),
    ):
        result = compare(methods, actual, span)
        print(f"\n{title} {span[0]} to {span[1]}: {result.attrs['days']} days, average miss in %")
        print(result.round(2).to_string())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["timesfm", "lightgbm", "report"])
    parser.add_argument("--first", type=date.fromisoformat, default=FIRST_TARGET)
    parser.add_argument("--last", type=date.fromisoformat, default=CHECK_UNTIL)
    args = parser.parse_args()
    if args.what == "timesfm":
        for name, frame in run_timesfm(args.first, args.last).items():
            save(name, frame, "timesfm")
    elif args.what == "lightgbm":
        save("lightgbm", run_lightgbm(args.first, args.last), "lightgbm")
    else:
        np.set_printoptions(suppress=True)
        report()


if __name__ == "__main__":
    main()
