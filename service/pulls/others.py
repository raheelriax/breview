"""The repository's other pull requests, as files the agent searches when it needs them: an index, and one per pull request."""
import hashlib, json, subprocess, threading, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import localgit
from pulls import diff
from hosts import get
from hosts.answers import RecentPull

LIVE = ("open", "draft")
OPEN, MERGED, KEPT, LONGEST, READ, MOST = 100, 30, 300, 200_000, 30_000, 8
INDEX = "index.md"
LOCKS, LISTED = defaultdict(threading.Lock), {}


def file_of(number: int) -> str:
    return f"pull-request-{number}.md"


def listed(repo: dict) -> list[RecentPull]:
    return get(repo).recent_prs(repo, OPEN, MERGED)


def fetch(repo: dict, clone: Path, prs: list[RecentPull]):
    host, live = get(repo), [p for p in prs if p.state in LIVE]
    bases = {p.base for p in live} | {localgit.run("git", "-C", clone, "symbolic-ref", "--short", "HEAD").strip()}
    heads = [f"+{ref}:refs/others/{p.number}" for p in live if (ref := host.head_ref(p.number, p.head))]
    host.fetch(repo, clone, *heads, *(f"+refs/heads/{b}:refs/others/base/{b}" for b in bases))


def diff_of(clone: Path, pr: RecentPull) -> str:
    if pr.state in LIVE:
        span = (f"refs/others/base/{pr.base}...{pr.head}",)
    elif pr.merged_as:
        span = (f"{pr.merged_as}^", pr.merged_as)
    else:
        return "Not available"
    try:
        text = localgit.run("git", "-C", clone, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--submodule=short", "-M", *span, "--")
    except RuntimeError:
        return "Not available"
    return text if len(text) <= LONGEST else text[:LONGEST] + "\n[cut here, more not shown]"


def write(clone: Path, folder: Path, pr: RecentPull):
    path, mark = folder / file_of(pr.number), hashlib.sha256(json.dumps(asdict(pr), sort_keys=True).encode()).hexdigest()
    if path.exists() and path.open(encoding="utf-8").readline().strip() == mark:
        return
    part = path.with_suffix(".part")
    part.write_text(diff.shown(f"{mark}\n# #{pr.number} {pr.title}\n{pr.state}, by {pr.author}, {pr.branch} into {pr.base}, "
                    f"last change {pr.updated}\n\n## Description\n{pr.body[:12000]}\n\n## Diff\n{diff_of(clone, pr)}\n"), encoding="utf-8")
    part.replace(path)


def refresh(repo: dict, clone: Path, folder: Path) -> list[RecentPull]:
    with LOCKS[repo["name"]]:
        at, prs = LISTED.get(repo["name"], (0, []))
        if at and time.monotonic() - at < KEPT:
            return prs
        prs = listed(repo)
        fetch(repo, clone, prs)
        folder.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda pr: write(clone, folder, pr), prs))
        (folder / INDEX).write_text("".join(f"{line(p)} | {', '.join(p.files)}\n" for p in prs), encoding="utf-8")
        for old in {p.name for p in folder.glob("*.md")} - {INDEX} - {file_of(p.number) for p in prs}:
            (folder / old).unlink()
        LISTED[repo["name"]] = time.monotonic(), prs
        return prs


def line(pr: RecentPull) -> str:
    return f"#{pr.number} {pr.state}, by {pr.author}: {diff.shown(' '.join(pr.title.split()))}"


def related(prs: list[RecentPull], number: int, changed: set) -> list[str]:
    """The pull requests that change the same files, those with the most in common first."""
    found = []
    for pr in prs:
        same = sorted(changed & set(pr.files))
        if same and pr.number != number:
            found.append((-len(same), pr.state not in LIVE, f"{line(pr)} | {', '.join(same[:3])}{f' and {len(same) - 3} more' if len(same) > 3 else ''}"))
    return [text for *_, text in sorted(found, key=lambda f: f[:2])][:MOST]


def gather(repo: dict, clone: Path, number: int, cache: Path) -> tuple[list[str], tuple]:
    """The pull requests that change the same files, and the folder with all of them. Without a connection, those loaded last. No folder when there are none."""
    folder = cache.resolve() / "others" / repo["name"]
    try:
        prs = refresh(repo, clone, folder)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError):
        if repo["name"] not in LISTED:
            return [], ()
        prs = LISTED[repo["name"]][1]
    return related(prs, number, localgit.changed(clone, number)), (folder,)


def read_one(repo: dict, number: int) -> str:
    """A pull request of another repository, without downloading that repository."""
    pr, text = get(repo).read_pr(repo, number)
    text = text if len(text) <= READ else text[:READ] + "\n[cut here, more not shown]"
    return diff.shown(f"{repo['name']}#{number} {pr.title}\n{pr.state}, by {pr.author}, {pr.branch} into {pr.base}\n\n"
            f"Description:\n{pr.body[:12000]}\n\nDiff:\n{text}")
