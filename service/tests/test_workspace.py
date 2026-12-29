"""Checkouts of a pull request."""
import tempfile
from pathlib import Path

from agents import workspace
from github import client
from tests.helpers import git, work


client.run("git", "clone", "-q", "--bare", work, work / "bare")
bare, spaces = work / "bare", workspace.Workspaces(Path(tempfile.mkdtemp()))
spaces.index = lambda *_: None
for commit in ("base", "HEAD"):
    client.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", commit).strip())
    tree, indexed = spaces.prepare(bare, "o/r", 1)
    assert indexed and not (tree / "link").is_symlink()
assert (tree / "link").read_text() == "/etc/passwd"
marker = tree.with_suffix(".ready")
marker.write_text(git("rev-parse", "HEAD").strip()); (tree / "link").unlink(); (tree / "link").symlink_to("/etc")
assert spaces.prepare(bare, "o/r", 1)[1] and not (tree / "link").is_symlink()


def broken(*_):
    raise RuntimeError("index failed")


spaces.index = broken
client.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", "base").strip())
assert not spaces.prepare(bare, "o/r", 1)[1] and not marker.exists()
client.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", "HEAD").strip())
assert not spaces.prepare(bare, "o/r", 1)[1]
spaces.remove(bare, "o/r", 1)
assert not tree.exists()
