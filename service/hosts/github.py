"""GitHub, through the signed-in `gh` CLI."""
import json, os, re, shutil, subprocess, urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import localgit, platforms
from hosts import github_status
from hosts.answers import Comment, Description, OwnComment, PullRequest, RecentPull, Remark, Review, ReviewRequest, ReviewResult, Seen, Status, Thread
from hosts.contract import Connection, Features, Origin, Silent
from hosts.shared import stamp, tickets
from pulls import diff

HOME = "github.com"
LINK = re.compile(r"/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)(?:#|/pull/)(\d{1,9})\b")
PICTURES = "https://avatars.githubusercontent.com/"
UNREACHED = re.compile(r"error connecting to|dial tcp|timeout|timed out|TLS handshake|connection re(set|fused)|no such host|HTTP 5\d\d", re.I)
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9._-]+")
LARGEST_PICTURE = 10 * 1024 * 1024
EVENTS = {"comment": "COMMENT", "approve": "APPROVE", "request_changes": "REQUEST_CHANGES"}
BELOW = "Comments are on the lines below."
FIELDS = "number,title,author,headRefName,headRefOid,baseRefName,state,isDraft,updatedAt,createdAt,reviewDecision,body,url,additions,deletions"
THREADS = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){
pullRequest(number:$number){reviewThreads(first:100){totalCount nodes{id isResolved isOutdated path line startLine originalLine originalStartLine diffSide
subjectType viewerCanResolve viewerCanUnresolve viewerCanReply resolvedBy{login} comments(first:30){nodes{author{login} createdAt body url diffHunk pullRequestReview{id}}}}}}}}"""
TALK = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){
comments(last:100){nodes{id author{login __typename} body createdAt url isMinimized}}
reviews(last:100){nodes{id author{login __typename} body state createdAt submittedAt url}}}}}"""
ABOUT = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){
author{login} body createdAt lastEditedAt url}}}"""
REPLY = "mutation($thread:ID!,$body:String!){addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$thread,body:$body}){clientMutationId}}"
REPLY_IN = "mutation($thread:ID!,$body:String!,$review:ID!){addPullRequestReviewThreadReply(input:{pullRequestReviewId:$review,pullRequestReviewThreadId:$thread,body:$body}){clientMutationId}}"
SET_RESOLVED = "mutation($id:ID!){%s(input:{threadId:$id}){thread{isResolved}}}"
VIEWED = """query($owner:String!,$name:String!,$number:Int!,$endCursor:String){repository(owner:$owner,name:$name){
pullRequest(number:$number){headRefOid files(first:100,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{path viewerViewedState}}}}}"""
SET_VIEWED = "mutation($id:ID!,$path:String!){%s(input:{pullRequestId:$id,path:$path}){clientMutationId}}"
RECENT = "number,title,author,state,isDraft,headRefName,headRefOid,baseRefName,body,files,mergeCommit,updatedAt"
READ = "title,author,state,isDraft,headRefName,baseRefName,body"


def summary(repo: dict, pr: dict) -> PullRequest:
    return PullRequest(repo=repo["name"], number=pr["number"], title=diff.shown(pr["title"]), author=pr["author"]["login"],
                       tickets=tickets((pr["title"], pr["headRefName"], pr["body"]), repo["ticket"]), head=pr["headRefOid"], base=pr["baseRefName"], branch=pr["headRefName"],
                       state=pr["state"].lower(), draft=pr["isDraft"], review=(pr["reviewDecision"] or "").lower(),
                       updated=pr["updatedAt"], created=pr["createdAt"], url=pr["url"], size=pr.get("additions", 0) + pr.get("deletions", 0))


SEARCH = """query($q:String!,$after:String%s){search(query:$q,type:ISSUE,first:50,after:$after){pageInfo{hasNextPage endCursor} nodes{... on PullRequest{
number title author{login} headRefName headRefOid baseRefName state isDraft updatedAt createdAt reviewDecision body url additions deletions repository{nameWithOwner} %s}}}}"""
ASKED = "timelineItems(itemTypes:REVIEW_REQUESTED_EVENT,last:20){nodes{... on ReviewRequestedEvent{createdAt actor{login} requestedReviewer{... on User{login}}}}}"
MINE = "reviews(author:$me,last:20){nodes{state submittedAt commit{oid}}}"
PUSHED = " commits(last:30){nodes{commit{oid committedDate}}}"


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
                  comments=[Comment(author=_who(c), body=c["body"], created=stamp(c["createdAt"])) for c in comments])


def described(pr: dict, by_name: dict) -> PullRequest:
    repo = by_name[pr["repository"]["nameWithOwner"].lower()]
    return summary(repo, {**pr, "author": pr["author"] or {"login": "ghost"}})


def asked(pr: dict, by_name: dict, me: str) -> ReviewRequest:
    events = pr["timelineItems"]["nodes"]
    mine = [e for e in events if (e["requestedReviewer"] or {}).get("login") == me] or events
    last = mine[-1] if mine else {"createdAt": pr["createdAt"], "actor": None}
    return ReviewRequest(pr=described(pr, by_name), asked_by=(last["actor"] or {}).get("login", ""), asked_at=stamp(last["createdAt"]))


def my_review(pr: dict, by_name: dict) -> Review | None:
    mine = [r for r in pr["reviews"]["nodes"] if r["submittedAt"]]
    if not mine:
        return None
    decided = [r["state"] for r in mine if r["state"] in ("APPROVED", "CHANGES_REQUESTED")]
    seen, at = (mine[-1]["commit"] or {}).get("oid"), stamp(mine[-1]["submittedAt"])
    commits = [n["commit"] for n in pr.get("commits", {"nodes": []})["nodes"]]
    ids = [c["oid"] for c in commits]
    newer = [] if seen == pr["headRefOid"] else commits[ids.index(seen) + 1:] if seen in ids else [c for c in commits if stamp(c["committedDate"]) > at]
    return Review(pr=described(pr, by_name), decision=decided[-1] if decided else mine[-1]["state"], head=seen, times=[stamp(r["submittedAt"]) for r in mine],
                  commits=len(newer), pushed=stamp(newer[-1]["committedDate"]) if newer else 0)


def recent(pr: dict) -> RecentPull:
    return RecentPull(number=pr.get("number", 0), title=pr["title"], author=pr["author"]["login"], state="draft" if pr["isDraft"] and pr["state"] == "OPEN" else pr["state"].lower(),
                      branch=pr["headRefName"], head=pr.get("headRefOid", ""), base=pr["baseRefName"], body=pr["body"] or "",
                      files=[f["path"] for f in pr.get("files") or []], merged_as=(pr.get("mergeCommit") or {}).get("oid", ""), updated=pr.get("updatedAt", ""))


class GitHub(Origin):
    name = "GitHub"
    features = Features(pulls=True, approve=True, request_changes=True, line_ranges=True, draft_state=True, decision=True, checks=True, required_checks=True,
                        merge_state=True, labels=True, resolved=True, outdated=True, waiting=True, reviewed=True, pictures=True, viewed=True, resolve=True, conversation=True, reply=True, shared_notes=True)

    posting = "All comments together"
    kept = "Signed in with the GitHub CLI. BReview does not keep your password or token."

    def __init__(self, connection: Connection = Connection("github", HOME)):
        self.connection, self.login = connection, ""
        if connection.server != HOME:
            self.name, self.features = "GitHub Enterprise", replace(self.features, pictures=False)

    @staticmethod
    def accounts(server: str) -> list[str]:
        try:
            found = json.loads(localgit.run("gh", "auth", "status", "--hostname", server, "--json", "hosts"))["hosts"].get(server, [])
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError):
            return []
        return list(dict.fromkeys(one["login"] for one in sorted(found, key=lambda one: not one["active"]) if one["state"] == "success"))

    @property
    def site(self) -> str:
        return f"https://{self.connection.server}"

    def token(self) -> str:
        who = ("--user", self.connection.account) if self.connection.account else ()
        return localgit.run("gh", "auth", "token", "--hostname", self.connection.server, *who, timeout=15).strip()

    def env(self) -> dict:
        """Another account than the active one gets its token for this one command, so the account of the whole Mac never changes."""
        server = self.connection.server
        kind = "GH_TOKEN" if server == HOME or server.endswith(".ghe.com") else "GH_ENTERPRISE_TOKEN"
        return {**os.environ, "GH_HOST": server, **({kind: self.token()} if self.connection.account else {})}

    def gh(self, *args, **more) -> str:
        return localgit.run("gh", *args, env=self.env(), **more)

    def checked(self, path: str) -> str:
        """gh takes a third part as another server and would send it the token of this one."""
        if not NAME.fullmatch(path):
            raise RuntimeError(f"{path} is not a repository on {self.name}")
        return path

    def path(self, repo: dict) -> str:
        return self.checked(super().path(repo))

    def lookup(self, path: str) -> tuple[str, bool]:
        try:
            found = json.loads(self.gh("repo", "view", self.checked(path), "--json", "nameWithOwner,visibility", timeout=20))
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            if isinstance(error, subprocess.TimeoutExpired) or UNREACHED.search(str(error)):
                raise Silent(f"{self.connection.server} did not answer") from None
            raise
        return self.checked(found["nameWithOwner"]), found["visibility"] == "PUBLIC"

    def clone_url(self, repo: dict) -> str:
        return f"{self.site}/{self.path(repo)}.git"

    def git_auth(self, repo: dict) -> list[tuple[str, str]]:
        """The empty one first switches off the helpers of the reviewer's own git."""
        return [("credential.helper", ""), ("credential.helper", "!gh auth git-credential")]

    def signed_in(self) -> bool:
        try:
            self.token()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return False
        return True

    def setup_steps(self) -> list[dict]:
        return [
            {"title": "Install the GitHub CLI", "about": platforms.here().how_to_install, "command": platforms.here().installs.get("gh", ""), "check": lambda: bool(shutil.which("gh")), "link": "https://cli.github.com"},
            {"title": f"Sign in to {self.name}", "about": "It opens your browser. Your SSH keys stay as they are.", "command": f"gh auth login --hostname {self.connection.server} --git-protocol ssh --skip-ssh-key --web", "check": self.signed_in, "link": ""},
        ]

    def viewer(self) -> str:
        self.login = self.login or self.gh("api", "user", "--jq", ".login").strip()
        return self.login

    def head_ref(self, number: int, head: str) -> str:
        return f"refs/pull/{number}/head"

    def parse_link(self, link: str) -> tuple[str, int] | None:
        found = LINK.match(link.removeprefix(self.site)) if link.startswith(self.site) else None
        home = "" if self.connection.server == HOME else f"{self.connection.server}/"
        return (home + found[1], int(found[2])) if found else None

    def pull_url(self, repo: dict, number: int) -> str:
        return f"{self.site}/{self.path(repo)}/pull/{number}"

    def open_prs(self, repo: dict) -> list[PullRequest]:
        out = self.gh("pr", "list", "-R", self.path(repo), "--state", "open", "--limit", 200, "--json", FIELDS)
        return [summary(repo, pr) for pr in json.loads(out)]

    def one_pr(self, repo: dict, number: int) -> PullRequest:
        return summary(repo, json.loads(self.gh("pr", "view", number, "-R", self.path(repo), "--json", FIELDS)))

    def overview(self, repo: dict, number: int) -> dict:
        pr = json.loads(self.gh("pr", "view", number, "-R", self.path(repo), "--json", "title,body,author,state,isDraft,baseRefName,headRefName,commits,comments,reviews"))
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
        owner, name = self.path(repo).split("/")
        out = self.gh("api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}")
        return json.loads(out)["data"]["repository"]["pullRequest"]

    def description(self, repo: dict, number: int) -> Description:
        found = self.ask_about(ABOUT, repo, number)
        return Description(author=_who(found), body=found["body"], created=stamp(found["createdAt"]), edited=bool(found["lastEditedAt"]), url=found["url"])

    def set_resolved(self, repo: dict, number: int, thread: str, on: bool):
        change = SET_RESOLVED % ("resolveReviewThread" if on else "unresolveReviewThread")
        self.gh("api", "graphql", "-f", f"query={change}", "-f", f"id={thread}")

    def conversation(self, repo: dict, number: int) -> list[Remark]:
        found = self.ask_about(TALK, repo, number)
        said = [(c, "", c["createdAt"]) for c in found["comments"]["nodes"] if not c["isMinimized"]]
        said += [(r, r["state"].lower(), r["submittedAt"] or r["createdAt"]) for r in found["reviews"]["nodes"] if r["state"] != "PENDING" and (r["body"] or r["state"] != "COMMENTED")]
        return sorted((Remark(id=c["id"], author=_who(c), bot=(c["author"] or {}).get("__typename") == "Bot", verdict=verdict, body=c["body"], created=stamp(at), url=c["url"])
                       for c, verdict, at in said), key=lambda r: r.created)

    def comment(self, repo: dict, number: int, body: str):
        self.gh("api", f"repos/{self.path(repo)}/issues/{number}/comments", "--method", "POST", "--input", "-", send=json.dumps({"body": body}).encode())

    def reply(self, repo: dict, number: int, thread: str, body: str):
        self.gh("api", "graphql", "-f", f"query={REPLY}", "-f", f"thread={thread}", "-f", f"body={body}")

    def viewed(self, repo: dict, number: int) -> tuple[str, set[str]]:
        owner, name = self.path(repo).split("/")
        out = self.gh("api", "graphql", "--paginate", "-f", f"query={VIEWED}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}",
                      "--jq", '.data.repository.pullRequest | [.headRefOid, [.files.nodes[] | select(.viewerViewedState == "VIEWED") | .path]] | @json')
        pages = [json.loads(line) for line in out.split("\n") if line]
        heads = {head for head, _ in pages}
        return heads.pop() if len(heads) == 1 else "", {path for _, paths in pages for path in paths}

    def set_viewed(self, repo: dict, number: int, head: str, path: str, on: bool):
        change = SET_VIEWED % ("markFileAsViewed" if on else "unmarkFileAsViewed")
        node, now = self.gh("api", f"repos/{self.path(repo)}/pulls/{number}", "--jq", '.node_id + " " + .head.sha').split()
        if on and now != head:
            raise RuntimeError("the pull request has new commits, so open it again first")
        self.gh("api", "graphql", "-f", f"query={change}", "-f", f"id={node}", "-f", f"path={path}")

    def own_comments(self, repo: dict, number: int) -> list[OwnComment]:
        out = self.gh("api", f"repos/{self.path(repo)}/pulls/{number}/comments?per_page=100", "--paginate", "--jq",
                            ".[] | select(.in_reply_to_id == null) | {path, side, body, author: .user.login, lines: [.line, .original_line]} | @json")
        me = self.viewer()
        return [OwnComment(**{**c, "side": "old" if c["side"] == "LEFT" else "new"}) for c in map(json.loads, out.splitlines()) if c["author"] == me]

    def submit(self, repo: dict, number: int, review: dict) -> ReviewResult:
        """Posts one review in a single call - comments, body and verdict all succeed or fail together on GitHub.
        `ids` is every draft_id the caller passed in (anchored or folded into the body text); each gets the same outcome."""
        ids = [c["draft_id"] for c in review["comments"]] + list(review.get("folded", [])) + [r["draft_id"] for r in review.get("replies", [])]
        wordless = review["comments"] and review["verdict"] == "comment" or review["verdict"] == "request_changes"
        payload = {"commit_id": review["head"], "event": EVENTS[review["verdict"]], "body": review["body"] or (BELOW if wordless else ""),
                   "comments": [{"path": c["path"], "body": c["body"], "side": "LEFT" if c["side"] == "old" else "RIGHT",
                                 **({"start_line": c["first"], "start_side": "LEFT" if c["side"] == "old" else "RIGHT"} if c["first"] < c["last"] else {}),
                                 "line": c["last"]} for c in review["comments"]]}
        if review.get("replies"):
            return self.submit_with_replies(f"repos/{self.path(repo)}/pulls/{number}/reviews", payload, review, ids)
        try:
            done = subprocess.run(["gh", "api", f"repos/{self.path(repo)}/pulls/{number}/reviews", "--method", "POST", "--input", "-"],
                                  input=json.dumps(payload).encode(), capture_output=True, timeout=60, env=self.env())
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

    def submit_with_replies(self, reviews: str, payload: dict, review: dict, ids: list[int]) -> ReviewResult:
        """GitHub takes a reply only into a review that is still pending. Nobody sees any of it before the last step."""
        verdict, sent = {k: payload.pop(k) for k in ("event", "body")}, json.dumps
        result = lambda outcome, error: ReviewResult(url="", comments={i: outcome for i in ids}, body=outcome, verdict=outcome, error=error)
        pending, last = None, False
        try:
            pending = json.loads(self.gh("api", reviews, "--method", "POST", "--input", "-", send=sent(payload).encode()))
            for reply in review["replies"]:
                self.gh("api", "graphql", "-f", f"query={REPLY_IN}", "-f", f"review={pending['node_id']}", "-f", f"thread={reply['thread']}", "-f", f"body={reply['body']}")
            last = True
            done = json.loads(self.gh("api", f"{reviews}/{pending['id']}/events", "--method", "POST", "--input", "-", send=sent(verdict).encode()))
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            silent = not isinstance(error, RuntimeError) or bool(UNREACHED.search(str(error)))
            if last and silent:
                return result("unknown", f"Timed out waiting for {self.name}; it may still have received the review")
            why = f"{self.name} did not answer" if silent else f"{self.name} refused the review: {str(error).removeprefix('gh: ')}"
            return result("failed", why + self.withdrawn(reviews, pending, silent))
        return ReviewResult(url=done.get("html_url", ""), comments={i: "posted" for i in ids}, body="posted" if review["body"] else "skipped", verdict="posted")

    def withdrawn(self, reviews: str, pending: dict | None, silent: bool) -> str:
        left = f". Some of it may still be pending on {self.name}. Delete it there before you try again"
        if not pending:
            return left if silent else ""
        try:
            self.gh("api", f"{reviews}/{pending['id']}", "--method", "DELETE")
        except (RuntimeError, OSError, KeyError, subprocess.SubprocessError):
            return left
        return ""

    def recent_prs(self, repo: dict, live: int, merged: int) -> list[RecentPull]:
        def ask(state, most):
            return json.loads(self.gh("pr", "list", "-R", self.path(repo), "--state", state, "--limit", most, "--json", RECENT))
        with ThreadPoolExecutor(2) as pool:
            now, before = pool.submit(ask, "open", live), pool.submit(ask, "merged", merged)
            return [recent(pr) for pr in now.result() + before.result()]

    def read_pr(self, repo: dict, number: int) -> tuple[RecentPull, str]:
        with ThreadPoolExecutor(2) as pool:
            view = pool.submit(self.gh, "pr", "view", number, "-R", self.path(repo), "--json", READ)
            patch = pool.submit(self.gh, "pr", "diff", number, "-R", self.path(repo), "--color", "never")
            pr = recent(json.loads(view.result()))
            try:
                return pr, patch.result()
            except RuntimeError as error:
                return pr, f"Not available: {error}"

    def status(self, repo: dict, number: int) -> tuple[Status, Seen]:
        return github_status.one(self, repo, number)

    def statuses(self, repo: dict) -> dict[int, Seen]:
        return github_status.many(self, repo)

    def search(self, repos: list[dict], wanted: str, fields: str, me: str = "", since: float = 0) -> list[dict]:
        """Pull requests in these repositories, newest change first, back to the given time."""
        query, found, after = " ".join(("is:pr", wanted, "sort:updated-desc", *(f"repo:{self.path(r)}" for r in repos))), [], None
        for _ in range(10):
            where = [part for name, value in (("after", after), ("me", me)) if value for part in ("-f", f"{name}={value}")]
            page = json.loads(self.gh("api", "graphql", "-f", f"query={SEARCH % (',$me:String!' if me else '', fields)}", "-f", f"q={query}", *where))["data"]["search"]
            found += [p for p in page["nodes"] if p]
            if not page["pageInfo"]["hasNextPage"] or found and since and stamp(found[-1]["updatedAt"]) < since:
                break
            after = page["pageInfo"]["endCursor"]
        return found

    def waiting_for(self, repos: list[dict]) -> list[ReviewRequest]:
        by_name = {self.path(r).lower(): r for r in repos}
        return [asked(p, by_name, self.viewer()) for p in self.search(repos, "is:open draft:false review-requested:@me", ASKED)]

    def reviewed_by(self, repos: list[dict], me: str, since: float, live: bool) -> list[Review]:
        """Only open pull requests come with their commits, because those are slow to get."""
        by_name = {self.path(r).lower(): r for r in repos}
        found = self.search(repos, f"is:{'open' if live else 'closed'} reviewed-by:@me -author:@me", MINE + (PUSHED if live else ""), me, since)
        return [r for p in found if (r := my_review(p, by_name))]

    def my_reviews(self, repos: list[dict]) -> list[Review]:
        """Every open pull request the user reviewed, without its commits."""
        if not repos:
            return []
        by_name = {self.path(r).lower(): r for r in repos}
        found = self.search(repos, "is:open reviewed-by:@me -author:@me", MINE, self.viewer())
        return [r for p in found if (r := my_review(p, by_name))]

    def picture(self, login: str) -> bytes:
        address = json.loads(self.gh("api", f"users/{login}"))["avatar_url"]
        if not address.startswith(PICTURES):
            raise ValueError("Unexpected picture address")
        with urllib.request.urlopen(f"{address}{'&' if '?' in address else '?'}s=64", timeout=10) as reply:
            return reply.read(LARGEST_PICTURE + 1)
