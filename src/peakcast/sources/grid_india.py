"""Grid-India's daily Power Supply Position (PSP) report: find it, fetch it, read it.

Each morning's Excel file covers the previous day. Its section C lists every state's
"Max. Demand Met during the day (MW)", which is the figure we forecast.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol

import requests
import xlrd

from peakcast import clock, config

LIST_URL = "https://webapi.grid-india.in/api/v1/file"
FILE_URL = "https://webcdn.grid-india.in/"
USER_AGENT = "Mozilla/5.0 (compatible; peakcast)"

# Grid-India's short labels for places that have a longer everyday name.
FULL_NAMES = {
    "MP": "Madhya Pradesh",
    "UP": "Uttar Pradesh",
    "HP": "Himachal Pradesh",
    "J&K(UT) & Ladakh(UT)": "Jammu & Kashmir and Ladakh",
}


class ReportError(Exception):
    """A report that cannot be trusted. It is never stored half-read."""


@dataclass(frozen=True)
class ReportFile:
    day: date  # the day the figures describe, not the day of publication
    file_id: int
    path: str
    uploaded_at: datetime


@dataclass(frozen=True)
class Figures:
    peak_mw: float
    shortage_mw: float | None
    energy_mu: float | None


@dataclass(frozen=True)
class Report:
    day: date
    states: dict[str, Figures]


class Client(Protocol):
    source: str

    def list_month(self, year: str, month: str) -> list[dict[str, Any]]: ...

    def fetch(self, path: str) -> bytes: ...


def _retry(call: Any, attempts: int = 3) -> requests.Response:
    for attempt in range(attempts):
        try:
            response: requests.Response = call()
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt == attempts - 1:
                raise
            time.sleep(2 * 3**attempt)
    raise AssertionError("unreachable")


class DirectClient:
    """Talks to Grid-India itself. Works only from an Indian internet connection."""

    source = "grid-india"

    def __init__(self) -> None:
        self.http = requests.Session()
        self.http.headers["User-Agent"] = USER_AGENT

    def list_month(self, year: str, month: str) -> list[dict[str, Any]]:
        body = {
            "_source": "GRDW",
            "_type": "DAILY_PSP_REPORT",
            "_fileDate": year,
            "_month": month,
        }
        return (
            _retry(lambda: self.http.post(LIST_URL, json=body, timeout=30)).json()["retData"] or []
        )

    def fetch(self, path: str) -> bytes:
        return _retry(lambda: self.http.get(FILE_URL + path, timeout=45)).content


class RelayClient:
    """Talks to our relay in Mumbai (see relay/api/psp.js). Works from anywhere."""

    source = "grid-india"

    def __init__(self, url: str, key: str) -> None:
        self.url = url.rstrip("/") + "/api/psp"
        self.http = requests.Session()
        self.http.headers.update({"User-Agent": USER_AGENT, "x-relay-key": key})

    def _get(self, **params: str) -> requests.Response:
        return _retry(lambda: self.http.get(self.url, params=params, timeout=45))

    def list_month(self, year: str, month: str) -> list[dict[str, Any]]:
        return self._get(action="list", fy=year, month=month).json()["retData"] or []

    def fetch(self, path: str) -> bytes:
        return self._get(action="file", path=path).content


def default_client() -> Client:
    url, key = os.environ.get("RELAY_URL"), os.environ.get("RELAY_KEY")
    return RelayClient(url, key) if url and key else DirectClient()


def financial_year(day: date) -> str:
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def filing_months(first: date, last: date) -> list[tuple[str, str]]:
    """The listing folders that can hold reports for these days.

    A report is sometimes filed under the month it was uploaded in (31 October 2026 sits in
    November), so the month after the last day is always searched too.
    """
    months = []
    for day in clock.days(first, last + timedelta(days=1)):
        folder = (financial_year(day), f"{day.month:02d}")
        if folder not in months:
            months.append(folder)
    return months


def parse_listing(rows: Iterable[dict[str, Any]]) -> list[ReportFile]:
    """The Excel reports in a listing, oldest upload first."""
    found = {}
    for row in rows:
        path = str(row.get("FilePath") or "")
        title = re.match(r"\s*(\d\d)\.(\d\d)\.(\d\d)", str(row.get("Title_") or ""))
        if not title or not path.lower().endswith(".xls"):
            continue
        dd, mm, yy = (int(g) for g in title.groups())
        uploaded = datetime.strptime(str(row["CreatedOn"]), "%d-%m-%Y %H:%M")
        found[int(row["Id"])] = ReportFile(
            date(2000 + yy, mm, dd), int(row["Id"]), path, uploaded.replace(tzinfo=clock.IST)
        )
    return sorted(found.values(), key=lambda f: (f.day, f.uploaded_at, f.file_id))


def list_reports(client: Client, first: date, last: date) -> list[ReportFile]:
    rows = [r for folder in filing_months(first, last) for r in client.list_month(*folder)]
    return [f for f in parse_listing(rows) if first <= f.day <= last]


def known_at(file: ReportFile) -> datetime:
    """When the public could first read this report."""
    if file.day >= config.UPLOAD_TIMES_RELIABLE_FROM:
        return file.uploaded_at
    return datetime.combine(file.day + clock.DAY, config.ASSUMED_PUBLICATION, clock.IST)


def _text(cell: Any) -> str:
    return re.sub(r"\s+", " ", str(cell).replace("�", " ")).strip()


def _number(cell: Any) -> float | None:
    try:
        return float(str(cell).replace(",", "").strip())
    except ValueError:
        return None


def _reporting_date(cell: Any) -> date | None:
    if isinstance(cell, float) and cell > 40_000:  # an Excel date stored as a number
        return date(1899, 12, 30) + timedelta(days=int(cell))
    for form in ("%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(_text(cell), form).date()
        except ValueError:
            continue
    return None


def read_rows(content: bytes) -> list[list[Any]]:
    try:
        book = xlrd.open_workbook(file_contents=content, logfile=io.StringIO())
    except (xlrd.XLRDError, ValueError, IndexError) as err:
        raise ReportError(f"not a readable Excel file: {err}") from err
    sheet = book.sheet_by_index(0)
    return [sheet.row_values(r) for r in range(sheet.nrows)]


def parse_rows(rows: list[list[Any]]) -> Report:
    """Find figures by the labels around them, never by fixed row numbers."""
    day = None
    for row in rows[:12]:
        labels = [_text(c) for c in row]
        at = next((i for i, c in enumerate(labels) if c.startswith("Date of Reporting")), None)
        if at is not None:
            day = next((d for c in row[at + 1 :] if (d := _reporting_date(c))), None)
            break
    if day is None:
        raise ReportError("no 'Date of Reporting' found")

    texts = [[_text(c) for c in row] for row in rows]
    start = next((i for i, t in enumerate(texts) if t and t[0].startswith("C. Power Supply")), None)
    if start is None:
        raise ReportError("no 'C. Power Supply Position in States' section")
    column: dict[str, int] = {}
    states: dict[str, Figures] = {}
    for row, labels in zip(rows[start + 1 :], texts[start + 1 :], strict=True):
        if labels and re.match(r"D\. ", labels[0]):
            break
        if "peak" not in column:
            for i, label in enumerate(labels):
                squeezed = label.replace(" ", "").lower()
                if squeezed.startswith("max.demand"):
                    column["peak"] = i
                elif squeezed.startswith("shortage"):
                    column["shortage"] = i
                elif squeezed == "energymet":
                    column["energy"] = i
            continue
        name = labels[column["peak"] - 1]
        peak = _number(row[column["peak"]])
        if name and name != "States" and peak is not None:
            states[FULL_NAMES.get(name, name)] = Figures(
                peak, _number(row[column["shortage"]]), _number(row[column["energy"]])
            )
    missing = [s for s in config.STATES if s not in states]
    if missing or set(column) != {"peak", "shortage", "energy"}:
        raise ReportError(f"section C is incomplete (missing: {missing or 'column headings'})")
    if any(states[s].peak_mw <= 0 for s in config.STATES):
        raise ReportError("a state's peak is zero or negative")
    return Report(day - clock.DAY, states)


def parse(content: bytes) -> Report:
    return parse_rows(read_rows(content))


def _plain(value: float | None) -> str:
    return "" if value is None else f"{value:.10g}"


def to_rows(
    file: ReportFile, content: bytes, report: Report, source: str
) -> tuple[dict[str, str], list[dict[str, str]]]:
    """One line for the reports table and one per state for the peaks table."""
    if report.day != file.day:
        raise ReportError(f"file is titled {file.day} but its contents describe {report.day}")
    known = clock.stamp(known_at(file))
    common = {"date": file.day.isoformat(), "file_id": str(file.file_id), "known_at": known}
    listing = {
        **common,
        "path": file.path,
        "uploaded_at": clock.stamp(file.uploaded_at),
        "sha256": hashlib.sha256(content).hexdigest(),
        "source": source,
    }
    peaks = [
        {
            **common,
            "state": state,
            "peak_mw": _plain(f.peak_mw),
            "shortage_mw": _plain(f.shortage_mw),
            "energy_mu": _plain(f.energy_mu),
            "source": source,
        }
        for state, f in report.states.items()
    ]
    return listing, peaks
