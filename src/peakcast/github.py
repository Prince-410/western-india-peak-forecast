"""Save files to GitHub in a commit that GitHub itself signs and dates.

A normal git commit carries whatever date the author's computer claims. The createCommitOnBranch
API takes no author and no date: GitHub fills both in and signs the result. That is what lets
anyone confirm a forecast was public before the day it describes.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from peakcast import config

API = "https://api.github.com"
_COMMIT = """
mutation ($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) {
    commit { oid url committedDate signature { isValid } }
  }
}
"""


class GitHubError(Exception):
    pass


@dataclass(frozen=True)
class Commit:
    oid: str
    url: str
    saved_at: datetime  # GitHub's own clock
    verified: bool


def _token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    quiet = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console window flashing up on Windows
    done = subprocess.run(
        ["gh", "auth", "token"], capture_output=True, text=True, creationflags=quiet
    )
    if done.returncode:
        raise GitHubError("no GitHub sign-in found (set GITHUB_TOKEN or run `gh auth login`)")
    return done.stdout.strip()


def _moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def request(
    method: str, path: str, accept: str = "application/vnd.github+json", **kwargs: Any
) -> requests.Response:
    headers = {"Authorization": f"Bearer {_token()}", "Accept": accept}
    return requests.request(method, API + path, headers=headers, timeout=60, **kwargs)


def branch_head() -> str:
    answer = request("GET", f"/repos/{config.REPO}/git/ref/heads/{config.BRANCH}")
    if not answer.ok:
        raise GitHubError(f"cannot read the branch: HTTP {answer.status_code}")
    return str(answer.json()["object"]["sha"])


def read(path: str) -> bytes | None:
    """A file as it now stands on the main branch, or None if there is no such file."""
    answer = request(
        "GET",
        f"/repos/{config.REPO}/contents/{path}",
        params={"ref": config.BRANCH},
        accept="application/vnd.github.raw+json",
    )
    if answer.status_code == 404:
        return None
    if not answer.ok:
        raise GitHubError(f"cannot read {path}: HTTP {answer.status_code}")
    return answer.content


def exists(path: str) -> bool:
    return read(path) is not None


def first_commit(path: str) -> Commit | None:
    """The commit that first saved a file, as GitHub recorded it."""
    answer = request(
        "GET",
        f"/repos/{config.REPO}/commits",
        params={"path": path, "sha": config.BRANCH, "per_page": "100"},
    )
    if not answer.ok:
        raise GitHubError(f"cannot look up {path}: HTTP {answer.status_code}")
    if not (found := answer.json()):
        return None
    first = found[-1]  # newest comes first
    return Commit(
        first["sha"],
        first["html_url"],
        _moment(first["commit"]["committer"]["date"]),
        bool(first["commit"]["verification"]["verified"]),
    )


def start(workflow: str, **inputs: str) -> None:
    """Start a run of a workflow on GitHub's machines."""
    answer = request(
        "POST",
        f"/repos/{config.REPO}/actions/workflows/{workflow}/dispatches",
        json={"ref": config.BRANCH, "inputs": inputs},
    )
    if not answer.ok:
        raise GitHubError(f"cannot start {workflow}: HTTP {answer.status_code}")


def in_line(workflow: str) -> bool:
    """Is a run of this workflow waiting or at work? Dry runs do not count."""
    answer = request(
        "GET", f"/repos/{config.REPO}/actions/workflows/{workflow}/runs", params={"per_page": "50"}
    )
    if not answer.ok:
        raise GitHubError(f"cannot list the runs of {workflow}: HTTP {answer.status_code}")
    runs = answer.json()["workflow_runs"]
    return any(r["status"] != "completed" and r["display_title"] != "dry run" for r in runs)


def commit(files: Mapping[str, bytes], message: str, attempts: int = 5) -> Commit:
    """Add or replace files on the main branch, all together or not at all."""
    additions = [
        {"path": path, "contents": base64.b64encode(content).decode()}
        for path, content in sorted(files.items())
    ]
    change = {
        "branch": {"repositoryNameWithOwner": config.REPO, "branchName": config.BRANCH},
        "message": {"headline": message},
        "fileChanges": {"additions": additions},
    }
    problem = ""
    for attempt in range(attempts):
        if attempt:
            time.sleep(2 * 2**attempt)
        try:
            # GitHub refuses the commit if someone else has pushed since we read the head, in which
            # case we read it again. Any other hiccup is worth another try too.
            variables = {"input": {**change, "expectedHeadOid": branch_head()}}
            answer = request("POST", "/graphql", json={"query": _COMMIT, "variables": variables})
            result = answer.json()
            if answer.ok and not result.get("errors"):
                made = result["data"]["createCommitOnBranch"]["commit"]
                return Commit(
                    made["oid"],
                    made["url"],
                    _moment(made["committedDate"]),
                    bool((made.get("signature") or {}).get("isValid")),
                )
            problem = str(result.get("errors") or result)[:300]
        except (requests.RequestException, GitHubError, ValueError) as err:
            problem = f"{type(err).__name__}: {err}"
    raise GitHubError(f"commit failed after {attempts} attempts: {problem}")


def save_paths(message: str, paths: list[str]) -> Commit:
    files = {Path(p).as_posix(): (config.ROOT / p).read_bytes() for p in paths}
    return commit(files, message)


if __name__ == "__main__":  # python -m peakcast.github "message" file [file ...]
    done = save_paths(sys.argv[1], sys.argv[2:])
    print(f"saved {len(sys.argv) - 2} files at {done.saved_at.isoformat()}: {done.url}")
