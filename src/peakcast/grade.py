"""Compare what we said with what Grid-India reported."""

from __future__ import annotations

import sqlite3
from datetime import date

import pandas as pd

from peakcast import clock, config, publish, store
from peakcast.models import BENCHMARKS

SCORES = config.SCORES / "scores.csv"
COLUMNS = (
    "target_date", "status", "state", "method", "headline", "mw", "low", "high", "actual",
    "miss_mw", "miss_pct", "inside",
)  # fmt: skip


def graded(connection: sqlite3.Connection) -> pd.DataFrame:
    """Every published forecast whose official figure is out, one line per method."""
    return pd.read_sql_query(
        f"SELECT {', '.join(COLUMNS)} FROM scores ORDER BY target_date, state, method", connection
    )


def write(rows: pd.DataFrame) -> bool:
    """Save scores/scores.csv. True if it changed."""
    lines = [
        {
            **{c: str(row[c]) for c in ("target_date", "status", "state", "method")},
            "headline": "yes" if row["headline"] else "no",
            **{c: f"{row[c]:.0f}" for c in ("mw", "low", "high", "actual", "miss_mw")},
            "miss_pct": f"{row['miss_pct']:.2f}",
            "inside": "yes" if row["inside"] else "no",
        }
        for row in rows.to_dict("records")
    ]
    return store.write_file(SCORES, COLUMNS, lines)


def summary(rows: pd.DataFrame) -> pd.DataFrame:
    """Per state: days graded, average miss in percent (ours and both benchmarks), range held."""
    head = rows[rows["headline"] == 1].groupby("state")
    out = pd.DataFrame(
        {
            "days": head["target_date"].nunique(),
            "ours": head["miss_pct"].mean(),
            "inside": head["inside"].sum(),
        }
    )
    for method in BENCHMARKS:
        out[method] = rows[rows["method"] == method].groupby("state")["miss_pct"].mean()
    return out.reindex([s for s in config.STATES if s in out.index])


def missed_days(today: date, first: date = config.FIRST_OFFICIAL_DAY) -> list[str]:
    """Days, up to today, for which no forecast was public in time."""
    index = store.read_file(publish.INDEX) if publish.INDEX.exists() else []
    in_time = {row["target_date"] for row in index if row["on_time"] == "yes"}
    wanted = [d.isoformat() for d in clock.days(first, today)] if today >= first else []
    return [d for d in wanted if d not in in_time]
