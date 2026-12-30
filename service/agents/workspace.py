"""A checkout of each pull request at its head commit, with its code index."""
import os, shutil, subprocess, threading
from collections import defaultdict
from pathlib import Path

from github.client import run

LAYOUT = "2"
SAFE = ("-c", "core.hooksPath=/dev/null", "-c", "core.symlinks=false",
        "-c", "filter.lfs.process=", "-c", "filter.lfs.smudge=", "-c", "filter.lfs.required=false")
INDEX_ENV = {"CODEGRAPH_TELEMETRY": "0", "CODEGRAPH_NO_DAEMON": "1"}


def brings_index(root: Path) -> bool:
    """True when the pull request itself ships an index folder, in any letter case."""
    return bool(run("git", "-C", root, "ls-files", "--", ":(icase).codegraph")) or (root / ".codegraph").is_symlink()


class Workspaces:
    """One detached worktree and code index per pull request."""

    def __init__(self, cache: Path):
        self.cache, self.locks = cache.resolve(), defaultdict(threading.Lock)

    def folder(self, repo: str, number: int) -> Path:
        return self.cache / "worktrees" / repo / str(number)

    def prepare(self, clone: Path, repo: str, number: int, emit=lambda _: None, index: bool = True) -> tuple[Path, bool]:
        root = self.folder(repo, number)
        with self.locks[repo]:
            head = run("git", "-C", clone, "rev-parse", f"refs/review/{number}/head").strip()
            ready = root.with_suffix(".ready")
            layout, at, state = (*(ready.read_text().split() if ready.exists() else []), "", "", "")[:3]
            if root.exists() and layout == LAYOUT and at == head and (state != "plain" or not index):
                return root, state == "indexed" and index
            ready.unlink(missing_ok=True)
            if root.exists() and layout != LAYOUT:
                run("git", "-C", clone, "worktree", "remove", "--force", root)
            emit({"type": "status", "text": "Checking out the pull request"})
            if root.exists():
                run("git", "-C", root, *SAFE, "checkout", "-q", "--force", "--detach", head)
            else:
                run("git", "-C", clone, "worktree", "prune")
                run("git", "-C", clone, *SAFE, "worktree", "add", "-q", "--detach", root, head, timeout=300)
            if not index:
                ready.write_text(f"{LAYOUT} {head} plain")
                return root, False
            if brings_index(root):
                ready.write_text(f"{LAYOUT} {head} refused")
                return root, False
            emit({"type": "status", "text": "Indexing the code"})
            try:
                self.index(root, self.cache / "index" / repo)
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                return root, False
            ready.write_text(f"{LAYOUT} {head} indexed")
            return root, True

    def index(self, root: Path, base: Path):
        env = {**os.environ, **INDEX_ENV}
        here = root / ".codegraph"
        if not here.exists() and base.exists():
            run("cp", "-cR", base, here)
        run("codegraph", *(("sync", "-q") if here.exists() else ("init", "-y")), root, timeout=300, env=env)
        fresh = base.with_name(base.name + ".new")
        base.parent.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(fresh, ignore_errors=True)
        run("cp", "-cR", here, fresh)
        shutil.rmtree(base, ignore_errors=True)
        fresh.rename(base)

    def remove(self, clone: Path, repo: str, number: int):
        root = self.folder(repo, number)
        if root.exists():
            with self.locks[repo]:
                run("git", "-C", clone, "worktree", "remove", "--force", root)
                root.with_suffix(".ready").unlink(missing_ok=True)
