"""Rules for the public record: on time, once, and never changed afterwards."""

from __future__ import annotations

import subprocess
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from peakcast import clock, config, forecast, github, store

INDEX = config.FORECASTS / "index.csv"
INDEX_COLUMNS = ("target_date", "saved_at", "on_time", "signed_by_github", "commit")


class Refused(Exception):
    """This forecast may not be published."""


def check_window(target: date, now: datetime) -> None:
    """Forecasts are saved between the 19:30 cut-off and midnight, on the evening before."""
    if now >= clock.deadline(target):
        raise Refused(f"too late: {target} has already begun")
    if now < clock.cutoff(target - clock.DAY):
        raise Refused(f"too early: the data cut-off for {target} is 19:30 the evening before")


def as_files(paths: Iterable[Path], root: Path | None = None) -> dict[str, bytes]:
    """Paths on disk, turned into repository paths and contents."""
    root = root or config.ROOT
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in paths}


def save_forecast(document: Mapping[str, Any], inputs: Iterable[Path]) -> github.Commit:
    """One commit with the forecast and every input that arrived with it."""
    target = date.fromisoformat(document["target_date"])
    path = forecast.file_for(target)
    if github.exists(path):
        raise Refused(f"the forecast for {target} is already public and cannot be replaced")
    content = forecast.to_json(dict(document))
    check_window(target, clock.now())
    saved = github.commit({path: content, **as_files(inputs)}, f"Forecast for {target}")
    (config.ROOT / path).parent.mkdir(parents=True, exist_ok=True)
    (config.ROOT / path).write_bytes(content)
    return saved


def refresh_index(just_saved: Mapping[date, github.Commit] | None = None) -> bool:
    """List every forecast with the time and signature GitHub recorded. True if it changed."""
    known = {r["target_date"]: r for r in store.read_file(INDEX)} if INDEX.exists() else {}
    for file in sorted(config.FORECASTS.glob("*/*.json")):
        target = date.fromisoformat(file.stem)
        if file.stem in known:
            continue
        saved = (just_saved or {}).get(target) or github.first_commit(forecast.file_for(target))
        if saved is None:
            continue  # exists only on this computer
        known[file.stem] = {
            "target_date": file.stem,
            "saved_at": saved.saved_at.astimezone(clock.IST).isoformat(timespec="seconds"),
            "on_time": "yes" if saved.saved_at < clock.deadline(target) else "no",
            "signed_by_github": "yes" if saved.verified else "no",
            "commit": saved.oid,
        }
    return store.write_file(INDEX, INDEX_COLUMNS, [known[k] for k in sorted(known)])


def altered_forecasts() -> list[str]:
    """Forecast files that were edited, renamed or deleted after they were first saved."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=config.ROOT, capture_output=True, text=True, check=True
        ).stdout

    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise RuntimeError("the full git history is needed for this check")
    changes = git(
        "log", "--diff-filter=MDRT", "--format=", "--name-only", "--", "forecasts/*/*.json"
    )
    return sorted({line for line in changes.splitlines() if line})
