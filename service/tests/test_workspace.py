"""Checkouts of a pull request."""
import os, tempfile
from pathlib import Path

from agents import workspace
import localgit
from tests.helpers import git, work


localgit.run("git", "clone", "-q", "--bare", work, work / "bare")
bare, spaces = work / "bare", workspace.Workspaces(Path(tempfile.mkdtemp()))
spaces.index = lambda *_: None
for commit in ("base", "HEAD"):
    localgit.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", commit).strip())
    tree, indexed = spaces.prepare(bare, "o/r", 1)
    assert indexed and not (tree / "link").is_symlink()
assert (tree / "link").read_text() == "/etc/passwd"
marker = tree.with_suffix(".ready")
marker.write_text(git("rev-parse", "HEAD").strip()); (tree / "link").unlink(); (tree / "link").symlink_to("/etc")
assert spaces.prepare(bare, "o/r", 1)[1] and not (tree / "link").is_symlink()


def broken(*_):
    raise RuntimeError("index failed")


spaces.index = broken
localgit.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", "base").strip())
assert not spaces.prepare(bare, "o/r", 1)[1] and not marker.exists()
localgit.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", "HEAD").strip())
assert not spaces.prepare(bare, "o/r", 1)[1]
spaces.remove(bare, "o/r", 1)
assert not tree.exists()

(work / ".gitattributes").write_text("*.bin filter=lfs\n"); (work / "big.bin").write_text("pointer")
git("-c", "filter.lfs.process=", "-c", "filter.lfs.required=false", "add", "."); git("commit", "-qm", "large file")
localgit.run("git", "-C", bare, "fetch", "-q", "origin", "+HEAD:refs/review/2/head")
called = work.parent / f"{work.name}-called"
settings = {"filter.lfs.process": f"touch '{called}'; false", "filter.lfs.smudge": f"touch '{called}'; cat", "filter.lfs.required": "true"}
os.environ["GIT_CONFIG_COUNT"] = str(len(settings))
for i, (key, value) in enumerate(settings.items()):
    os.environ |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
large, _ = spaces.prepare(bare, "o/r", 2)
assert (large / "big.bin").read_text() == "pointer" and not called.exists(), "a pull request picks the server Git LFS talks to"
