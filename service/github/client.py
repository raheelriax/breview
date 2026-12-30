"""GitHub access through the signed-in `gh` CLI, and the service's own bare clones."""
import json, re, subprocess
from datetime import datetime
from functools import cache
from pathlib import Path

from github import diff


FIELDS = "number,title,author,headRefName,headRefOid,baseRefName,state,isDraft,updatedAt,createdAt,reviewDecision,body,url,additions,deletions"
THREADS = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){
pullRequest(number:$number){reviewThreads(first:100){totalCount nodes{isResolved isOutdated path line diffSide
comments(first:30){nodes{author{login} createdAt body}}}}}}}"""


def run(*args, timeout=120, env=None, send=None, cwd=None) -> str:
    done = subprocess.run([str(a) for a in args], capture_output=True, timeout=timeout, env=env, input=send, cwd=cwd)
    if done.returncode:
        raise RuntimeError(done.stderr.decode(errors="replace").strip().split("\n")[-1] or f"{args[0]} failed")
    return done.stdout.decode(errors="replace")


def tickets(pr: dict, pattern: str) -> list[str]:
    for text in (pr["title"], pr["headRefName"], pr["body"] or ""):
        found = [t.upper() for t in re.findall(pattern, text, flags=re.I)]
        real = list(dict.fromkeys(t for t in found if not re.search(r"-0+$", t)))
        if real:
            return real
    return []


def summary(repo: dict, pr: dict) -> dict:
    return {"repo": repo["name"], "number": pr["number"], "title": shown(pr["title"]), "author": pr["author"]["login"],
            "tickets": tickets(pr, repo["ticket"]), "head": pr["headRefOid"], "base": pr["baseRefName"], "branch": pr["headRefName"],
            "state": pr["state"].lower(), "draft": pr["isDraft"], "review": (pr["reviewDecision"] or "").lower(),
            "updated": pr["updatedAt"], "created": pr["createdAt"], "url": pr["url"], "size": pr.get("additions", 0) + pr.get("deletions", 0)}


def open_prs(repo: dict) -> list[dict]:
    out = run("gh", "pr", "list", "-R", repo["name"], "--state", "open", "--limit", 200, "--json", FIELDS)
    return [summary(repo, pr) for pr in json.loads(out)]


def one_pr(repo: dict, number: int) -> dict:
    return summary(repo, json.loads(run("gh", "pr", "view", number, "-R", repo["name"], "--json", FIELDS)))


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
        page = json.loads(run("gh", "api", "graphql", "-f", f"query={SEARCH % (',$me:String!' if me else '', fields)}", "-f", f"q={query}", *where))["data"]["search"]
        found += [p for p in page["nodes"] if p]
        if not page["pageInfo"]["hasNextPage"] or found and since and datetime.fromisoformat(found[-1]["updatedAt"].replace("Z", "+00:00")).timestamp() < since:
            break
        after = page["pageInfo"]["endCursor"]
    return found


def waiting_for(repos: list[dict]) -> list[dict]:
    return search(repos, "is:open draft:false review-requested:@me", ASKED)


def reviewed_by(repos: list[dict], me: str, since: float, live: bool) -> list[dict]:
    """Only open pull requests come with their commits, because those are slow to get."""
    return search(repos, f"is:{'open' if live else 'closed'} reviewed-by:@me -author:@me", MINE + (PUSHED if live else ""), me, since)


def my_reviews(repos: list[dict]) -> list[dict]:
    """Every open pull request the user reviewed, without its commits."""
    return search(repos, "is:open reviewed-by:@me -author:@me", MINE, viewer()) if repos else []


def overview(repo: dict, number: int) -> dict:
    """What a pull request says about itself, for the agent: description, commits and what people wrote."""
    pr = json.loads(run("gh", "pr", "view", number, "-R", repo["name"], "--json", "title,body,author,state,isDraft,baseRefName,headRefName,commits,comments,reviews"))
    who = lambda item: (item.get("author") or {}).get("login", "ghost")
    lines = [{"path": t["path"], "line": t["line"], "resolved": t["resolved"], "comments": [f"{c['author']}: {c['body'][:1000]}" for c in t["comments"]]}
             for t in threads(repo, number)[0]]
    return {"title": pr["title"], "author": who(pr), "state": "draft" if pr["isDraft"] else pr["state"].lower(), "branch": pr["headRefName"], "base": pr["baseRefName"], "description": (pr["body"] or "")[:12000],
            "commits": [c["messageHeadline"] for c in pr["commits"]][-60:],
            "comments": [f"{who(c)}: {c['body'][:1000]}" for c in [*pr["comments"], *pr["reviews"]] if c["body"]][-30:], "comments on lines": lines[-40:]}


def commits_between(clone: Path, old: str, new: str) -> int:
    """0 when it cannot be told, such as after a force-push."""
    if old == new:
        return 0
    done = subprocess.run(["git", "-C", str(clone), "rev-list", "--count", f"{old}..{new}"], capture_output=True, text=True, timeout=30)
    kept = subprocess.run(["git", "-C", str(clone), "merge-base", "--is-ancestor", old, new], capture_output=True, timeout=30).returncode == 0
    return int(done.stdout) if kept and done.returncode == 0 else 0


def threads(repo: dict, number: int) -> tuple[list[dict], int]:
    owner, name = repo["name"].split("/")
    out = run("gh", "api", "graphql", "-f", f"query={THREADS}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}")
    found = json.loads(out)["data"]["repository"]["pullRequest"]["reviewThreads"]
    return [{"path": t["path"], "line": t["line"], "side": t["diffSide"], "resolved": t["isResolved"], "outdated": t["isOutdated"],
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
    run("git", "clone", "-q", "--bare", "--", Path(local).expanduser() if local else url, partial, timeout=900)
    run("git", "-C", partial, "remote", "set-url", "origin", url)
    partial.rename(path)
    return path


def fetch(clone: Path, *refs: str):
    run("git", "-C", clone, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", "fetch", "-q", "--no-tags", "origin", *refs, timeout=300)


def patch(clone: Path, pr: dict) -> tuple[str, str]:
    head, base = f"refs/review/{pr['number']}/head", f"refs/review/{pr['number']}/base"
    fetch(clone, f"+refs/pull/{pr['number']}/head:{head}", f"+refs/heads/{pr['base']}:{base}")
    return stored_patch(clone, pr["number"])


def stored_patch(clone: Path, number: int) -> tuple[str, str]:
    command = ("git", "-C", clone, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--submodule=short", "-M")
    span = f"refs/review/{number}/base...refs/review/{number}/head"
    return run(*command, "--raw", "--no-abbrev", "-z", span), run(*command, "--patch", span)


def changed(clone: Path, number: int) -> set:
    span = f"refs/review/{number}/base...refs/review/{number}/head"
    return set(run("git", "-C", clone, "diff", "--name-only", "-z", span).split("\0")) - {""}


def tree(clone: Path, number: int) -> tuple[str, dict]:
    """The pull request's head commit and the content ID of every file in it."""
    head = run("git", "-C", clone, "rev-parse", f"refs/review/{number}/head").strip()
    entries = (line.split("\t", 1) for line in run("git", "-C", clone, "ls-tree", "-r", "-z", head).split("\0") if line)
    return head, {path: meta.split(" ")[2] for meta, path in entries}


def changes(clone: Path, number: int, paths: list[str]) -> tuple[str, str]:
    """The names of all changed files, and the full diff of the given ones."""
    command = ("git", "-C", clone, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "-M")
    span = f"refs/review/{number}/base...refs/review/{number}/head"
    literal = [f":(literal){p}" for p in paths]
    return run(*command, "--name-status", span), run(*command, "--patch", span, "--", *literal) if paths else ""


@cache
def viewer() -> str:
    return run("gh", "api", "user", "--jq", ".login").strip()


def lookup(name: str) -> tuple[str, str]:
    found = json.loads(run("gh", "repo", "view", name, "--json", "nameWithOwner,visibility"))
    return found["nameWithOwner"], found["visibility"]


def identify(folder: Path) -> tuple[str, str]:
    found = json.loads(run("gh", "repo", "view", "--json", "nameWithOwner,visibility", cwd=folder))
    return found["nameWithOwner"], found["visibility"]


def own_comments(repo: dict, number: int) -> list[dict]:
    """The reviewer's own comments on lines of a pull request, without replies."""
    out = run("gh", "api", f"repos/{repo['name']}/pulls/{number}/comments?per_page=100", "--paginate", "--jq",
              ".[] | select(.in_reply_to_id == null) | {path, side, body, author: .user.login, lines: [.line, .original_line]} | @json")
    me = viewer()
    return [c for c in map(json.loads, out.splitlines()) if c["author"] == me]


def shown(text: str) -> str:
    """Makes hidden and direction-changing characters visible."""
    return text.translate(diff.HIDDEN)


def submit(repo: dict, number: int, review: dict) -> str:
    """Posts one review and returns its address. Never retried, because a lost reply may still have been posted."""
    done = subprocess.run(["gh", "api", f"repos/{repo['name']}/pulls/{number}/reviews", "--method", "POST", "--input", "-"],
                          input=json.dumps(review).encode(), capture_output=True, timeout=60)
    try:
        reply = json.loads(done.stdout or b"{}")
    except json.JSONDecodeError:
        reply = {}
    if done.returncode:
        reasons = [e if isinstance(e, str) else e.get("message", "") for e in reply.get("errors", [])]
        raise RuntimeError("GitHub refused the review: " + ("; ".join(filter(None, reasons)) or reply.get("message") or done.stderr.decode()[-200:].strip()))
    return reply.get("html_url", "")
