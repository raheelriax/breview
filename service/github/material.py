"""What a review by the reviewer's own rules may need besides the code, as files: the merged rule files, history and long diffs."""
import io, re, shutil, subprocess, tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from github import client

RULES = re.compile(r"\.(md|mdc|txt)$|(^|/)\.(claude|cursor|agents|codex)/|(^|/)\.\w+rules$", re.I)
MOST_RULES, MOST_FILES, COMMITS = 2000, 100, 8


def merged(clone: Path) -> str:
    """The default branch as last fetched."""
    name = client.run("git", "-C", clone, "symbolic-ref", "--short", "HEAD").strip()
    for ref in (f"refs/others/base/{name}", f"refs/heads/{name}"):
        if subprocess.run(["git", "-C", str(clone), "rev-parse", "-q", "--verify", ref], capture_output=True, timeout=30).returncode == 0:
            return ref
    raise RuntimeError(f"The branch {name} was not found")


def inside_only(member, folder):
    try:
        return tarfile.data_filter(member, folder)
    except tarfile.FilterError:
        return None


def write_rules(clone: Path, folder: Path):
    """The rule files of the default branch, so that a pull request cannot change the rules it is reviewed by."""
    folder.mkdir(parents=True)
    ref = merged(clone)
    names = [n for n in client.run("git", "-C", clone, "ls-tree", "-r", "-z", "--name-only", ref).split("\0") if RULES.search(n)][:MOST_RULES]
    if names:
        packed = subprocess.run(["git", "-C", str(clone), "--literal-pathspecs", "archive", "--format=tar", ref, "--", *names], capture_output=True, check=True, timeout=60).stdout
        with tarfile.open(fileobj=io.BytesIO(packed)) as tar:
            tar.extractall(folder, filter=inside_only)


def history(clone: Path, number: int, paths: list[str]) -> str:
    base, head = f"refs/review/{number}/base", f"refs/review/{number}/head"
    log = ("git", "-C", clone, "--literal-pathspecs", "log", "--no-color", "--date=short")
    before = lambda path: client.run(*log, "-n", COMMITS, "--format=- %h %ad %an: %s", base, "--", path).strip() or "- New in this pull request"
    with ThreadPoolExecutor(8) as pool:
        files = [f"## {path}\n{text}" for path, text in zip(paths, pool.map(before, paths[:MOST_FILES]))]
    return "\n\n".join(["# Commits of this pull request", client.run(*log, "-n", 100, "--format=- %h %ad %an: %s%n%w(0,2,2)%b", f"{base}..{head}").strip(),
                        "# Earlier commits of each changed file", *files])


def gather(clone: Path, number: int, paths: list[str], long: dict, folder: Path) -> Path:
    """long holds the diffs that do not fit into the prompt, by path."""
    shutil.rmtree(folder, ignore_errors=True)
    write_rules(clone, folder / "rules")
    (folder / "history.md").write_text(client.shown(history(clone, number, paths)), encoding="utf-8")
    for path, text in long.items():
        target = folder / "diff" / f"{path}.diff"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return folder
