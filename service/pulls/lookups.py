"""The few read-only questions about git and the pull request that a review may ask. Each is a fixed command; the agent only fills in checked values."""
import re, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import localgit
from hosts import get
from pulls import diff

MOST, COMMIT = 30_000, re.compile(r"[0-9a-f]{7,40}")


def state(repo: dict, number: int) -> dict:
    """Whether it can be merged, what reviewers decided and how its checks went, as of now."""
    has = get(repo).features
    if not has.status:
        return {}
    found, _ = get(repo).status(repo, number)
    return {"state": found["phase"], **({"merge": found["merge"] or "not open"} if has.merge_state else {}), **({"review": found["review"] or "none"} if has.decision else {}),
            **({"labels": [label["name"] for label in found["labels"]]} if has.labels else {}),
            **({"checks": found["text"], "checks not passed": {c["title"][:100]: c["note"] for c in found["checks"] if c["kind"] in ("failed", "running")}} if has.checks else {})}


class Lookups:
    """git answers about one pull request: its own commits and those it started from, nothing else in the clone."""

    def __init__(self, clone: Path, number: int):
        self.clone, self.head = clone, localgit.run("git", "-C", clone, "rev-parse", f"refs/review/{number}/head").strip()
        self.start = localgit.run("git", "-C", clone, "merge-base", f"refs/review/{number}/base", self.head).strip()

    def git(self, *args) -> str:
        text = diff.shown(localgit.run("git", "-C", self.clone, "--literal-pathspecs", *args, timeout=60)).strip()
        return text if len(text) <= MOST else text[:MOST] + "\n[cut here, more not shown]"

    def side(self, side: str) -> str:
        if side not in ("new", "old"):
            raise ValueError("side must be new or old")
        return self.head if side == "new" else self.start

    def path(self, path: str, at: str) -> str:
        if not path or path not in localgit.run("git", "-C", self.clone, "--literal-pathspecs", "ls-tree", "-r", "-z", "--name-only", at, "--", path).split("\0"):
            raise ValueError(f"There is no file {path!r} on that side of the pull request")
        return path

    def history(self, path: str, side: str = "new", first: int = 0, last: int = 0) -> str:
        at = self.side(side)
        self.path(path, at)
        form = ("--no-color", "--no-ext-diff", "--no-textconv", "--date=short", "--format=%h %ad %an: %s%n%w(0,2,2)%b")
        if first and not 1 <= first <= last <= first + 400:
            raise ValueError("first and last must be line numbers, at most 400 lines apart")
        if first and ":" not in path:
            return self.git("log", *form, "-n", "8", f"-L{first},{last}:{path}", at)
        return self.git("log", *form, "-n", "30", at, "--", path)

    def blame(self, path: str, side: str, first: int, last: int) -> str:
        at = self.side(side)
        if not 1 <= first <= last <= first + 400:
            raise ValueError("first and last must be line numbers, at most 400 lines apart")
        return self.git("blame", "--date=short", f"-L{first},{last}", at, "--", self.path(path, at))

    def commit(self, commit: str, path: str = "") -> str:
        if not COMMIT.fullmatch(commit):
            raise ValueError("commit must be a commit ID, 7 to 40 characters from 0-9 and a-f")
        full = localgit.run("git", "-C", self.clone, "rev-parse", "-q", "--verify", f"{commit}^{{commit}}").strip()
        if subprocess.run(["git", "-C", str(self.clone), "merge-base", "--is-ancestor", full, self.head], capture_output=True, timeout=60).returncode:
            raise ValueError("That commit is not in the history of this pull request")
        return self.git("show", "--no-color", "--no-ext-diff", "--no-textconv", "--stat", "--patch", "--date=short", full, "--", *([path] if path else []))


def blames(clone: Path, number: int, files: list[dict]) -> str:
    """Who last changed the lines that the pull request removes or changes, for agents that cannot ask."""
    ask = Lookups(clone, number)

    def one(file):
        gone = [r["o"] for r in file["rows"] if r["k"] == "del" and r["o"]][:400]
        try:
            return f"## {file['path']}\n{ask.blame(file['from'] or file['path'], 'old', gone[0], min(gone[-1], gone[0] + 400))}" if gone else ""
        except (RuntimeError, ValueError, subprocess.SubprocessError):
            return ""

    with ThreadPoolExecutor(8) as pool:
        return "\n\n".join(filter(None, pool.map(one, files[:60])))
