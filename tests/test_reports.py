"""Reading Grid-India's reports, including the awkward days."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import pytest
from conftest import load_sample

from peakcast import clock, config, db
from peakcast.sources import grid_india, mirror


def test_every_layout_since_2024_is_read(sample: dict) -> None:
    report = grid_india.parse_rows(sample["rows"])
    assert report.day == date.fromisoformat(sample["title_day"])
    assert set(config.STATES) <= set(report.states)
    assert len(report.states) >= 34
    assert all(f.peak_mw > 0 for s, f in report.states.items() if s in config.STATES)


def test_the_record_belongs_to_15_october() -> None:
    record = grid_india.parse_rows(load_sample("2026-10-15")["rows"])
    next_day = grid_india.parse_rows(load_sample("2026-10-16")["rows"])
    assert record.states["Gujarat"].peak_mw == 29822
    assert next_day.states["Gujarat"].peak_mw == 29422


def test_a_report_with_a_missing_state_is_refused() -> None:
    rows = [r for r in load_sample("2026-10-15")["rows"] if "Goa" not in [str(c) for c in r]]
    with pytest.raises(grid_india.ReportError, match="Goa"):
        grid_india.parse_rows(rows)


def test_a_file_whose_title_and_contents_disagree_is_refused() -> None:
    report = grid_india.parse_rows(load_sample("2026-10-15")["rows"])
    file = grid_india.ReportFile(date(2026, 10, 14), 1, "x.xls", clock.now())
    with pytest.raises(grid_india.ReportError, match="titled"):
        grid_india.to_rows(file, b"", report, "grid-india")


def test_a_page_that_is_not_a_spreadsheet_is_refused() -> None:
    with pytest.raises(grid_india.ReportError):
        grid_india.parse(b"<html>Service unavailable</html>")


def test_31_october_is_found_although_it_is_filed_under_november() -> None:
    assert ("2026-27", "11") in grid_india.filing_months(date(2026, 10, 31), date(2026, 10, 31))


def test_the_financial_year_changes_on_1_april() -> None:
    assert grid_india.financial_year(date(2027, 3, 31)) == "2026-27"
    assert grid_india.financial_year(date(2027, 4, 1)) == "2027-28"
    folders = grid_india.filing_months(date(2027, 3, 31), date(2027, 3, 31))
    assert folders == [("2026-27", "03"), ("2027-28", "04")]


def test_listing_ignores_pdfs_and_sorts_by_upload_time() -> None:
    def line(number: int, title: str, path: str, uploaded: str) -> dict:
        return {"Id": number, "Title_": title, "FilePath": path, "CreatedOn": uploaded}

    files = grid_india.parse_listing(
        [
            line(48908, "15.10.26_NLDC_PSP", "files/b.xls", "16-10-2026 16:38"),
            line(48900, "15.10.26_NLDC_PSP", "files/a.xls", "16-10-2026 10:47"),
            line(48901, "15.10.26_NLDC_PSP", "files/a.pdf", "16-10-2026 10:47"),
        ]
    )
    assert [f.file_id for f in files] == [48900, 48908]
    assert files[0].uploaded_at == datetime(2026, 10, 16, 10, 47, tzinfo=clock.IST)


def test_known_answers_in_the_database(real) -> None:
    official = db.official(real)["Gujarat"]
    assert official["2026-10-15"] == 29822
    assert official["2026-10-16"] == 29422
    assert official["2026-10-31"] == 27291  # filed under November
    assert official["2026-03-31"] == 22704  # last day of the financial year
    assert official.loc["2024-01-01":"2026-12-26"].notna().all()
    assert official.max() == 29822


def test_two_files_for_one_day_are_graded_against_the_first(scratch) -> None:
    files = pd.read_sql_query(
        "SELECT file_id FROM peaks WHERE date='2026-10-15' AND state='Gujarat'", scratch
    )
    assert set(files["file_id"]) == {"48900", "48908"}
    scratch.execute("UPDATE peaks SET peak_mw = 1 WHERE file_id = '48908'")
    assert db.official(scratch).at[pd.Timestamp("2026-10-15"), "Gujarat"] == 29822


def test_the_late_report_of_17_june_2025_was_not_known_the_next_evening(real) -> None:
    known = real.execute(
        "SELECT MIN(known_at) FROM peaks WHERE date='2025-06-17' AND state='Gujarat'"
    ).fetchone()[0]
    assert known > clock.stamp(clock.cutoff(date(2025, 6, 18)))


def test_the_public_copy_never_claims_to_have_been_known_earlier() -> None:
    row = {"date": "2026-10-15", "state": "MP", "max_demand_met_mw": "15,000"}
    fetched = datetime(2026, 10, 17, 9, 0, tzinfo=clock.IST)
    history = mirror.rows_for([row], date(2026, 10, 1), date(2026, 10, 31))
    live = mirror.rows_for([row], date(2026, 10, 1), date(2026, 10, 31), fetched)
    assert history[0]["state"] == "Madhya Pradesh"
    assert history[0]["known_at"] == "2026-10-16T12:00+05:30"
    assert live[0]["known_at"] == "2026-10-17T09:00+05:30"
