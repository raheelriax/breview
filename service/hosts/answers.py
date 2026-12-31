"""What an adapter answers with. A missing field, or a value that does not fit its type, fails in the adapter that made it."""
from dataclasses import dataclass
from functools import cache
from types import UnionType
from typing import Literal, get_args, get_origin, get_type_hints

Side = Literal["old", "new"]
Outcome = Literal["posted", "failed", "unknown", "skipped"]
CheckKind = Literal["failed", "running", "passed", "skipped"]
Checks = Literal["failed", "running", "passed", ""]

hints = cache(get_type_hints)


def fits(value, wanted) -> bool:
    kind, inside = get_origin(wanted), get_args(wanted)
    if kind is Literal:
        return value in inside
    if kind is UnionType:
        return any(fits(value, one) for one in inside)
    if kind is list:
        return isinstance(value, list) and all(fits(item, inside[0]) for item in value)
    if kind is dict:
        return isinstance(value, dict) and all(fits(key, inside[0]) and fits(item, inside[1]) for key, item in value.items())
    if wanted in (int, float):
        return isinstance(value, (int, wanted)) and not isinstance(value, bool)
    return isinstance(value, wanted)


class Answer:
    def __post_init__(self):
        for name, wanted in hints(type(self)).items():
            if not fits(getattr(self, name), wanted):
                raise ValueError(f"{type(self).__name__}.{name} cannot be {getattr(self, name)!r:.100}")


@dataclass(frozen=True)
class PullRequest(Answer):
    """Times are ISO 8601. review is approved, changes_requested, review_required or empty. size is the number of changed lines."""
    repo: str
    number: int
    title: str
    author: str
    tickets: list[str]
    head: str
    base: str
    branch: str
    state: Literal["open", "merged", "closed"]
    draft: bool
    review: str
    updated: str
    created: str
    url: str
    size: int


@dataclass(frozen=True)
class RecentPull(Answer):
    """For the agent. merged_as is the commit it became, or empty."""
    number: int
    title: str
    author: str
    state: Literal["open", "draft", "merged", "closed"]
    branch: str
    head: str
    base: str
    body: str
    files: list[str]
    merged_as: str
    updated: str


@dataclass(frozen=True)
class Comment(Answer):
    author: str
    body: str
    created: float


@dataclass(frozen=True)
class Description(Answer):
    author: str
    body: str
    created: float
    edited: bool
    url: str


@dataclass(frozen=True)
class Remark(Answer):
    """A comment on the whole pull request, or a review. The verdict is commented, approved, changes_requested, dismissed, or empty for a comment."""
    id: str
    author: str
    bot: bool
    verdict: Literal["commented", "approved", "changes_requested", "dismissed", ""]
    body: str
    created: float
    url: str


@dataclass(frozen=True)
class Thread(Answer):
    """Without a path it is about the whole pull request, and without a line about the file. lines are the first and the last one,
    as they were when the line is gone, and empty for a whole file. hunk is the git hunk that ends at the last line. review is the id
    of the review it came with."""
    id: str
    path: str | None
    line: int | None
    side: Side
    lines: list[int]
    hunk: str
    resolved: bool
    resolved_by: str
    outdated: bool
    may_resolve: bool
    may_reply: bool
    review: str
    url: str
    comments: list[Comment]


@dataclass(frozen=True)
class OwnComment(Answer):
    """A comment of the signed-in person. lines are all the lines it may be found on."""
    path: str
    side: Side
    lines: list[int | None]
    body: str
    author: str


@dataclass(frozen=True)
class ReviewResult(Answer):
    """What became of each part of a posted review. comments has the outcome of every draft, by its ID."""
    url: str
    comments: dict[int, Outcome]
    body: Outcome
    verdict: Outcome
    error: str = ""


@dataclass(frozen=True)
class ReviewRequest(Answer):
    """Someone waits for the signed-in person's review. asked_by is empty when that is not known."""
    pr: PullRequest
    asked_by: str
    asked_at: float


@dataclass(frozen=True)
class Review(Answer):
    """The signed-in person's review of a pull request: when they sent something, and what was pushed since."""
    pr: PullRequest
    decision: str
    head: str | None
    times: list[float]
    commits: int
    pushed: float


@dataclass(frozen=True)
class Check(Answer):
    title: str
    kind: CheckKind
    note: str
    required: bool
    url: str


@dataclass(frozen=True)
class Label(Answer):
    name: str
    color: int


@dataclass(frozen=True)
class Status(Answer):
    """Everything for the header. state and text tell the checks together. merge is empty when the pull request is not open."""
    phase: Literal["open", "draft", "merged", "closed"]
    state: Checks
    text: str
    merge: Literal["clean", "conflicts", "behind", "unknown", ""]
    base: str
    url: str
    checks_url: str
    review: str
    labels: list[Label]
    checks: list[Check]


@dataclass(frozen=True)
class Seen(Answer):
    """What the list shows of a status."""
    checks: Checks
    checks_text: str
    conflict: bool
