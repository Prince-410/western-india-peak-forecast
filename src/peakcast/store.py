"""Tables kept in git as small monthly CSV files.

Values are written once as text and never reformatted, so a day's update adds lines instead of
rewriting history. The SQLite database (db.py) is rebuilt from these files.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from pathlib import Path

from peakcast import config

Row = Mapping[str, str]

COLUMNS: dict[str, tuple[str, ...]] = {
    "reports": ("date", "file_id", "path", "uploaded_at", "known_at", "sha256", "source"),
    "peaks": (
        "date", "state", "peak_mw", "shortage_mw", "energy_mu", "file_id", "known_at", "source",
    ),
    "weather": (
        "run_date", "city", "date", "lead", "tmax", "tmean", "tmin", "dew", "rh", "cloud",
        "sun", "rain", "wind", "source",
    ),
}  # fmt: skip
KEYS: dict[str, tuple[str, ...]] = {
    "reports": ("date", "file_id"),
    "peaks": ("date", "state", "file_id"),
    "weather": ("run_date", "city", "lead"),
}


def folder(table: str, root: Path | None = None) -> Path:
    return (root or config.DATA) / table


def read_file(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read(table: str, root: Path | None = None) -> list[dict[str, str]]:
    return [row for path in sorted(folder(table, root).glob("*.csv")) for row in read_file(path)]


def write_file(path: Path, columns: Iterable[str], rows: Iterable[Row]) -> bool:
    """Write a table. Returns True if the content changed."""
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = text.getvalue().encode()
    if path.exists() and path.read_bytes() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_bytes(content)
    partial.replace(path)  # a crash mid-write can never leave half a file behind
    return True


def add(table: str, rows: Iterable[Row], root: Path | None = None) -> list[Path]:
    """Insert or replace rows by key. Returns the monthly files that actually changed."""
    keys, columns = KEYS[table], COLUMNS[table]
    by_month: dict[str, dict[tuple[str, ...], Row]] = {}
    for row in rows:
        clean = {c: str(row.get(c, "")) for c in columns}
        by_month.setdefault(clean[keys[0]][:7], {})[tuple(clean[k] for k in keys)] = clean
    changed = []
    for month, new in sorted(by_month.items()):
        path = folder(table, root) / f"{month}.csv"
        old = {tuple(r[k] for k in keys): r for r in read_file(path)} if path.exists() else {}
        merged = {**old, **new}
        if merged != old and write_file(path, columns, [merged[k] for k in sorted(merged)]):
            changed.append(path)
    return changed
