"""Two origins that only exist in tests: one with nothing but pull requests, and one with everything."""
from contextlib import nullcontext
from dataclasses import fields, replace

from hosts.answers import Check, Description, Label, PullRequest, RecentPull, Review, ReviewRequest, Seen, Status
from hosts.contract import Connection, Features, Origin
from platforms import contract
from tests.helpers import all_posted, git, work

LINK = "https://code.example/acme/orders/7"
PULL = PullRequest(repo="acme/orders", number=7, title="Retry orders", author="bo", draft=False, state="open", review="", tickets=[], size=2, branch="retry", base="base", head="",
                   updated="2026-01-01T00:00:00Z", created="2026-01-01T00:00:00Z", url=LINK)
RECENT = RecentPull(number=7, title="Retry orders", author="bo", state="open", branch="retry", head="", base="base", body="Why", files=["a.ts"], merged_as="", updated="")
SEEN = Seen(checks="failed", checks_text="1 of 1 check failed", conflict=True)


class Bare(Origin):
    name, connection = "Plainhub", Connection("test", "code.example")
    features = Features(pulls=True)
    talk, said = (), ()

    def __init__(self):
        self.sent, self.author = [], "bo"

    def head(self):
        return git("rev-parse", "HEAD").strip()

    def lookup(self, path):
        return path, False

    def clone_url(self, repo):
        return str(work)

    def viewer(self):
        return "me"

    def head_ref(self, number, head):
        return "HEAD"

    def parse_link(self, link):
        return ("acme/orders", 7) if link == LINK else None

    def pull_url(self, repo, number):
        return f"https://code.example/{repo['name']}/{number}"

    def open_prs(self, repo):
        return [self.one_pr(repo, 7)]

    def one_pr(self, repo, number):
        return replace(PULL, repo=repo["name"], author=self.author, head=self.head())

    def overview(self, repo, number):
        return {"title": PULL.title}

    def description(self, repo, number):
        return Description(author="bo", body="Why", created=1.0, edited=False, url=LINK)

    def threads(self, repo, number):
        return list(self.talk), len(self.talk)

    def own_comments(self, repo, number):
        return []

    def submit(self, repo, number, review):
        self.sent.append(review)
        return all_posted(review)

    def recent_prs(self, repo, live, merged):
        return [replace(RECENT, head=self.head())]

    def read_pr(self, repo, number):
        return replace(RECENT, number=number, head=self.head()), "+one"


class Full(Bare):
    name = "Fullhub"
    features = Features(**{f.name: True for f in fields(Features)})
    seen = frozenset()

    def status(self, repo, number):
        return Status(phase="open", state="failed", text="1 of 1 check failed", merge="conflicts", base="base", url=LINK, checks_url="", review="approved",
                      labels=[Label(name="bug", color=1)], checks=[Check(title="build", kind="failed", note="Failed", required=True, url="")]), SEEN

    def statuses(self, repo):
        return {7: SEEN}

    def waiting_for(self, repos):
        return [ReviewRequest(pr=self.one_pr(repos[0], 7), asked_by="bo", asked_at=1)]

    def my_reviews(self, repos):
        return [Review(pr=self.one_pr(repos[0], 7), decision="APPROVED", head=self.head(), times=[1], commits=0, pushed=0)]

    def reviewed_by(self, repos, me, since, live):
        return []

    def picture(self, login):
        return b""

    def viewed(self, repo, number):
        return self.head(), self.seen

    def set_resolved(self, repo, number, thread, on):
        self.talk = [replace(t, resolved=on, resolved_by="me" if on else "") if t.id == thread else t for t in self.talk]

    def conversation(self, repo, number):
        return list(self.said)

    def comment(self, repo, number, body):
        self.sent.append(body)

    def reply(self, repo, number, thread, body):
        self.sent.append((thread, body))

    def set_viewed(self, repo, number, head, path, on):
        self.seen = self.seen | {path} if on else self.seen - {path}


class Computer(contract.Platform):
    """A computer that can do everything, or only what it is given, and keeps what it was asked."""
    name = "Testos"

    def __init__(self, **features):
        self.features, self.copied, self.opened = contract.Features(**(features or {"copy": True, "links": True, "pictures": True})), [], []

    def alone(self, file):
        return nullcontext()

    def copy(self, text):
        self.copied.append(text)

    def open(self, link):
        self.opened.append(link)

    def square(self, data, side):
        raise ValueError("not an image")
