"""Which evening run makes the forecast? The shell scripts run for real, with a stand-in clock, a
stand-in GitHub, and no actual sleeping."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / ".github" / "scripts"
pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("jq"), reason="needs a Linux shell with jq"
)

STAND_INS = {
    "date": """if [ "$1" = -d ]; then exec /usr/bin/date -d "$DAY $2" "$3"; fi
exec /usr/bin/date -d "$DAY $TIME" "$1" """,
    "sleep": 'echo "slept $1 seconds"',
    "gh": """printf '%s\\n' "$*" >> "$ASKED"
case "$1 $2" in
  "run list") json=$RUNS ;;
  "issue list") json=$ISSUES ;;
  "issue view") json=$ISSUE ;;
  *) exit 0 ;;
esac
while [ "$1" != --jq ]; do shift; done
jq -r "$2" <<< "$json" """,
}


@pytest.fixture
def run(tmp_path: Path):
    """run(script, time, ...) gives what it printed, what it decided and what it asked GitHub."""
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in STAND_INS.items():
        (tools / name).write_text(f"#!/bin/bash\n{body}\n")
        (tools / name).chmod(0o755)
    asked = tmp_path / "asked"

    def go(script: str, time: str = "12:00", runs=(), issues=(), issue=None, **more: str):
        output = tmp_path / "output"
        output.write_text("")
        asked.write_text("")
        env = {
            **os.environ,
            "PATH": f"{tools}:{os.environ['PATH']}",
            "DAY": "2027-01-12",
            "TIME": time,
            "RUNS": json.dumps(list(runs)),
            "ISSUES": json.dumps(list(issues)),
            "ISSUE": json.dumps(issue or {}),
            "ASKED": str(asked),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_RUN_ID": "500",
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_WORKFLOW": "evening",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "someone/project",
            "GITHUB_REPOSITORY_OWNER": "someone",
            **more,
        }
        done = subprocess.run(
            ["bash", str(SCRIPTS / script)], env=env, cwd=tmp_path, capture_output=True, text=True
        )
        assert done.returncode == 0, done.stderr
        return done.stdout, output.read_text().strip(), asked.read_text()

    return go


def a_run(number: int, status: str = "in_progress", title: str = "evening") -> dict:
    return {"databaseId": number, "status": status, "displayTitle": title}


def test_an_early_run_waits_for_the_cutoff(run) -> None:
    said, answer, _ = run("take_turn.sh", "15:07")
    assert "slept 15840 seconds" in said  # 15:07 to 19:31
    assert answer == "go=true"


@pytest.mark.parametrize("time", ["00:07", "09:07", "13:59"])
def test_a_run_before_two_does_nothing(run, time: str) -> None:
    said, answer, _ = run("take_turn.sh", time)
    assert answer == "go=false" and "slept" not in said


@pytest.mark.parametrize("time", ["19:30", "20:08", "23:07"])
def test_a_run_after_the_cutoff_goes_at_once(run, time: str) -> None:
    said, answer, _ = run("take_turn.sh", time, runs=[a_run(400)])
    assert answer == "go=true" and "slept" not in said


@pytest.mark.parametrize(
    ("other", "waits"),
    [
        (a_run(400), False),
        (a_run(400, "waiting", "held overnight"), False),
        (a_run(400, "completed"), True),  # over and done with
        (a_run(400, title="dry run"), True),  # publishes nothing
        (a_run(600), True),  # younger, so it will leave the job to this one
    ],
)
def test_only_one_early_run_waits(run, other: dict, waits: bool) -> None:
    _, answer, _ = run("take_turn.sh", "16:07", runs=[a_run(500), other])
    assert answer == ("go=true" if waits else "go=false")


def test_a_dry_run_never_waits(run) -> None:
    said, answer, _ = run("take_turn.sh", "09:00", DRY_RUN="true")
    assert answer == "go=true" and "slept" not in said


def test_one_midday_and_one_evening_run_are_put_in_line_for_tomorrow(run) -> None:
    own = a_run(500, title="held overnight")  # a held run lines up its own successor
    _, _, asked = run("line_up.sh", "19:35", runs=[own, a_run(400), a_run(300, "completed")])
    assert "workflow run midday.yml -f overnight=true" in asked
    assert "workflow run evening.yml -f dry_run=false -f overnight=true" in asked
    _, _, asked = run("line_up.sh", "20:10", runs=[a_run(501, "waiting", "held overnight")])
    assert "workflow run" not in asked


def test_midday_works_only_while_something_is_missing(run, tmp_path: Path) -> None:
    assert run("anything_due.sh", "12:07")[1] == "due=true"  # not even the files exist
    known = "2027-01-12T10:01+05:30"
    for folder, line in (
        ("reports", f"2027-01-11,50400,files/x.xls,{known},{known},f0,grid-sentinel copy"),
        ("weather", "2027-01-12,Goa,2027-01-12,0,30,25,20,20,60,10,20,0,8,ecmwf_ifs 00z"),
    ):
        (tmp_path / "data" / folder).mkdir(parents=True)
        (tmp_path / "data" / folder / "2027-01.csv").write_text(f"header\n{line}\n")
    assert run("anything_due.sh", "12:07")[1] == "due=true"  # the public copy is not the report
    reports = tmp_path / "data" / "reports" / "2027-01.csv"
    reports.write_text(reports.read_text().replace("grid-sentinel copy", "grid-india"))
    assert run("anything_due.sh", "12:07")[1] == "due=false"
    by_hand = {"GITHUB_EVENT_NAME": "workflow_dispatch"}
    assert run("anything_due.sh", "12:07", **by_hand)[1] == "due=true"
    assert run("anything_due.sh", "13:33", **by_hand, HELD="true")[1] == "due=false"
    reports.unlink()
    assert run("anything_due.sh", "08:40")[1] == "due=false"  # reports never come this early
    assert run("anything_due.sh", "19:33")[1] == "due=false"  # the evening run is at work


def test_an_alarm_is_reported_once(run) -> None:
    first, second = "No forecast for 2027-01-12 was published in time", "The run stopped"
    _, _, asked = run("raise_alarm.sh", ALARM=first)
    assert "issue create --title Needs a look: 12 January 2027" in asked
    assert f"    {first}" in asked and "--assignee someone" in asked
    known = {
        "issues": [{"number": 7, "title": "Needs a look: 12 January 2027"}],
        "issue": {"body": f"The midday job says:\n\n    {first}\n", "comments": []},
    }
    said, _, asked = run("raise_alarm.sh", ALARM=first, **known)
    assert "Already reported" in said and "issue create" not in asked
    _, _, asked = run("raise_alarm.sh", ALARM=f"{first}\n{second}", **known)
    comment = asked[asked.index("issue comment 7") :]
    assert second in comment and first not in comment
