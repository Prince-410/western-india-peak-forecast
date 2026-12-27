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
    done = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=False)
    if done.returncode:
        raise GitHubError("no GitHub sign-in found (set GITHUB_TOKEN or run `gh auth login`)")
    return done.stdout.strip()


def request(method: str, path: str, **kwargs: Any) -> requests.Response:
    headers = {
        "Authorization": f"Bearer {_token()}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "peakcast",
    }
    return requests.request(method, API + path, headers=headers, timeout=60, **kwargs)


def branch_head() -> str:
    answer = request("GET", f"/repos/{config.REPO}/git/ref/heads/{config.BRANCH}")
    if not answer.ok:
        raise GitHubError(f"cannot read the branch: HTTP {answer.status_code}")
    return str(answer.json()["object"]["sha"])


def exists(path: str) -> bool:
    answer = request("GET", f"/repos/{config.REPO}/contents/{path}", params={"ref": config.BRANCH})
    if answer.status_code == 404:
        return False
    if not answer.ok:
        raise GitHubError(f"cannot check {path}: HTTP {answer.status_code}")
    return True


def commit(files: Mapping[str, bytes], message: str, attempts: int = 5) -> Commit:
    """Add or replace files on the main branch, all together or not at all."""
    additions = [
        {"path": path, "contents": base64.b64encode(content).decode()}
        for path, content in sorted(files.items())
    ]
    problem = ""
    for attempt in range(attempts):
        body = {
            "query": _COMMIT,
            "variables": {
                "input": {
                    "branch": {
                        "repositoryNameWithOwner": config.REPO,
                        "branchName": config.BRANCH,
                    },
                    "message": {"headline": message},
                    "expectedHeadOid": branch_head(),
                    "fileChanges": {"additions": additions},
                }
            },
        }
        try:
            answer = request("POST", "/graphql", json=body)
            result = answer.json()
        except (requests.RequestException, ValueError) as err:
            problem = f"{type(err).__name__}: {err}"
        else:
            if answer.ok and not result.get("errors"):
                made = result["data"]["createCommitOnBranch"]["commit"]
                return Commit(
                    made["oid"],
                    made["url"],
                    datetime.fromisoformat(made["committedDate"].replace("Z", "+00:00")),
                    bool((made.get("signature") or {}).get("isValid")),
                )
            problem = str(result.get("errors") or result)[:300]
        time.sleep(2 * 2**attempt)  # usually someone else pushed in between: read the head again
    raise GitHubError(f"commit failed after {attempts} attempts: {problem}")


def save_paths(message: str, paths: list[str]) -> Commit:
    files = {Path(p).as_posix(): (config.ROOT / p).read_bytes() for p in paths}
    return commit(files, message)


if __name__ == "__main__":  # python -m peakcast.github "message" file [file ...]
    done = save_paths(sys.argv[1], sys.argv[2:])
    print(f"saved {len(sys.argv) - 2} files at {done.saved_at.isoformat()}: {done.url}")
