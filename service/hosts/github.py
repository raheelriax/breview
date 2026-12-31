"""GitHub, through the signed-in `gh` CLI."""
import json, re, shutil, subprocess, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import localgit
from hosts import github_status
from hosts.answers import Comment, Description, OwnComment, PullRequest, RecentPull, Remark, Review, ReviewRequest, ReviewResult, Seen, Status, Thread
from hosts.contract import Features, Origin
from pulls import diff

SITE = "https://github.com"
LINK = re.compile(re.escape(SITE) + r"/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)(?:#|/pull/)(\d{1,9})\b")
PICTURES = "https://avatars.githubusercontent.com/"
LARGEST_PICTURE = 10 * 1024 * 1024
EVENTS = {"comment": "COMMENT", "approve": "APPROVE", "request_changes": "REQUEST_CHANGES"}
FIELDS = "number,title,author,headRefName,headRefOid,baseRefName,state,isDraft,updatedAt,createdAt,reviewDecision,body,url,additions,deletions"
THREADS = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){
pullRequest(number:$number){reviewThreads(first:100){totalCount nodes{id isResolved isOutdated path line startLine originalLine originalStartLine diffSide
subjectType viewerCanResolve viewerCanUnresolve viewerCanReply resolvedBy{login} comments(first:30){nodes{author{login} createdAt body url diffHunk pullRequestReview{id}}}}}}}}"""
TALK = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){
comments(last:100){nodes{id author{login __typename} body createdAt url isMinimized}}
reviews(last:100){nodes{id author{login __typename} body state createdAt submittedAt url}}}}}"""
ABOUT = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){
author{login} body createdAt lastEditedAt url}}}"""
SET_RESOLVED = "mutation($id:ID!){%s(input:{threadId:$id}){thread{isResolved}}}"
VIEWED = """query($owner:String!,$name:String!,$number:Int!,$endCursor:String){repository(owner:$owner,name:$name){
pullRequest(number:$number){headRefOid files(first:100,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{path viewerViewedState}}}}}"""
SET_VIEWED = "mutation($id:ID!,$path:String!){%s(input:{pullRequestId:$id,path:$path}){clientMutationId}}"
RECENT = "number,title,author,state,isDraft,headRefName,headRefOid,baseRefName,body,files,mergeCommit,updatedAt"
READ = "title,author,state,isDraft,headRefName,baseRefName,body"


def tickets(pr: dict, pattern: str) -> list[str]:
    for text in (pr["title"], pr["headRefName"], pr["body"] or ""):
        found = [t.upper() for t in re.findall(pattern, text, flags=re.I)]
        real = list(dict.fromkeys(t for t in found if not re.search(r"-0+$", t)))
        if real:
            return real
    return []


def summary(repo: dict, pr: dict) -> PullRequest:
    return PullRequest(repo=repo["name"], number=pr["number"], title=diff.shown(pr["title"]), author=pr["author"]["login"],
                       tickets=tickets(pr, repo["ticket"]), head=pr["headRefOid"], base=pr["baseRefName"], branch=pr["headRefName"],
                       state=pr["state"].lower(), draft=pr["isDraft"], review=(pr["reviewDecision"] or "").lower(),
                       updated=pr["updatedAt"], created=pr["createdAt"], url=pr["url"], size=pr.get("additions", 0) + pr.get("deletions", 0))


SEARCH = """query($q:String!,$after:String%s){search(query:$q,type:ISSUE,first:50,after:$after){pageInfo{hasNextPage endCursor} nodes{... on PullRequest{
number title author{login} headRefName headRefOid baseRefName state isDraft updatedAt createdAt reviewDecision body url additions deletions repository{nameWithOwner} %s}}}}"""
ASKED = "timelineItems(itemTypes:REVIEW_REQUESTED_EVENT,last:20){nodes{... on ReviewRequestedEvent{createdAt actor{login} requestedReviewer{... on User{login}}}}}"
MINE = "reviews(author:$me,last:20){nodes{state submittedAt commit{oid}}}"
PUSHED = " commits(last:30){nodes{commit{oid committedDate}}}"


def search(repos: list[dict], wanted: str, fields: str, me: str = "", since: float = 0) -> list[dict]:
    """Pull requests in these repositories, newest change first, back to the given time."""
    query, found, after = " ".join(("is:pr", wanted, "sort:updated-desc", *(f"repo:{r['name']}" for r in repos))), [], None
    for _ in range(10):
        where = [part for name, value in (("after", after), ("me", me)) if value for part in ("-f", f"{name}={value}")]
        page = json.loads(localgit.run("gh", "api", "graphql", "-f", f"query={SEARCH % (',$me:String!' if me else '', fields)}", "-f", f"q={query}", *where))["data"]["search"]
        found += [p for p in page["nodes"] if p]
        if not page["pageInfo"]["hasNextPage"] or found and since and datetime.fromisoformat(found[-1]["updatedAt"].replace("Z", "+00:00")).timestamp() < since:
            break
        after = page["pageInfo"]["endCursor"]
    return found


def _who(item: dict) -> str:
    return (item["author"] or {}).get("login", "ghost")


def thread(found: dict) -> Thread:
    first, comments = found["startLine"] or found["line"], found["comments"]["nodes"]
    if not found["line"]:
        first = found["originalStartLine"] or found["originalLine"]
    last, start = found["line"] or found["originalLine"], comments[0] if comments else {}
    whole = found["subjectType"] == "FILE" or not last
    return Thread(id=found["id"], path=found["path"], line=found["line"], side="old" if found["diffSide"] == "LEFT" else "new", lines=[] if whole else [first, last],
                  hunk="" if whole else start.get("diffHunk", ""), resolved=found["isResolved"], resolved_by=(found["resolvedBy"] or {}).get("login", ""), outdated=found["isOutdated"],
                  may_resolve=found["viewerCanUnresolve" if found["isResolved"] else "viewerCanResolve"], may_reply=found["viewerCanReply"],
                  review=(start.get("pullRequestReview") or {}).get("id", ""), url=start.get("url", ""),
                  comments=[Comment(author=_who(c), body=c["body"], created=_stamp(c["createdAt"])) for c in comments])


def _stamp(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def described(pr: dict, by_name: dict) -> PullRequest:
    repo = by_name[pr["repository"]["nameWithOwner"].lower()]
    return summary(repo, {**pr, "author": pr["author"] or {"login": "ghost"}})


def asked(pr: dict, by_name: dict, me: str) -> ReviewRequest:
    events = pr["timelineItems"]["nodes"]
    mine = [e for e in events if (e["requestedReviewer"] or {}).get("login") == me] or events
    last = mine[-1] if mine else {"createdAt": pr["createdAt"], "actor": None}
    return ReviewRequest(pr=described(pr, by_name), asked_by=(last["actor"] or {}).get("login", ""), asked_at=_stamp(last["createdAt"]))


def my_review(pr: dict, by_name: dict) -> Review | None:
    mine = [r for r in pr["reviews"]["nodes"] if r["submittedAt"]]
    if not mine:
        return None
    decided = [r["state"] for r in mine if r["state"] in ("APPROVED", "CHANGES_REQUESTED")]
    seen, at = (mine[-1]["commit"] or {}).get("oid"), _stamp(mine[-1]["submittedAt"])
    commits = [n["commit"] for n in pr.get("commits", {"nodes": []})["nodes"]]
    ids = [c["oid"] for c in commits]
    newer = [] if seen == pr["headRefOid"] else commits[ids.index(seen) + 1:] if seen in ids else [c for c in commits if _stamp(c["committedDate"]) > at]
    return Review(pr=described(pr, by_name), decision=decided[-1] if decided else mine[-1]["state"], head=seen, times=[_stamp(r["submittedAt"]) for r in mine],
                  commits=len(newer), pushed=_stamp(newer[-1]["committedDate"]) if newer else 0)


def recent(pr: dict) -> RecentPull:
    return RecentPull(number=pr.get("number", 0), title=pr["title"], author=pr["author"]["login"], state="draft" if pr["isDraft"] and pr["state"] == "OPEN" else pr["state"].lower(),
                      branch=pr["headRefName"], head=pr.get("headRefOid", ""), base=pr["baseRefName"], body=pr["body"] or "",
                      files=[f["path"] for f in pr.get("files") or []], merged_as=(pr.get("mergeCommit") or {}).get("oid", ""), updated=pr.get("updatedAt", ""))


class GitHub(Origin):
    name = "GitHub"
    features = Features(pulls=True, approve=True, request_changes=True, line_ranges=True, draft_state=True, decision=True, checks=True, required_checks=True,
                        merge_state=True, labels=True, resolved=True, outdated=True, waiting=True, reviewed=True, pictures=True, viewed=True, resolve=True, conversation=True, shared_notes=True)

    def __init__(self):
        self.login = ""

    def lookup(self, path: str) -> tuple[str, bool]:
        found = json.loads(localgit.run("gh", "repo", "view", path, "--json", "nameWithOwner,visibility"))
        return found["nameWithOwner"], found["visibility"] == "PUBLIC"

    def identify(self, folder: Path) -> tuple[str, bool]:
        found = json.loads(localgit.run("gh", "repo", "view", "--json", "nameWithOwner,visibility", cwd=folder))
        return found["nameWithOwner"], found["visibility"] == "PUBLIC"

    def clone_url(self, repo: dict) -> str:
        return f"{SITE}/{repo['name']}.git"

    def git_auth(self, repo: dict) -> list[tuple[str, str]]:
        """The empty one first switches off the helpers of the reviewer's own git."""
        return [("credential.helper", ""), ("credential.helper", "!gh auth git-credential")]

    def signed_in(self) -> bool:
        try:
            localgit.run("gh", "auth", "token", timeout=15)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return False
        return True

    def setup_steps(self) -> list[dict]:
        return [
            {"title": "Install the GitHub CLI", "about": "BReview reads and posts reviews through it.", "command": "brew install gh", "check": lambda: bool(shutil.which("gh")), "link": "https://cli.github.com"},
            {"title": "Sign in to GitHub", "about": "Opens your browser. BReview never sees your password.", "command": "gh auth login", "check": self.signed_in, "link": ""},
        ]

    def viewer(self) -> str:
        self.login = self.login or localgit.run("gh", "api", "user", "--jq", ".login").strip()
        return self.login

    def refs(self, number: int, base: str) -> tuple[str, str]:
        return f"refs/pull/{number}/head", f"refs/heads/{base}"

    def parse_link(self, link: str) -> tuple[str, int] | None:
        found = LINK.match(link)
        return (found[1], int(found[2])) if found else None

    def pull_url(self, repo: dict, number: int) -> str:
        return f"{SITE}/{repo['name']}/pull/{number}"

    def open_prs(self, repo: dict) -> list[PullRequest]:
        out = localgit.run("gh", "pr", "list", "-R", repo["name"], "--state", "open", "--limit", 200, "--json", FIELDS)
        return [summary(repo, pr) for pr in json.loads(out)]

    def one_pr(self, repo: dict, number: int) -> PullRequest:
        return summary(repo, json.loads(localgit.run("gh", "pr", "view", number, "-R", repo["name"], "--json", FIELDS)))

    def overview(self, repo: dict, number: int) -> dict:
        pr = json.loads(localgit.run("gh", "pr", "view", number, "-R", repo["name"], "--json", "title,body,author,state,isDraft,baseRefName,headRefName,commits,comments,reviews"))
        who = lambda item: (item.get("author") or {}).get("login", "ghost")
        lines = [{"path": t.path, "line": t.line, "resolved": t.resolved, "comments": [f"{c.author}: {c.body[:1000]}" for c in t.comments]}
                 for t in self.threads(repo, number)[0]]
        return {"title": pr["title"], "author": who(pr), "state": "draft" if pr["isDraft"] else pr["state"].lower(), "branch": pr["headRefName"], "base": pr["baseRefName"], "description": (pr["body"] or "")[:12000],
                "commits": [c["messageHeadline"] for c in pr["commits"]][-60:],
                "comments": [f"{who(c)}: {c['body'][:1000]}" for c in [*pr["comments"], *pr["reviews"]] if c["body"]][-30:], "comments on lines": lines[-40:]}

    def threads(self, repo: dict, number: int) -> tuple[list[Thread], int]:
        found = self.ask_about(THREADS, repo, number)["reviewThreads"]
        return [thread(t) for t in found["nodes"]], found["totalCount"]

    def ask_about(self, query: str, repo: dict, number: int) -> dict:
        owner, name = repo["name"].split("/")
        out = localgit.run("gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}")
        return json.loads(out)["data"]["repository"]["pullRequest"]

    def description(self, repo: dict, number: int) -> Description:
        found = self.ask_about(ABOUT, repo, number)
        return Description(author=_who(found), body=found["body"], created=_stamp(found["createdAt"]), edited=bool(found["lastEditedAt"]), url=found["url"])

    def set_resolved(self, repo: dict, number: int, thread: str, on: bool):
        change = SET_RESOLVED % ("resolveReviewThread" if on else "unresolveReviewThread")
        localgit.run("gh", "api", "graphql", "-f", f"query={change}", "-f", f"id={thread}")

    def conversation(self, repo: dict, number: int) -> list[Remark]:
        found = self.ask_about(TALK, repo, number)
        said = [(c, "", c["createdAt"]) for c in found["comments"]["nodes"] if not c["isMinimized"]]
        said += [(r, r["state"].lower(), r["submittedAt"] or r["createdAt"]) for r in found["reviews"]["nodes"] if r["state"] != "PENDING" and (r["body"] or r["state"] != "COMMENTED")]
        return sorted((Remark(id=c["id"], author=_who(c), bot=(c["author"] or {}).get("__typename") == "Bot", verdict=verdict, body=c["body"], created=_stamp(at), url=c["url"])
                       for c, verdict, at in said), key=lambda r: r.created)

    def comment(self, repo: dict, number: int, body: str):
        localgit.run("gh", "api", f"repos/{repo['name']}/issues/{number}/comments", "--method", "POST", "--input", "-", send=json.dumps({"body": body}).encode())

    def viewed(self, repo: dict, number: int) -> tuple[str, set[str]]:
        owner, name = repo["name"].split("/")
        out = localgit.run("gh", "api", "graphql", "--paginate", "-f", f"query={VIEWED}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}",
                           "--jq", '.data.repository.pullRequest | [.headRefOid, [.files.nodes[] | select(.viewerViewedState == "VIEWED") | .path]] | @json')
        pages = [json.loads(line) for line in out.split("\n") if line]
        heads = {head for head, _ in pages}
        return heads.pop() if len(heads) == 1 else "", {path for _, paths in pages for path in paths}

    def set_viewed(self, repo: dict, number: int, head: str, path: str, on: bool):
        change = SET_VIEWED % ("markFileAsViewed" if on else "unmarkFileAsViewed")
        node, now = localgit.run("gh", "api", f"repos/{repo['name']}/pulls/{number}", "--jq", '.node_id + " " + .head.sha').split()
        if on and now != head:
            raise RuntimeError("the pull request has new commits, so open it again first")
        localgit.run("gh", "api", "graphql", "-f", f"query={change}", "-f", f"id={node}", "-f", f"path={path}")

    def own_comments(self, repo: dict, number: int) -> list[OwnComment]:
        out = localgit.run("gh", "api", f"repos/{repo['name']}/pulls/{number}/comments?per_page=100", "--paginate", "--jq",
                            ".[] | select(.in_reply_to_id == null) | {path, side, body, author: .user.login, lines: [.line, .original_line]} | @json")
        me = self.viewer()
        return [OwnComment(**{**c, "side": "old" if c["side"] == "LEFT" else "new"}) for c in map(json.loads, out.splitlines()) if c["author"] == me]

    def submit(self, repo: dict, number: int, review: dict) -> ReviewResult:
        """Posts one review in a single call - comments, body and verdict all succeed or fail together on GitHub.
        `ids` is every draft_id the caller passed in (anchored or folded into the body text); each gets the same outcome."""
        ids = [c["draft_id"] for c in review["comments"]] + list(review.get("folded", []))
        payload = {"commit_id": review["head"], "event": EVENTS[review["verdict"]], "body": review["body"] or "",
                   "comments": [{"path": c["path"], "body": c["body"], "side": "LEFT" if c["side"] == "old" else "RIGHT",
                                 **({"start_line": c["first"], "start_side": "LEFT" if c["side"] == "old" else "RIGHT"} if c["first"] < c["last"] else {}),
                                 "line": c["last"]} for c in review["comments"]]}
        try:
            done = subprocess.run(["gh", "api", f"repos/{repo['name']}/pulls/{number}/reviews", "--method", "POST", "--input", "-"],
                                  input=json.dumps(payload).encode(), capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            return ReviewResult(url="", comments={i: "unknown" for i in ids}, body="unknown", verdict="unknown",
                                error="Timed out waiting for GitHub; it may still have received the review")
        try:
            reply = json.loads(done.stdout or b"{}")
        except json.JSONDecodeError:
            reply = {}
        if done.returncode:
            reasons = [e if isinstance(e, str) else e.get("message", "") for e in reply.get("errors", [])]
            error = "GitHub refused the review: " + ("; ".join(filter(None, reasons)) or reply.get("message") or done.stderr.decode()[-200:].strip())
            return ReviewResult(url="", comments={i: "failed" for i in ids}, body="failed", verdict="failed", error=error)
        return ReviewResult(url=reply.get("html_url", ""), comments={i: "posted" for i in ids}, body="posted" if review["body"] else "skipped", verdict="posted")

    def recent_prs(self, repo: dict, live: int, merged: int) -> list[RecentPull]:
        def ask(state, most):
            return json.loads(localgit.run("gh", "pr", "list", "-R", repo["name"], "--state", state, "--limit", most, "--json", RECENT))
        with ThreadPoolExecutor(2) as pool:
            now, before = pool.submit(ask, "open", live), pool.submit(ask, "merged", merged)
            return [recent(pr) for pr in now.result() + before.result()]

    def read_pr(self, repo: dict, number: int) -> tuple[RecentPull, str]:
        with ThreadPoolExecutor(2) as pool:
            view = pool.submit(localgit.run, "gh", "pr", "view", number, "-R", repo["name"], "--json", READ)
            patch = pool.submit(localgit.run, "gh", "pr", "diff", number, "-R", repo["name"], "--color", "never")
            pr = recent(json.loads(view.result()))
            try:
                return pr, patch.result()
            except RuntimeError as error:
                return pr, f"Not available: {error}"

    def status(self, repo: dict, number: int) -> tuple[Status, Seen]:
        return github_status.one(repo, number)

    def statuses(self, repo: dict) -> dict[int, Seen]:
        return github_status.many(repo)

    def waiting_for(self, repos: list[dict]) -> list[ReviewRequest]:
        by_name = {r["name"].lower(): r for r in repos}
        return [asked(p, by_name, self.viewer()) for p in search(repos, "is:open draft:false review-requested:@me", ASKED)]

    def reviewed_by(self, repos: list[dict], me: str, since: float, live: bool) -> list[Review]:
        """Only open pull requests come with their commits, because those are slow to get."""
        by_name = {r["name"].lower(): r for r in repos}
        found = search(repos, f"is:{'open' if live else 'closed'} reviewed-by:@me -author:@me", MINE + (PUSHED if live else ""), me, since)
        return [r for p in found if (r := my_review(p, by_name))]

    def my_reviews(self, repos: list[dict]) -> list[Review]:
        """Every open pull request the user reviewed, without its commits."""
        if not repos:
            return []
        by_name = {r["name"].lower(): r for r in repos}
        found = search(repos, "is:open reviewed-by:@me -author:@me", MINE, self.viewer())
        return [r for p in found if (r := my_review(p, by_name))]

    def picture(self, login: str) -> bytes:
        address = json.loads(localgit.run("gh", "api", f"users/{login}"))["avatar_url"]
        if not address.startswith(PICTURES):
            raise ValueError("Unexpected picture address")
        with urllib.request.urlopen(f"{address}{'&' if '?' in address else '?'}s=64", timeout=10) as reply:
            return reply.read(LARGEST_PICTURE + 1)
