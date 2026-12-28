"""Saving to GitHub: keep trying, and take the time and signature from GitHub, not from us."""

from __future__ import annotations

import json

import pytest
import requests

from peakcast import github

MADE = {
    "data": {
        "createCommitOnBranch": {
            "commit": {
                "oid": "abc",
                "url": "https://example.org",
                "committedDate": "2027-01-10T14:12:05Z",
                "signature": {"isValid": True},
            }
        }
    }
}


def answer(status: int, body: object) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


@pytest.fixture
def script(monkeypatch):
    """Play back a list of answers, and remember what was asked."""
    monkeypatch.setattr(github.time, "sleep", lambda seconds: None)
    asked: list[tuple[str, dict]] = []

    def play(*steps: object) -> list[tuple[str, dict]]:
        left = list(steps)

        def request(method: str, path: str, **kwargs):
            asked.append((path, kwargs))
            step = left.pop(0)
            if isinstance(step, Exception):
                raise step
            return step

        monkeypatch.setattr(github, "request", request)
        return asked

    return play


def head(sha: str) -> requests.Response:
    return answer(200, {"object": {"sha": sha}})


def test_the_time_and_signature_come_from_github(script) -> None:
    asked = script(head("one"), answer(200, MADE))
    saved = github.commit({"a.txt": b"hello"}, "message")
    assert saved.saved_at.isoformat() == "2027-01-10T14:12:05+00:00" and saved.verified
    sent = asked[1][1]["json"]["variables"]["input"]
    assert sent["fileChanges"]["additions"] == [{"path": "a.txt", "contents": "aGVsbG8="}]
    assert not {"date", "author", "committedDate"} & set(sent)  # we cannot even try to set them


def test_it_tries_again_after_a_hiccup_or_a_push_by_someone_else(script) -> None:
    asked = script(
        requests.ConnectionError("network down"),
        answer(502, {}),
        head("old"),
        answer(200, {"errors": [{"message": "Expected branch to point to old"}]}),
        head("new"),
        answer(200, MADE),
    )
    assert github.commit({"a.txt": b""}, "message").oid == "abc"
    assert asked[-1][1]["json"]["variables"]["input"]["expectedHeadOid"] == "new"


def test_it_says_so_when_nothing_works(script) -> None:
    script(*[requests.ConnectionError("network down")] * 5)
    with pytest.raises(github.GitHubError, match="after 5 attempts"):
        github.commit({"a.txt": b""}, "message")


@pytest.mark.parametrize(
    ("status", "title", "counts"),
    [
        ("waiting", "held overnight", True),
        ("in_progress", "evening", True),
        ("completed", "evening", False),
        ("in_progress", "dry run", False),
    ],
)
def test_which_runs_count_as_in_line(script, status: str, title: str, counts: bool) -> None:
    script(answer(200, {"workflow_runs": [{"status": status, "display_title": title}]}))
    assert github.in_line("evening.yml") is counts


def test_a_run_that_cannot_be_started_is_an_error(script) -> None:
    script(answer(403, {}))
    with pytest.raises(github.GitHubError, match="403"):
        github.start("evening.yml", dry_run="false")
