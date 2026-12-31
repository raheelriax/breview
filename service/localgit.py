"""Plain git against a local bare clone, the same for every origin. How the clone gets its commits is in hosts/."""
import subprocess, time
from pathlib import Path


def run(*args, timeout=120, env=None, send=None, cwd=None, stopped=None) -> str:
    done = (stoppable(stopped) if stopped else subprocess.run)([str(a) for a in args], capture_output=True, timeout=timeout, env=env, input=send, cwd=cwd)
    if done.returncode:
        raise RuntimeError(done.stderr.decode(errors="replace").strip().split("\n")[-1] or f"{args[0]} failed")
    return done.stdout.decode(errors="replace")


def stoppable(stopped):
    """Like subprocess.run, but ends the command as soon as stopped() says so."""
    def start(args, timeout, env, cwd, **_):
        until = time.monotonic() + timeout
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=cwd) as process:
            while True:
                try:
                    out, err = process.communicate(timeout=0.2)
                    return subprocess.CompletedProcess(args, process.returncode, out, err)
                except subprocess.TimeoutExpired:
                    if not stopped() and time.monotonic() < until:
                        continue
                    process.terminate()
                    if stopped():
                        raise RuntimeError("Stopped") from None
                    raise
    return start


def clone_dir(repo: dict, clone: Path) -> Path:
    """Where to run git for this repo: its own checkout if one is configured, else the service's bare clone.
    `repo.get("path")` covers both a missing key and an explicit `None` - no caller does `Path(repo.get("path", clone))` again."""
    local = repo.get("path")
    return Path(local).expanduser() if local and Path(local).expanduser().is_dir() else clone


def commits_between(clone: Path, old: str, new: str) -> int:
    """0 when it cannot be told, such as after a force-push."""
    if old == new:
        return 0
    done = subprocess.run(["git", "-C", str(clone), "rev-list", "--count", f"{old}..{new}"], capture_output=True, text=True, timeout=30)
    kept = subprocess.run(["git", "-C", str(clone), "merge-base", "--is-ancestor", old, new], capture_output=True, timeout=30).returncode == 0
    return int(done.stdout) if kept and done.returncode == 0 else 0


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
