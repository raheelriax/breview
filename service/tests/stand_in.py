"""Two origins that only exist in tests: one with nothing but pull requests, and one with everything."""
from dataclasses import fields

from hosts.contract import Features, Origin
from tests.helpers import git, work

PULL = {"number": 7, "title": "Retry orders", "author": "bo", "draft": False, "state": "open", "review": "", "tickets": [], "size": 2, "branch": "retry", "base": "base",
        "updated": "2026-01-01T00:00:00Z", "created": "2026-01-01T00:00:00Z", "url": "https://code.example/acme/orders/7"}
RECENT = {"title": "Retry orders", "author": "bo", "state": "open", "branch": "retry", "base": "base", "body": "Why", "files": ["a.ts"], "merged_as": "", "updated": ""}
SEEN = {"checks": "failed", "checks_text": "1 of 1 check failed", "conflict": True}


class Bare(Origin):
    name = "Plainhub"
    features = Features(pulls=True)

    def __init__(self):
        self.sent, self.author = [], "bo"

    def head(self):
        return git("rev-parse", "HEAD").strip()

    def lookup(self, path):
        return path, False

    def identify(self, folder):
        return "acme/orders", False

    def clone_url(self, repo):
        return str(work)

    def viewer(self):
        return "me"

    def refs(self, pull):
        return "HEAD", f"refs/heads/{pull['base']}"

    def parse_link(self, link):
        return ("acme/orders", 7) if link == PULL["url"] else None

    def pull_url(self, repo, number):
        return f"https://code.example/{repo['name']}/{number}"

    def open_prs(self, repo):
        return [self.one_pr(repo, 7)]

    def one_pr(self, repo, number):
        return {**PULL, "repo": repo["name"], "author": self.author, "head": self.head()}

    def overview(self, repo, number):
        return {"title": PULL["title"]}

    def threads(self, repo, number):
        return [], 0

    def own_comments(self, repo, number):
        return []

    def submit(self, repo, number, review):
        self.sent.append(review)
        return {"url": "", "comments": {i: "posted" for i in [*(c["draft_id"] for c in review["comments"]), *review["folded"]]}, "body": "posted", "verdict": "posted", "error": None}

    def recent_prs(self, repo, live, merged):
        return [{**RECENT, "number": 7, "head": self.head()}]

    def read_pr(self, repo, number):
        return {**RECENT, "number": number, "head": self.head()}, "+one"


class Full(Bare):
    name = "Fullhub"
    features = Features(**{f.name: True for f in fields(Features)})

    def status(self, repo, number):
        return {"phase": "open", "state": "failed", "text": "1 of 1 check failed", "merge": "conflicts", "base": "base", "url": PULL["url"], "checks_url": "", "review": "approved",
                "labels": [{"name": "bug", "color": 1}], "checks": [{"title": "build", "kind": "failed", "note": "Failed", "required": True, "url": ""}]}, SEEN

    def statuses(self, repo):
        return {7: SEEN}

    def waiting_for(self, repos):
        return [{"pr": self.one_pr(repos[0], 7), "asked_by": "bo", "asked_at": 1}]

    def my_reviews(self, repos):
        return [{"pr": self.one_pr(repos[0], 7), "decision": "APPROVED", "head": self.head()}]

    def reviewed_by(self, repos, me, since, live):
        return []

    def picture(self, login):
        return b""
