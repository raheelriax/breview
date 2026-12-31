"""GitHub access through the signed-in `gh` CLI, and the service's own bare clones."""
import json, re, subprocess
from datetime import datetime
from pathlib import Path

import localgit
from github import diff
from github.posting import EVENTS

FIELDS = "number,title,author,headRefName,headRefOid,baseRefName,state,isDraft,updatedAt,createdAt,reviewDecision,body,url,additions,deletions"
THREADS = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){
pullRequest(number:$number){reviewThreads(first:100){totalCount nodes{isResolved isOutdated path line diffSide
comments(first:30){nodes{author{login} createdAt body}}}}}}}"""


def tickets(pr: dict, pattern: str) -> list[str]:
    for text in (pr["title"], pr["headRefName"], pr["body"] or ""):
        found = [t.upper() for t in re.findall(pattern, text, flags=re.I)]
        real = list(dict.fromkeys(t for t in found if not re.search(r"-0+$", t)))
        if real:
            return real
    return []


def summary(repo: dict, pr: dict) -> dict:
    return {"repo": repo["name"], "number": pr["number"], "title": diff.shown(pr["title"]), "author": pr["author"]["login"],
            "tickets": tickets(pr, repo["ticket"]), "head": pr["headRefOid"], "base": pr["baseRefName"], "branch": pr["headRefName"],
            "state": pr["state"].lower(), "draft": pr["isDraft"], "review": (pr["reviewDecision"] or "").lower(),
            "updated": pr["updatedAt"], "created": pr["createdAt"], "url": pr["url"], "size": pr.get("additions", 0) + pr.get("deletions", 0)}


def open_prs(repo: dict) -> list[dict]:
    out = localgit.run("gh", "pr", "list", "-R", repo["name"], "--state", "open", "--limit", 200, "--json", FIELDS)
    return [summary(repo, pr) for pr in json.loads(out)]


def one_pr(repo: dict, number: int) -> dict:
    return summary(repo, json.loads(localgit.run("gh", "pr", "view", number, "-R", repo["name"], "--json", FIELDS)))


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


def _stamp(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def described(pr: dict, by_name: dict) -> dict:
    repo = by_name[pr["repository"]["nameWithOwner"].lower()]
    return summary(repo, {**pr, "author": pr["author"] or {"login": "ghost"}})


def asked(pr: dict, by_name: dict, me: str) -> dict:
    events = pr["timelineItems"]["nodes"]
    mine = [e for e in events if (e["requestedReviewer"] or {}).get("login") == me] or events
    last = mine[-1] if mine else {"createdAt": pr["createdAt"], "actor": None}
    return {"pr": described(pr, by_name), "asked_by": (last["actor"] or {}).get("login", ""), "asked_at": _stamp(last["createdAt"])}


def my_review(pr: dict, by_name: dict) -> dict | None:
    mine = [r for r in pr["reviews"]["nodes"] if r["submittedAt"]]
    if not mine:
        return None
    decided = [r["state"] for r in mine if r["state"] in ("APPROVED", "CHANGES_REQUESTED")]
    seen, at = (mine[-1]["commit"] or {}).get("oid"), _stamp(mine[-1]["submittedAt"])
    commits = [n["commit"] for n in pr.get("commits", {"nodes": []})["nodes"]]
    ids = [c["oid"] for c in commits]
    newer = [] if seen == pr["headRefOid"] else commits[ids.index(seen) + 1:] if seen in ids else [c for c in commits if _stamp(c["committedDate"]) > at]
    return {"pr": described(pr, by_name), "decision": decided[-1] if decided else mine[-1]["state"], "head": seen, "times": [_stamp(r["submittedAt"]) for r in mine],
            "commits": len(newer), "pushed": _stamp(newer[-1]["committedDate"]) if newer else 0}


def waiting_for(repos: list[dict]) -> list[dict]:
    by_name = {r["name"].lower(): r for r in repos}
    return [asked(p, by_name, viewer(repos[0])) for p in search(repos, "is:open draft:false review-requested:@me", ASKED)]


def reviewed_by(repos: list[dict], me: str, since: float, live: bool) -> list[dict]:
    """Only open pull requests come with their commits, because those are slow to get."""
    by_name = {r["name"].lower(): r for r in repos}
    found = search(repos, f"is:{'open' if live else 'closed'} reviewed-by:@me -author:@me", MINE + (PUSHED if live else ""), me, since)
    return [r for p in found if (r := my_review(p, by_name))]


def my_reviews(repos: list[dict]) -> list[dict]:
    """Every open pull request the user reviewed, without its commits."""
    if not repos:
        return []
    by_name = {r["name"].lower(): r for r in repos}
    found = search(repos, "is:open reviewed-by:@me -author:@me", MINE, viewer(repos[0]))
    return [r for p in found if (r := my_review(p, by_name))]


def overview(repo: dict, number: int) -> dict:
    """What a pull request says about itself, for the agent: description, commits and what people wrote."""
    pr = json.loads(localgit.run("gh", "pr", "view", number, "-R", repo["name"], "--json", "title,body,author,state,isDraft,baseRefName,headRefName,commits,comments,reviews"))
    who = lambda item: (item.get("author") or {}).get("login", "ghost")
    lines = [{"path": t["path"], "line": t["line"], "resolved": t["resolved"], "comments": [f"{c['author']}: {c['body'][:1000]}" for c in t["comments"]]}
             for t in threads(repo, number)[0]]
    return {"title": pr["title"], "author": who(pr), "state": "draft" if pr["isDraft"] else pr["state"].lower(), "branch": pr["headRefName"], "base": pr["baseRefName"], "description": (pr["body"] or "")[:12000],
            "commits": [c["messageHeadline"] for c in pr["commits"]][-60:],
            "comments": [f"{who(c)}: {c['body'][:1000]}" for c in [*pr["comments"], *pr["reviews"]] if c["body"]][-30:], "comments on lines": lines[-40:]}


def threads(repo: dict, number: int) -> tuple[list[dict], int]:
    owner, name = repo["name"].split("/")
    out = localgit.run("gh", "api", "graphql", "-f", f"query={THREADS}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}")
    found = json.loads(out)["data"]["repository"]["pullRequest"]["reviewThreads"]
    return [{"path": t["path"], "line": t["line"], "side": "old" if t["diffSide"] == "LEFT" else "new", "resolved": t["isResolved"], "outdated": t["isOutdated"],
             "comments": [{"author": (c["author"] or {}).get("login", "ghost"), "body": c["body"],
                           "created": datetime.fromisoformat(c["createdAt"].replace("Z", "+00:00")).timestamp()} for c in t["comments"]["nodes"]]}
            for t in found["nodes"]], found["totalCount"]


def bare_clone(repo: dict, cache: Path) -> Path:
    path = cache / "repos" / f"{repo['name']}.git"
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    url, local = f"https://github.com/{repo['name']}.git", repo.get("path")
    localgit.run("git", "clone", "-q", "--bare", "--", Path(local).expanduser() if local else url, partial, timeout=900)
    localgit.run("git", "-C", partial, "remote", "set-url", "origin", url)
    partial.rename(path)
    return path


def fetch(clone: Path, *refs: str):
    localgit.run("git", "-C", clone, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", "fetch", "-q", "--no-tags", "origin", *refs, timeout=300)


def git_auth(repo: dict) -> list[tuple[str, str]]:
    """Ordered `-c key=value` pairs: reset any configured credential helper, then set gh's own."""
    return [("credential.helper", ""), ("credential.helper", "!gh auth git-credential")]


def patch(clone: Path, repo: dict, pr: dict) -> tuple[str, str]:
    head, base = f"refs/review/{pr['number']}/head", f"refs/review/{pr['number']}/base"
    config = [a for k, v in git_auth(repo) for a in ("-c", f"{k}={v}")]
    localgit.run("git", "-C", clone, *config, "fetch", "-q", "--no-tags",
                 "origin", f"+refs/pull/{pr['number']}/head:{head}", f"+refs/heads/{pr['base']}:{base}", timeout=300)
    return localgit.stored_patch(clone, pr["number"])


_viewer_cache: dict[str, str] = {}


def viewer(repo: dict | None = None) -> str:
    """Cached on the repo's key, never on the dict itself - a dict can't be a cache key."""
    key = repo["name"] if repo else ""
    if key not in _viewer_cache:
        _viewer_cache[key] = localgit.run("gh", "api", "user", "--jq", ".login").strip()
    return _viewer_cache[key]


def lookup(name: str) -> tuple[str, str]:
    found = json.loads(localgit.run("gh", "repo", "view", name, "--json", "nameWithOwner,visibility"))
    return found["nameWithOwner"], found["visibility"]


def identify(folder: Path) -> tuple[str, str]:
    found = json.loads(localgit.run("gh", "repo", "view", "--json", "nameWithOwner,visibility", cwd=folder))
    return found["nameWithOwner"], found["visibility"]


def own_comments(repo: dict, number: int) -> list[dict]:
    """The reviewer's own comments on lines of a pull request, without replies. Side is the host-neutral old/new."""
    out = localgit.run("gh", "api", f"repos/{repo['name']}/pulls/{number}/comments?per_page=100", "--paginate", "--jq",
                        ".[] | select(.in_reply_to_id == null) | {path, side, body, author: .user.login, lines: [.line, .original_line]} | @json")
    me = viewer(repo)
    return [{**c, "side": "old" if c["side"] == "LEFT" else "new"} for c in map(json.loads, out.splitlines()) if c["author"] == me]


def submit(repo: dict, number: int, review: dict) -> dict:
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
        return {"url": None, "comments": {i: "unknown" for i in ids}, "body": "unknown", "verdict": "unknown",
                "error": "Timed out waiting for GitHub; it may still have received the review"}
    try:
        reply = json.loads(done.stdout or b"{}")
    except json.JSONDecodeError:
        reply = {}
    if done.returncode:
        reasons = [e if isinstance(e, str) else e.get("message", "") for e in reply.get("errors", [])]
        error = "GitHub refused the review: " + ("; ".join(filter(None, reasons)) or reply.get("message") or done.stderr.decode()[-200:].strip())
        return {"url": None, "comments": {i: "failed" for i in ids}, "body": "failed", "verdict": "failed", "error": error}
    return {"url": reply.get("html_url", ""), "comments": {i: "posted" for i in ids},
            "body": "posted" if review["body"] else "skipped", "verdict": "posted", "error": None}
