"""Command line: peakcast <command>. Run `peakcast --help` for the list."""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import date
from pathlib import Path

import pandas as pd

import peakcast_page
from peakcast import backtest, clock, config, db, fetch, forecast, jobs, publish
from peakcast.models import METHODS


def _report(outcome: jobs.Outcome) -> int:
    """Print what happened, also on GitHub's job page, and hand any alarms to the workflow."""
    alarms = [" ".join(a.split()) for a in outcome.alarms]
    lines = [*outcome.said, *(f"ALARM: {a}" for a in alarms)]
    print("\n".join(lines))
    if page := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(page, "a", encoding="utf-8") as f:
            f.write("\n".join(f"- {line}" for line in lines) + "\n")
    if alarms and (output := os.environ.get("GITHUB_OUTPUT")):
        mark = uuid.uuid4().hex  # an unguessable end mark, because alarms can quote a website
        with open(output, "a", encoding="utf-8") as f:
            f.write("\n".join([f"alarm<<{mark}", *alarms, mark]) + "\n")
        return 0  # the workflow raises the alarm in its last step, after the page is updated
    return 1 if alarms else 0


def _laptop() -> int:
    """Runs unseen from the Windows task scheduler, so it keeps a log."""
    said, failed = [], 0
    for step in (jobs.send_report, jobs.start_evening):  # one failing must not stop the other
        try:
            said += step()
        except Exception as err:
            said.append(f"{step.__name__} failed: {type(err).__name__}: {err}")
            failed = 1
    log = config.BUILD / "laptop.log"
    log.parent.mkdir(exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.writelines(f"{clock.stamp(clock.now())} {line}\n" for line in said)
    print("\n".join(said))
    return failed


def _show(as_of: date) -> None:
    """Print the forecast that would have been made on an evening, beside what happened."""
    connection = db.build()
    recipe = forecast.Recipe.load()
    target = pd.Timestamp(as_of + clock.DAY)

    def replayed(*_: object, **__: object) -> forecast.Numbers:
        return backtest.load(f"timesfm_{recipe.timesfm}").loc[[target]]

    try:
        import timesfm  # noqa: F401

        document, _ = forecast.make(connection, as_of, recipe)
    except ImportError:
        print("TimesFM is not installed here, so its numbers come from the stored replay.\n")
        document, _ = forecast.make(connection, as_of, recipe, run_timesfm=replayed)
    official = db.official(connection)
    print(f"Evening of {as_of}, forecasting {document['target_date']} (peak in MW)\n")
    print(f"{'':16}" + "".join(f"{s:>16}" for s in config.STATES))
    for method, name in METHODS.items():
        cells = [document["states"][s]["methods"].get(method) for s in config.STATES]
        print(f"{name[:15]:16}" + "".join(f"{c['mw'] if c else '-':>16,}" for c in cells))
    head = [document["states"][s] for s in config.STATES]
    print(f"{'Likely range':16}" + "".join(f"{e['low']:>9,}-{e['high']:,}" for e in head))
    if target in official.index:
        actual = [official.at[target, s] for s in config.STATES]
        print(f"{'OFFICIAL':16}" + "".join(f"{a:>16,.0f}" for a in actual))
        miss = [100 * (e["mw"] / a - 1) for e, a in zip(head, actual, strict=True)]
        print(f"{'Headline miss':16}" + "".join(f"{m:>+15.1f}%" for m in miss))
    print("\n" + "\n".join(document["notes"]))


def main() -> int:
    parser = argparse.ArgumentParser(prog="peakcast", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch", help="get the newest report and today's weather run")
    build = commands.add_parser("build-db", help="write everything to one SQLite file")
    build.add_argument("--out", type=Path, default=config.BUILD / "peakcast.db")
    show = commands.add_parser("forecast", help="print a forecast; saves nothing")
    show.add_argument("--as-of", type=date.fromisoformat, default=None, metavar="YYYY-MM-DD")
    commands.add_parser("site", help="build the web page into _site/")
    commands.add_parser("check", help="fail if any published forecast was changed")
    commands.add_parser("midday", help="daily job: official figures, grading, page")
    evening = commands.add_parser("evening", help="daily job: publish tomorrow's forecast")
    evening.add_argument("--dry-run", action="store_true", help="do everything except saving")
    commands.add_parser("laptop", help="backup: send the report, start the evening run")
    args = parser.parse_args()

    if args.command == "fetch":
        today = clock.now().date()
        for changed, notes in (fetch.reports(today), fetch.weather_run(today)):
            print("\n".join([*(f"updated {p.name}" for p in changed), *notes]) or "nothing new")
    elif args.command == "build-db":
        db.build(args.out).close()
        print(f"written: {args.out}")
    elif args.command == "forecast":
        _show(args.as_of or clock.now().date())
    elif args.command == "site":
        print(f"written: {peakcast_page.build(db.build())}")
    elif args.command == "check":
        altered = publish.altered_forecasts()
        print("\n".join(altered) or "No published forecast has been changed.")
        return 1 if altered else 0
    elif args.command == "evening":
        return _report(jobs.evening(dry_run=args.dry_run))
    elif args.command == "midday":
        return _report(jobs.midday())
    elif args.command == "laptop":
        return _laptop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
