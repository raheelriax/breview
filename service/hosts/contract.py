"""What BReview can do with an origin, and what an adapter supplies for it. A feature is off until the adapter turns it on."""
import fcntl, re, shutil, subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass, fields
from pathlib import Path

import localgit
from hosts.answers import Description, OwnComment, PullRequest, RecentPull, Remark, Review, ReviewRequest, ReviewResult, Seen, Status, Thread


@dataclass(frozen=True)
class Features:
    pulls: bool = False
    approve: bool = False
    request_changes: bool = False
    own_verdict: bool = False
    line_ranges: bool = False
    draft_state: bool = False
    decision: bool = False
    checks: bool = False
    required_checks: bool = False
    merge_state: bool = False
    labels: bool = False
    resolved: bool = False
    outdated: bool = False
    waiting: bool = False
    reviewed: bool = False
    pictures: bool = False
    viewed: bool = False
    resolve: bool = False
    conversation: bool = False
    reply: bool = False
    shared_notes: bool = False

    @property
    def status(self) -> bool:
        return self.decision or self.checks or self.merge_state or self.labels


NEEDS = {
    "pulls": ("viewer", "head_ref", "parse_link", "pull_url", "open_prs", "one_pr", "overview", "description", "threads", "own_comments", "submit", "recent_prs", "read_pr"),
    "status": ("status", "statuses"),
    "waiting": ("waiting_for",),
    "reviewed": ("reviewed_by", "my_reviews"),
    "pictures": ("picture",),
    "viewed": ("viewed", "set_viewed"),
    "resolve": ("set_resolved",),
    "conversation": ("conversation", "comment"),
    "reply": ("reply",),
}


@dataclass(frozen=True)
class Connection:
    """A service, the server it runs on and the account. Without an account it is the one that the service's own tool uses.
    ssh is only set when the code is on another address than the server."""
    service: str
    server: str
    account: str = ""
    ssh: str = ""

    @property
    def id(self) -> str:
        return f"{self.account}@{self.server}" if self.account else self.server


UNSIGNED = re.compile(r"HTTP 401|401 Unauthorized|Bad credentials|gh auth login|did not accept this email and token")


class Silent(RuntimeError):
    """The server did not answer, which says nothing about the repository."""


class Origin(ABC):
    """One connection to a service that keeps repositories. Answers are neutral: sides are old and new, a repository is its dict from
    the config, and a state is open, draft, merged or closed."""
    name: str
    connection: Connection
    features = Features()
    posting = "Yes"
    kept = ""
    requests = "pull request"

    @staticmethod
    def accounts(server: str) -> list[str]:
        """Who is signed in on a server, the active account first."""
        return []

    @staticmethod
    def runs_on(server: str) -> bool:
        """Whether an unknown server is one of this service. It is asked without a token."""
        return False

    @staticmethod
    def sign_in(server: str, given: dict) -> str:
        """Keeps what the reviewer typed, when BReview itself has to, and tells the account."""
        raise ValueError("This service has its own sign-in")

    def sign_out(self):
        """Forgets what sign_in kept."""

    def path(self, repo: dict) -> str:
        """The repository's name on its own server."""
        return repo["name"].removeprefix(f"{self.connection.server}/")

    @abstractmethod
    def lookup(self, path: str) -> tuple[str, bool]:
        """The repository's real path, and whether everyone can read it."""

    @abstractmethod
    def clone_url(self, repo: dict) -> str: ...

    def git_auth(self, repo: dict) -> list[tuple[str, str]]:
        """Settings that git gets for one command, in order."""
        return []

    def env(self) -> dict | None:
        """The environment for that command, when this connection needs another one."""
        return None

    def test(self, repo: dict) -> str:
        """Proves that the connection works by reading one repository."""
        count = len(self.open_prs(repo))
        return f"Read {count} open {self.requests}{'' if count == 1 else 's'} in {self.path(repo)}."

    def setup_steps(self) -> list[dict]:
        """For the setup guide: title, about, command, check and link."""
        return []

    def signed_in(self) -> bool:
        return True

    def signed_out(self, error: Exception) -> bool:
        """Whether reading failed because this account has to sign in, and not because the service is away."""
        return bool(UNSIGNED.search(str(error))) or not self.signed_in()

    def viewer(self) -> str:
        """The name of the signed-in person."""
        raise NotImplementedError

    def head_ref(self, number: int, head: str) -> str:
        """What to fetch for the code of a pull request. Empty when the service no longer has it."""
        raise NotImplementedError

    def parse_link(self, link: str) -> tuple[str, int] | None:
        """The repository's path and the number, when the link is a pull request here."""
        return None

    def pull_url(self, repo: dict, number: int) -> str:
        return ""

    def open_prs(self, repo: dict) -> list[PullRequest]:
        raise NotImplementedError

    def one_pr(self, repo: dict, number: int) -> PullRequest:
        raise NotImplementedError

    def overview(self, repo: dict, number: int) -> dict:
        """What a pull request says about itself, for the agent."""
        raise NotImplementedError

    def description(self, repo: dict, number: int) -> Description:
        """What the author wrote, for the person."""
        raise NotImplementedError

    def threads(self, repo: dict, number: int) -> tuple[list[Thread], int]:
        """The comment threads, and how many there are in all."""
        raise NotImplementedError

    def own_comments(self, repo: dict, number: int) -> list[OwnComment]:
        """The signed-in person's comments on lines, without replies."""
        raise NotImplementedError

    def submit(self, repo: dict, number: int, review: dict) -> ReviewResult:
        """Posts a review and tells what became of each part. Raises only before anything was sent."""
        raise NotImplementedError

    def recent_prs(self, repo: dict, live: int, merged: int) -> list[RecentPull]:
        """The newest open and merged ones, at most so many of each."""
        raise NotImplementedError

    def read_pr(self, repo: dict, number: int) -> tuple[RecentPull, str]:
        """A pull request and its diff. Its number, head, files and times may be left empty."""
        raise NotImplementedError

    def status(self, repo: dict, number: int) -> tuple[Status, Seen]:
        """Everything for the header, and what the list shows."""
        raise NotImplementedError

    def statuses(self, repo: dict) -> dict[int, Seen]:
        """What the list shows, by number."""
        raise NotImplementedError

    def waiting_for(self, repos: list[dict]) -> list[ReviewRequest]:
        raise NotImplementedError

    def reviewed_by(self, repos: list[dict], me: str, since: float, live: bool) -> list[Review]:
        raise NotImplementedError

    def my_reviews(self, repos: list[dict]) -> list[Review]:
        raise NotImplementedError

    def picture(self, login: str) -> bytes:
        raise NotImplementedError

    def set_resolved(self, repo: dict, number: int, thread: str, on: bool):
        raise NotImplementedError

    def conversation(self, repo: dict, number: int) -> list[Remark]:
        """Comments on the whole pull request, and reviews that say something. Oldest first."""
        raise NotImplementedError

    def comment(self, repo: dict, number: int, body: str):
        """Posts a comment on the whole pull request at once."""
        raise NotImplementedError

    def reply(self, repo: dict, number: int, thread: str, body: str):
        """Posts a reply in a thread at once. A reply that waits for the review is in the replies of submit."""
        raise NotImplementedError

    def viewed(self, repo: dict, number: int) -> tuple[str, set[str]]:
        """The head, and the files the signed-in person marked as viewed that did not change since. The head is empty when it moved meanwhile."""
        raise NotImplementedError

    def set_viewed(self, repo: dict, number: int, head: str, path: str, on: bool):
        """Refuses to mark a file when the head is no longer the one the person looked at."""
        raise NotImplementedError

    def require(self, feature: str, doing: str):
        if not getattr(self.features, feature):
            raise ValueError(f"{self.name} does not support {doing}")

    def git_options(self, repo: dict) -> list[str]:
        return [part for key, value in self.git_auth(repo) for part in ("-c", f"{key}={value}")]

    def fetch(self, repo: dict, clone: Path, *refs: str):
        localgit.run("git", "-C", clone, *self.git_options(repo), "fetch", "-q", "--no-tags", "origin", *refs, timeout=300, env=self.env())

    def bare_clone(self, repo: dict, cache: Path, stopped=None) -> Path:
        path = cache / "repos" / f"{repo['name']}.git"
        if path.exists():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        url, local = self.clone_url(repo), repo.get("path")
        with open(path.with_suffix(".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                return path
            shutil.rmtree(partial, ignore_errors=True)
            source = Path(local).expanduser() if local and Path(local).expanduser().is_dir() else url
            try:
                localgit.run("git", *self.git_options(repo), "clone", "-q", "--bare", "--", source, partial, timeout=900, env=self.env(), **({"stopped": stopped} if stopped else {}))
            except (RuntimeError, OSError, subprocess.SubprocessError):
                shutil.rmtree(partial, ignore_errors=True)
                raise
            localgit.run("git", "-C", partial, "remote", "set-url", "origin", url)
            partial.rename(path)
        return path

    def patch(self, clone: Path, repo: dict, pr: PullRequest) -> tuple[str, str]:
        head, kept = self.head_ref(pr.number, pr.head), f"refs/review/{pr.number}"
        if not head:
            raise RuntimeError(f"The source branch no longer exists, so {self.name} cannot give the code of this pull request")
        self.fetch(repo, clone, f"+{head}:{kept}/head", f"+refs/heads/{pr.base}:{kept}/base")
        return localgit.stored_patch(clone, pr.number)


def mismatches(origin: Origin) -> list[str]:
    """Features that are on without their methods, and methods whose feature is off."""
    wrong = []
    for feature, methods in NEEDS.items():
        on = getattr(origin.features, feature)
        for method in methods:
            there = getattr(type(origin), method) is not getattr(Origin, method)
            if there != on:
                wrong.append(f"{origin.name}: {feature} is {'on' if on else 'off'}, but {method} is {'there' if there else 'missing'}")
    if not origin.features.pulls and any(getattr(origin.features, f.name) for f in fields(Features) if f.name not in ("pictures", "shared_notes")):
        wrong.append(f"{origin.name}: a feature needs pulls, which is off")
    return wrong
