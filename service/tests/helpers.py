"""A sample repository and values shared by the tests."""
import tempfile
from pathlib import Path

import hosts, localgit
from hosts.answers import Comment, Description, OwnComment, PullRequest, RecentPull, Remark, ReviewResult, Thread
from pulls import diff


def git(*args):
    return localgit.run("git", "-C", work, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args)


ON_THIS_MAC = hosts.GitLab.accounts, hosts.GitLab.runs_on
IN_KEYCHAIN = hosts.Bitbucket.accounts
hosts.Bitbucket.accounts = staticmethod(lambda server: [])
hosts.GitLab.accounts = hosts.GitLab.runs_on = staticmethod(lambda server: [])
work, origin = Path(tempfile.mkdtemp()), hosts.get({})
git("init", "-q")
(work / "a.ts").write_text("one\nsame\n--gone\ntail\n")
(work / "old.ts").write_text("moved\n" * 5)
(work / "pic.png").write_bytes(b"\0one")
(work / "run.sh").write_text("echo\n")
(work / "link").write_text("plain\n")
git("add", "."); git("commit", "-qm", "base"); git("branch", "base")
(work / "a.ts").write_text("one\nsame\n++new\u202e\ntail\n")
(work / "né b").mkdir()
(work / "old.ts").rename(work / "né b/x.ts")
(work / "pic.png").write_bytes(b"\0two")
(work / "run.sh").chmod(0o755)
(work / "link").unlink(); (work / "link").symlink_to("/etc/passwd")
git("add", "-A"); git("commit", "-qm", "head")


def parsed():
    return {f["path"]: f for f in diff.parse_patch(git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD"))}

def refused(work, words):
    try:
        work()
    except ValueError as error:
        assert words in str(error), error
        return
    raise AssertionError(words)


def pull(**more):
    return PullRequest(**{"repo": "o/r", "number": 1, "title": "T", "author": "bo", "tickets": [], "head": "h1", "base": "main", "branch": "b", "state": "open", "draft": False,
                          "review": "", "updated": "2026-01-01T00:00:00Z", "created": "2026-01-01T00:00:00Z", "url": "u", "size": 0, **more})


def talk(**more):
    return Thread(**{"id": "T1", "path": "a.ts", "line": 3, "lines": [3, 3], "side": "new", "hunk": "", "resolved": False, "resolved_by": "", "outdated": False, "may_resolve": True,
                     "may_reply": True, "review": "", "url": "u", "comments": [Comment(author="bo", body="Why?", created=1.0)], **more})


def neutral(adapter, repo):
    """What every adapter has to answer, with stored answers of its service in place."""
    pr, (threads, total), recent = adapter.one_pr(repo, 7), adapter.threads(repo, 7), adapter.recent_prs(repo, 5, 5)[0]
    assert isinstance(pr, PullRequest) and isinstance(recent, RecentPull) and total >= len(threads)
    assert isinstance(threads[0], Thread) and threads[0].comments[0].author
    assert all(isinstance(c, OwnComment) and c.author == adapter.viewer() for c in adapter.own_comments(repo, 7))
    assert isinstance(adapter.description(repo, 7), Description)
    assert not adapter.features.conversation or all(isinstance(r, Remark) for r in adapter.conversation(repo, 7))
    about, text = adapter.read_pr(repo, 7)
    assert isinstance(about, RecentPull) and isinstance(text, str)
    assert not adapter.features.viewed or all(isinstance(path, str) for path in adapter.viewed(repo, 7)[1])
    assert adapter.parse_link(adapter.pull_url(repo, 7)) == (repo["name"], 7) and adapter.head_ref(pr.number, pr.head)
    assert adapter.lookup(adapter.path(repo)) == (adapter.path(repo), False)


def all_posted(review):
    return ReviewResult(url="url", comments={i: "posted" for i in [*(c["draft_id"] for c in review["comments"]), *review["folded"], *(r["draft_id"] for r in review.get("replies", []))]},
                        body="posted" if review["body"] else "skipped", verdict="posted")


rows = [diff.row("ctx", "one", 1, 1), diff.row("del", "two", 2, 0), diff.row("add", "TWO", 0, 2), diff.row("add", "three", 0, 3)]
mine = {"a": {"path": "a", "rows": rows}}
good = {"path": "a", "side": "new", "first": 2, "last": 3, "kind": "bug", "text": " wrong "}

sized = lambda path, *lengths: {"path": path, "digest": path, "rows": [diff.row("add", "x" * n, 0, i + 1) for i, n in enumerate(lengths)]}
lines = lambda n: [3000] * n

note = {"path": "a.ts", "side": "new", "first": 3, "last": 3, "code": "++new⟨U+202E⟩\n", "kind": "bug", "text": "wrong @sam", "oid": "1"}
