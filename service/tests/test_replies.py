"""Replies in a thread: kept with the review, posted at once, and the thread that is resolved with them."""
import json, subprocess, tempfile
from pathlib import Path

from api import service
from config import settings
import localgit
from hosts.answers import Comment, ReviewResult
from hosts.github import GitHub
from notes.store import Store
from tests.helpers import all_posted, git, note, origin as host, pull, talk

folder, sent, changed, events, threads = Path(tempfile.mkdtemp()), [], [], [], []
settings.save({"repos": [{"name": "o/r"}]}, folder / "config.json")
app = service.Service(Store(folder / "s.sqlite"), folder, folder / "config.json")
host.bare_clone, localgit.tree, localgit.changed = lambda *_: None, lambda *_: ("h1", {"a.ts": "1"}), lambda *_: set()
host.one_pr, host.viewer, host.own_comments, host.threads = lambda *_: pull(), lambda: "me", lambda *_: [], lambda *_: (threads, len(threads))
localgit.stored_patch = lambda *_: (git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD"))
app.pulls.emit_prs = lambda *_: None
host.submit = lambda _repo, _number, review: sent.append(review) or all_posted(review)
host.set_resolved = lambda _repo, _number, thread, on: changed.append((thread, on))
drafts = lambda: app.store.drafts("o/r", 1)
PLACE = {k: note[k] for k in ("path", "side", "first", "last")}


def draft(action, **more):
    events.clear()
    app.drafts.draft({"repo": "o/r", "number": 1, "action": action, "id": "", "body": "", "thread": "", "resolve": False, "head": "h1", **PLACE, **more}, events.append)


def post(verdict="comment"):
    events.clear()
    app.drafts.submit({"repo": "o/r", "number": 1, "summary": "", "verdict": verdict, "head": "h1", "ids": [f"d{d['id']}" for d in drafts()]}, events.append)
    return events[-1]["text"]


draft("reply", thread="T1", body="Done", resolve=True)
draft("reply", thread="T1", body="Done", resolve=True)
draft("reply", thread="T2", body="Done")
assert [(d["thread"], d["resolve"]) for d in drafts()] == [("T1", 1), ("T2", 0)], "a double click adds one, and two threads on one line can get the same words"
shown = [a for a in events[-1]["answers"] if a["kind"] == "draft"]
assert [(a["thread"], a["resolve"], a["answer"]) for a in shown] == [("T1", True, "Done"), ("T2", False, "Done")]
assert app.store.all_drafts("o/r", 1) == [], "a reply says nothing about a note of the agent"
draft("edit", id="d2", body="Fixed", resolve=True)
draft("edit", id="d1", body="Done", resolve=False)
assert not changed and not sent, "nothing leaves this computer before the review does"
assert post() == "Posted 2 comments to GitHub" and drafts() == []
assert sent[0]["comments"] == [] and sent[0]["body"] == "" and [(r["thread"], r["body"]) for r in sent[0]["replies"]] == [("T1", "Done"), ("T2", "Fixed")]
assert changed == [("T2", True)] and [e["id"] for e in events if e["type"] == "resolved"] == ["T2"]

threads[:] = [talk(comments=[Comment(author="bo", body="Later", created=1.0), Comment(author="me", body="Sure\r\n", created=2.0)])]
sent.clear(); changed.clear()
draft("reply", thread="T1", body="Sure", resolve=True)
assert post() == "Nothing new to post, 1 already there" and not sent and changed == [("T1", True)]
draft("reply", thread="T1", body="Later"); assert post() == "Posted 1 comment to GitHub", "the same words of somebody else do not count"

refused = lambda _repo, _number, review: ReviewResult(url="", comments={r["draft_id"]: "failed" for r in review["replies"]}, body="failed", verdict="failed", error="Not now")
was, host.submit = host.submit, refused
changed.clear(); draft("reply", thread="T1", body="Kept", resolve=True)
try:
    post(); raise AssertionError("it did not arrive")
except RuntimeError as error:
    assert str(error) == "Not now" and [d["body"] for d in drafts()] == ["Kept"] and not changed, "a thread is not resolved by a reply that did not arrive"
host.submit = was
draft("remove", id=f"d{drafts()[0]['id']}")

now, commented = [], []
host.reply, host.comment = lambda _r, _n, thread, body: now.append((thread, body)), lambda _r, _n, body: commented.append(body)


def at_once(thread, body, resolve=False):
    events.clear(); app.overview.reply({"repo": "o/r", "number": 1, "id": thread, "body": body, "resolve": resolve}, events.append)
    return [(e["type"], e["id"], bool(e["failed"])) for e in events]


assert at_once("T1", " Hi ", True) == [("replied", "T1", False), ("resolved", "T1", False)] and now == [("T1", "Hi")] and changed == [("T1", True)]
assert at_once("", "All good") == [("replied", "", False)] and commented == ["All good"] and drafts() == []


def lost(*_):
    raise subprocess.TimeoutExpired("gh", 60)


changed.clear(); host.reply = lost
assert at_once("T1", "Hi", True) == [("replied", "T1", True)] and events[0]["failed"] == "GitHub did not answer." and not changed

github, calls, broken = GitHub(), [], {}


def gh(*args, send=None, **_):
    step = "delete" if "DELETE" in args else "submit" if args[1].endswith("/events") else "reply" if args[1] == "graphql" else "start"
    calls.append((step, json.loads(send) if send else dict(a.split("=", 1) for a in args if "=" in a and not a.startswith("query="))))
    if step in broken:
        raise broken[step]
    return json.dumps({"id": 5, "node_id": "R5", "html_url": "u"})


github.gh = gh
REVIEW = {"head": "h1", "verdict": "approve", "body": "Sum", "folded": [], "replies": [{"draft_id": 2, "thread": "T1", "body": "@file"}, {"draft_id": 3, "thread": "T2", "body": "b"}],
          "comments": [{"draft_id": 1, "path": "a.ts", "side": "new", "first": 3, "last": 3, "body": "c"}]}


def review(**wrong):
    calls.clear(); broken.clear(); broken.update(wrong)
    return github.submit({"name": "o/r"}, 1, REVIEW), [step for step, _ in calls]


done, steps = review()
assert steps == ["start", "reply", "reply", "submit"] and done.comments == {1: "posted", 2: "posted", 3: "posted"} and (done.verdict, done.url) == ("posted", "u")
assert "event" not in calls[0][1] and len(calls[0][1]["comments"]) == 1 and calls[1][1] == {"review": "R5", "thread": "T1", "body": "@file"} and calls[3][1] == {"event": "APPROVE", "body": "Sum"}
for step in ("reply", "submit"):
    done, steps = review(**{step: RuntimeError("gh: No")})
    assert steps[-1] == "delete" and {*done.comments.values(), done.verdict} == {"failed"} and done.error == "GitHub refused the review: No", "nothing stays pending there"
done, steps = review(submit=subprocess.TimeoutExpired("gh", 60))
assert steps[-1] == "submit" and {*done.comments.values()} == {"unknown"} and "may still have" in done.error
assert "Delete it there" in review(start=subprocess.TimeoutExpired("gh", 60))[0].error and "Delete it there" in review(reply=RuntimeError("No"), delete=RuntimeError("No"))[0].error
for verdict, comments, body in (("comment", REVIEW["comments"], "Comments are on the lines below."), ("comment", [], ""), ("request_changes", [], "Comments are on the lines below."), ("approve", REVIEW["comments"], "")):
    calls.clear(); broken.clear()
    github.submit({"name": "o/r"}, 1, {**REVIEW, "verdict": verdict, "comments": comments, "body": ""})
    assert calls[-1][1]["body"] == body, "GitHub wants a text for some reviews"
