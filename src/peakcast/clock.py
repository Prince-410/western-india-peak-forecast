"""All dates and deadlines are in Indian Standard Time, wherever the code runs."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from peakcast import config

IST = ZoneInfo("Asia/Kolkata")
DAY = timedelta(days=1)


def now() -> datetime:
    return datetime.now(IST)


def cutoff(evening: date) -> datetime:
    """The moment after which nothing new may be used on that evening."""
    return datetime.combine(evening, config.CUTOFF, IST)


def deadline(target: date) -> datetime:
    """A forecast must be on GitHub before the day it describes begins."""
    return datetime.combine(target, time(0), IST)


def stamp(moment: datetime) -> str:
    """One sortable text form for every timestamp we store, e.g. 2026-10-16T11:40+05:30."""
    return moment.astimezone(IST).isoformat(timespec="minutes")


def days(first: date, last: date) -> list[date]:
    return [first + timedelta(i) for i in range((last - first).days + 1)]
