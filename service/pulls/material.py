"""What a review by the reviewer's own rules may need besides the code, as files: the merged rule files, history and long diffs."""
import io, re, shutil, subprocess, tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import localgit
from pulls import diff
from hosts import get

RULES = re.compile(r"\.(md|mdc|txt)$|(^|/)\.(claude|cursor|agents|codex)/|(^|/)\.\w+rules$", re.I)
MOST_RULES, MOST_FILES, COMMITS = 2000, 100, 8


def merged(repo: dict, clone: Path) -> str:
    """The repository's default branch, or how it was when last fetched. The clone's own HEAD may be any branch of the reviewer's checkout."""
    ref = "refs/review/default"
    try:
        get(repo).fetch(repo, clone, f"+HEAD:{ref}")
    except (RuntimeError, subprocess.SubprocessError):
        localgit.run("git", "-C", clone, "rev-parse", "-q", "--verify", ref)
    return ref


def inside_only(member, folder):
    try:
        return tarfile.data_filter(member, folder)
    except tarfile.FilterError:
        return None


def write_rules(repo: dict, clone: Path, folder: Path):
    """The rule files of the default branch, so that a pull request cannot change the rules it is reviewed by."""
    folder.mkdir(parents=True)
    ref = merged(repo, clone)
    names = [n for n in localgit.run("git", "-C", clone, "ls-tree", "-r", "-z", "--name-only", ref).split("\0") if RULES.search(n)][:MOST_RULES]
    if names:
        packed = subprocess.run(["git", "-C", str(clone), "--literal-pathspecs", "archive", "--format=tar", ref, "--", *names], capture_output=True, check=True, timeout=60).stdout
        with tarfile.open(fileobj=io.BytesIO(packed)) as tar:
            tar.extractall(folder, filter=inside_only)


def history(clone: Path, number: int, paths: list[str]) -> str:
    base, head = f"refs/review/{number}/base", f"refs/review/{number}/head"
    log = ("git", "-C", clone, "--literal-pathspecs", "log", "--no-color", "--date=short")
    before = lambda path: localgit.run(*log, "-n", COMMITS, "--format=- %h %ad %an: %s", base, "--", path).strip() or "- New in this pull request"
    with ThreadPoolExecutor(8) as pool:
        files = [f"## {path}\n{text}" for path, text in zip(paths, pool.map(before, paths[:MOST_FILES]))]
    return "\n\n".join(["# Commits of this pull request", localgit.run(*log, "-n", 100, "--format=- %h %ad %an: %s%n%w(0,2,2)%b", f"{base}..{head}").strip(),
                        "# Earlier commits of each changed file", *files])


def gather(repo: dict, clone: Path, number: int, paths: list[str], long: dict, folder: Path, blamed: str = "") -> Path:
    """long holds the diffs that do not fit into the prompt, by path."""
    shutil.rmtree(folder, ignore_errors=True)
    write_rules(repo, clone, folder / "rules")
    (folder / "history.md").write_text(diff.shown(history(clone, number, paths)), encoding="utf-8")
    if blamed:
        (folder / "blame.md").write_text(blamed, encoding="utf-8")
    (folder / "diff").mkdir()
    for number, text in enumerate(long.values(), 1):
        (folder / "diff" / f"{number}.diff").write_text(text, encoding="utf-8")
    return folder
