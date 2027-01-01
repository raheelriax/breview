"""What the reviewer is told, and what stays in the draft, when only part of a review arrives."""
import subprocess, tempfile
from pathlib import Path

from api import service
from config import settings
import localgit
from hosts.answers import ReviewResult
from notes.store import Store
from tests.helpers import git, note, origin as host, pull


real_submit, real_viewer = host.submit, host.viewer
folder, sent, events, kept, answer = Path(tempfile.mkdtemp()), [], [], [], {}
settings.save({"repos": [{"name": "o/r"}]}, folder / "config.json")
app = service.Service(Store(folder / "s.sqlite"), folder, folder / "config.json")
host.bare_clone, localgit.tree, localgit.changed = lambda *_: None, lambda *_: ("h1", {"a.ts": "1"}), lambda *_: set()
host.one_pr, host.viewer, host.own_comments = lambda *_: pull(), lambda: "me", lambda *_: []
localgit.stored_patch = lambda *_: (git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD"))
app.pulls.emit_prs = lambda *_: None
app.store.keep_review = lambda _repo, _number, decision, _head: kept.append(decision)
drafts = lambda: app.store.drafts("o/r", 1)
bodies = lambda: [d["body"] for d in drafts()]


def submit(_repo, _number, review):
    sent.append([c["body"] for c in review["comments"]])
    parts = {c["draft_id"]: answer.get(c["body"], answer["rest"]) for c in review["comments"]}
    return ReviewResult(url="", comments=parts, body=answer["verdict"], verdict=answer["verdict"], error=answer["error"])


def add(*texts):
    for text in texts:
        app.store.add_draft("o/r", 1, {**{k: note[k] for k in ("path", "side", "first", "last", "code")}, "body": text, "origin": ""}, own=True)


def post(choice="comment", summary="", **answers):
    """The text the reviewer sees, and whether it came as an error."""
    answer.clear(); answer.update({"rest": "posted", "verdict": "posted", "error": "", **answers}); events.clear()
    try:
        app.drafts.submit({"repo": "o/r", "number": 1, "summary": summary, "verdict": choice, "head": "h1", "ids": [f"d{d['id']}" for d in drafts()]}, events.append)
    except RuntimeError as error:
        assert not [e for e in events if e["type"] == "posted"] and [e for e in events if e["type"] == "answers"], "the draft is shown again as it is now"
        return str(error), True
    return events[-1]["text"], False


host.submit = submit
add("same", "same"); assert len(drafts()) == 2
assert post() == ("Posted 1 comment to GitHub, 1 already there", False) and sent == [["same"]] and bodies() == [], "the same comment twice is sent once"

add("same", "same")
assert post(rest="failed", verdict="failed", error="GitHub refused the review: no") == ("GitHub refused the review: no", True) and bodies() == ["same", "same"], "a copy fails with the one that was sent"
app.store.close_drafts("o/r", 1, [d["id"] for d in drafts()], "removed"); kept.clear(); sent.clear()

add("a", "b")
told, wrong = post("approve", "Fine", rest="unknown", verdict="unknown", error="Timed out")
assert wrong and told == "Timed out" and bodies() == ["a", "b"] and kept == [], "a timeout is not a success"
assert tuple(app.store.summary("o/r", 1)) == ("Fine", "approve")

told, wrong = post("approve", "Fine", b="failed", verdict="failed", error="The line is gone")
assert wrong and told == "1 of 2 comments posted. 1 is still pending. The line is gone" and bodies() == ["b"] and kept == []
assert post("approve", "Fine") == ("Posted 1 comment to GitHub", False) and sent[-1] == ["b"] and kept == ["APPROVED"], "trying again sends only the rest"
assert tuple(app.store.summary("o/r", 1)) == ("", "comment")

add("c", "d", "e")
assert post(c="posted", rest="failed")[0] == "1 of 3 comments posted. 2 are still pending." and bodies() == ["d", "e"]
assert [e for e in events if e["type"] == "unposted"] == [{"type": "unposted", "repo": "o/r", "number": 1, "left": 2, "of": 3}]


def late(*_, **__):
    raise subprocess.TimeoutExpired("gh", 60)


run, subprocess.run = subprocess.run, late
lost = real_submit({"name": "o/r"}, 1, {"head": "h", "verdict": "approve", "body": "", "comments": [], "folded": []})
subprocess.run = run
assert lost.verdict == "unknown" and "may still have" in lost.error

asked = []
localgit.run = lambda *command, **_: asked.append(command) or "me\n"
assert [real_viewer(), real_viewer()] == ["me", "me"] and len(asked) == 1, "one account is asked for once"
