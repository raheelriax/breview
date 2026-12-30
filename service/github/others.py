"""The repository's other pull requests, for the agent: a list, and a file per pull request with its description and diff."""
import hashlib, json, subprocess, threading, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from github import client

FIELDS = "number,title,author,state,isDraft,headRefName,headRefOid,baseRefName,body,files,mergeCommit,updatedAt"
OPEN, MERGED, KEPT, LONGEST, READ = 100, 30, 300, 200_000, 60_000
LOCKS, LISTED = defaultdict(threading.Lock), {}


def file_of(number: int) -> str:
    return f"pull-request-{number}.md"


def listed(repo: dict) -> list[dict]:
    def ask(state, most):
        return json.loads(client.run("gh", "pr", "list", "-R", repo["name"], "--state", state, "--limit", most, "--json", FIELDS))
    with ThreadPoolExecutor(2) as pool:
        live, merged = pool.submit(ask, "open", OPEN), pool.submit(ask, "merged", MERGED)
        return live.result() + merged.result()


def fetch(clone: Path, prs: list[dict]):
    live = [p for p in prs if p["state"] == "OPEN"]
    bases = {p["baseRefName"] for p in live} | {client.run("git", "-C", clone, "symbolic-ref", "--short", "HEAD").strip()}
    client.fetch(clone, *(f"+refs/pull/{p['number']}/head:refs/others/{p['number']}" for p in live), *(f"+refs/heads/{b}:refs/others/base/{b}" for b in bases))


def diff_of(clone: Path, pr: dict) -> str:
    if pr["state"] == "OPEN":
        span = (f"refs/others/base/{pr['baseRefName']}...{pr['headRefOid']}",)
    elif pr["mergeCommit"]:
        span = (f"{pr['mergeCommit']['oid']}^", pr["mergeCommit"]["oid"])
    else:
        return "Not available"
    try:
        text = client.run("git", "-C", clone, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--submodule=short", "-M", *span, "--")
    except RuntimeError:
        return "Not available"
    return text if len(text) <= LONGEST else text[:LONGEST] + "\n[cut here, more not shown]"


def state_of(pr: dict) -> str:
    return "draft" if pr["isDraft"] and pr["state"] == "OPEN" else pr["state"].lower()


def write(clone: Path, folder: Path, pr: dict):
    path, mark = folder / file_of(pr["number"]), hashlib.sha256(json.dumps(pr, sort_keys=True).encode()).hexdigest()
    if path.exists() and path.open(encoding="utf-8").readline().strip() == mark:
        return
    part = path.with_suffix(".part")
    part.write_text(f"{mark}\n# #{pr['number']} {pr['title']}\n{state_of(pr)}, by {pr['author']['login']}, {pr['headRefName']} into {pr['baseRefName']}, "
                    f"last change {pr['updatedAt']}\n\n## Description\n{(pr['body'] or '')[:12000]}\n\n## Diff\n{diff_of(clone, pr)}\n", encoding="utf-8")
    part.replace(path)


def refresh(repo: dict, clone: Path, folder: Path) -> list[dict]:
    with LOCKS[repo["name"]]:
        at, prs = LISTED.get(repo["name"], (0, []))
        if at and time.monotonic() - at < KEPT:
            return prs
        prs = listed(repo)
        fetch(clone, prs)
        folder.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda pr: write(clone, folder, pr), prs))
        for old in {p.name for p in folder.glob("*.md")} - {file_of(p["number"]) for p in prs}:
            (folder / old).unlink()
        LISTED[repo["name"]] = time.monotonic(), prs
        return prs


def lines(prs: list[dict], number: int, changed: set) -> list[str]:
    """Those that change the same files come first."""
    found = []
    for pr in prs:
        if pr["number"] != number:
            same = sorted(changed & {f["path"] for f in pr["files"] or []})
            shared = f" | also changes {', '.join(same[:8])}{f' and {len(same) - 8} more' if len(same) > 8 else ''}" if same else ""
            found.append((-len(same), pr["state"] != "OPEN", f"#{pr['number']} {state_of(pr)}, by {pr['author']['login']}: {pr['title']}{shared}"))
    return [line for *_, line in sorted(found, key=lambda f: f[:2])]


def gather(repo: dict, clone: Path, number: int, cache: Path) -> tuple[list[str], tuple]:
    """The other pull requests, one line each, and the folder with their files. Without a connection, those loaded last. No folder when there are none."""
    folder = cache.resolve() / "others" / repo["name"]
    try:
        prs = refresh(repo, clone, folder)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError):
        if repo["name"] not in LISTED:
            return [], ()
        prs = LISTED[repo["name"]][1]
    return lines(prs, number, client.changed(clone, number)), (folder,)


def read_one(repo: dict, number: int) -> str:
    """A pull request of another repository, without downloading that repository."""
    with ThreadPoolExecutor(2) as pool:
        view = pool.submit(client.run, "gh", "pr", "view", number, "-R", repo["name"], "--json", "title,author,state,isDraft,headRefName,baseRefName,body")
        patch = pool.submit(client.run, "gh", "pr", "diff", number, "-R", repo["name"], "--color", "never")
        pr = json.loads(view.result())
        try:
            text = patch.result()
        except RuntimeError as error:
            text = f"Not available: {error}"
    text = text if len(text) <= READ else text[:READ] + "\n[cut here, more not shown]"
    return (f"{repo['name']}#{number} {pr['title']}\n{state_of(pr)}, by {pr['author']['login']}, {pr['headRefName']} into {pr['baseRefName']}\n\n"
            f"Description:\n{(pr['body'] or '')[:12000]}\n\nDiff:\n{text}")
