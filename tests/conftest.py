"""Shared test data. The database is built once, from the real data kept in the repository."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from peakcast import clock, config, db, github

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def real() -> sqlite3.Connection:
    """Everything we know. Read only: tests that change data work on `scratch`."""
    return db.build()


@pytest.fixture
def scratch(real: sqlite3.Connection) -> sqlite3.Connection:
    copy = sqlite3.connect(":memory:")
    real.backup(copy)
    return copy


@pytest.fixture(params=["2024-01-15", "2025-04-10", "2026-10-15", "2026-10-16"])
def sample(request: pytest.FixtureRequest) -> dict:
    return load_sample(request.param)


def load_sample(day: str) -> dict:
    return json.loads((FIXTURES / f"report_{day}.json").read_text(encoding="utf-8"))


class FakeGitHub:
    """Remembers what was saved, in order, and at what time."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.commits: list[tuple[str, dict[str, bytes]]] = []
        self.started: list[tuple[str, dict[str, str]]] = []
        self.waiting = False

    def start(self, workflow: str, **inputs: str) -> None:
        self.started.append((workflow, inputs))

    def in_line(self, workflow: str) -> bool:
        return self.waiting

    def commit(self, files: dict[str, bytes], message: str) -> github.Commit:
        self.commits.append((message, dict(files)))
        self.files.update(files)
        return github.Commit(f"{len(self.commits):040d}", "https://example.org", clock.now(), True)

    def read(self, path: str) -> bytes | None:
        return self.files.get(path)

    def exists(self, path: str) -> bool:
        return path in self.files

    def first_commit(self, path: str) -> github.Commit | None:
        for n, (_, files) in enumerate(self.commits, 1):
            if path in files:
                return github.Commit(f"{n:040d}", "https://example.org", clock.now(), True)
        return None


@pytest.fixture
def fake_github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()
    for name in ("commit", "read", "exists", "first_commit", "start", "in_line"):
        monkeypatch.setattr(github, name, getattr(fake, name))
    return fake


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch):
    """Set the clock: at("2026-10-14 19:45")."""

    def set_clock(text: str) -> datetime:
        moment = datetime.fromisoformat(text).replace(tzinfo=clock.IST)
        monkeypatch.setattr(clock, "now", lambda: moment)
        return moment

    return set_clock


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty project folder that the code believes is the real one."""
    import peakcast_page
    from peakcast import grade, publish

    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "FORECASTS", tmp_path / "forecasts")
    monkeypatch.setattr(publish, "INDEX", tmp_path / "forecasts" / "index.csv")
    monkeypatch.setattr(grade, "SCORES", tmp_path / "scores" / "scores.csv")
    monkeypatch.setattr(peakcast_page, "OUT", tmp_path / "_site")
    return tmp_path
