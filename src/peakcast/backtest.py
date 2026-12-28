"""Replay past evenings: what would each method have said, using only what was known then?

    python -m peakcast.backtest timesfm      on GitHub's machines (the model is about 1 GB)
    python -m peakcast.backtest lightgbm     refits every evening, like the live job
    python -m peakcast.backtest report       compares all methods

Results go to data/history/. They also serve the live job, which needs recent misses to set its
ranges.
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from peakcast import clock, config, db, features, ranges, store
from peakcast.models import BENCHMARKS as BENCH
from peakcast.models import lgbm, timesfm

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


def _one_block(job: tuple[pd.DataFrame, pd.DataFrame, list[pd.Timestamp]]) -> pd.DataFrame:
    rows, outcome, targets = job
    parts = []
    for target in targets:
        evening = (target - pd.Timedelta(days=1)).date()
        known = (outcome["known_at"] <= clock.stamp(clock.cutoff(evening))).to_numpy()
        train = known & (rows["target"] < target).to_numpy() & rows["tmax"].notna().to_numpy()
        model = lgbm.fit(rows[train], outcome.loc[train, "peak_mw"], threads=1)
        parts.append(lgbm.predict(model, rows[(rows["target"] == target).to_numpy()]))
    return pd.concat(parts)


def run_lightgbm(first: date, last: date) -> pd.DataFrame:
    """Refit for every single evening, exactly like the live job."""
    workers = os.cpu_count() or 1
    connection = db.build()
    evenings = clock.days(config.FIRST_WEATHER_RUN, last - clock.DAY)
    rows = features.table(connection, evenings)
    outcome = labels(connection, rows)
    usable = rows.loc[rows["tmax"].notna(), "target"]
    targets = [t for t in pd.date_range(first, last) if t in set(usable)]
    blocks = [targets[i::workers] for i in range(workers)]
    with ProcessPoolExecutor(workers) as pool:
        parts = list(pool.map(_one_block, [(rows, outcome, b) for b in blocks if b]))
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


def with_ranges(raw: pd.DataFrame, outcome: pd.DataFrame, first: date, last: date) -> pd.DataFrame:
    """Final ranges for past days, set as the live job does: only from days graded by then."""
    parts = []
    for state in features.STATES:
        mine = raw.xs(state, level="place").join(outcome.xs(state, level="place"), how="inner")
        mine = mine.sort_index().rename(columns={"peak_mw": "actual"})
        for target in mine[pd.Timestamp(first) : pd.Timestamp(last)].index:
            evening = (target - pd.Timedelta(days=1)).date()
            before = mine[mine.index < target]
            before = before[before["known_at"] <= clock.stamp(clock.cutoff(evening))]
            mw, low, high = mine.loc[target, ["mw", "low", "high"]].astype(float)
            low, high = ranges.apply(mw, low, high, ranges.stretch(before))
            parts.append((target, state, mw, low, high, mine.at[target, "actual"]))
    out = pd.DataFrame(parts, columns=["day", "place", "mw", "low", "high", "actual"])
    out["miss_pct"] = 100 * (out["mw"] / out["actual"] - 1).abs()
    out["inside"] = out["actual"].between(out["low"], out["high"])
    out["width_pct"] = 100 * (out["high"] - out["low"]) / out["actual"]
    return out.dropna(subset=["actual"]).set_index(["day", "place"])


def replayed(rows: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The raw forecasts of every method for past days."""
    said = {
        name: pd.DataFrame({part: rows[name] for part in ("mw", "low", "high")})
        for name in ("last_week", "latest", "expected")
    }
    for name in ("lightgbm", "timesfm_plain", "timesfm_calendar"):
        if history_file(name).exists():
            said[name] = load(name)
    for name in ("timesfm_plain", "timesfm_calendar"):
        if name in said and "lightgbm" in said:
            said[f"average_{name.split('_')[1]}"] = average(said["lightgbm"], said[name])
    return said


def report(check: bool = False) -> None:
    """Compare the methods on the choosing period and, once that is settled, on the other one."""
    from peakcast.forecast import Recipe

    connection = db.build()
    rows = features.table(connection, clock.days(FIRST_TARGET - clock.DAY, CHECK_UNTIL - clock.DAY))
    said = replayed(rows)
    outcome = labels(connection, rows)[["peak_mw", "known_at"]]
    actual = outcome["peak_mw"]
    spans = {"CHOOSING": (SCORED_FROM, CHOOSE_UNTIL)}
    if check:
        spans["CHECKING"] = (CHOOSE_UNTIL + timedelta(days=1), CHECK_UNTIL)
    recipe = Recipe.load()
    kind = recipe.timesfm
    headline = {"average": f"average_{kind}", "timesfm": f"timesfm_{kind}"}.get(
        recipe.headline, recipe.headline
    )
    for title, (first, last) in spans.items():
        table = compare({name: frame["mw"] for name, frame in said.items()}, actual, (first, last))
        print(f"\n{title} PERIOD, {first} to {last}: {table.attrs['days']} days, average miss in %")
        print(table.round(2).to_string())
        if headline not in said:
            continue
        final = with_ranges(said[headline], outcome, first, last)
        by_state = final.groupby(level="place")[["inside", "width_pct"]].mean()
        by_state["inside"] *= 100
        print(f"\nRange of {headline}: days held and width, in %")
        print(by_state.loc[features.STATES].T.round(1).to_string())
        if title == "CHECKING":
            lines = [
                {
                    "state": state,
                    "ours": round(float(part["miss_pct"].mean()), 3),
                    "last_week": round(float(table.at["last_week", state]), 3),
                    "latest": round(float(table.at["latest", state]), 3),
                    "inside": int(part["inside"].sum()),
                    "days": len(part),
                }
                for state, part in final.groupby(level="place", sort=False)
            ]
            total = {k: round(float(np.mean([x[k] for x in lines])), 3) for k in ("ours", *BENCH)}
            total |= {k: sum(x[k] for x in lines) for k in ("inside", "days")}
            summary = {
                "first": first.isoformat(),
                "last": last.isoformat(),
                "days": table.attrs["days"],
                "headline": recipe.headline,
                "lines": [*lines, {"state": "All five", **total}],
            }
            target = history_file("summary").with_suffix(".json")
            target.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"\nsaved for the web page: {target.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["timesfm", "lightgbm", "report"])
    parser.add_argument("--first", type=date.fromisoformat, default=FIRST_TARGET)
    parser.add_argument("--last", type=date.fromisoformat, default=CHECK_UNTIL)
    parser.add_argument("--check", action="store_true", help="report the checking period too")
    args = parser.parse_args()
    if args.what == "timesfm":
        for name, frame in run_timesfm(args.first, args.last).items():
            save(name, frame, "timesfm")
    elif args.what == "lightgbm":
        save("lightgbm", run_lightgbm(args.first, args.last), "lightgbm")
    else:
        report(check=args.check)


if __name__ == "__main__":
    main()
