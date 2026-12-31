"""A note that was posted is never offered or posted again."""
import json, tempfile
from pathlib import Path

from agents import prompts, review, whole
from api import service
from config import settings
import localgit
from hosts import github as host
from github import posting
from notes.store import Store
from tests.helpers import git, note


sent, events, github, own_comments = [], [], [], host.own_comments
config = Path(tempfile.mkdtemp()) / "config.json"
settings.save({"repos": [{"name": "o/r", "after_review": "draft"}]}, config)
app = service.Service(Store(Path(tempfile.mkdtemp()) / "s.sqlite"), Path(tempfile.mkdtemp()), config)
host.bare_clone, localgit.tree, localgit.changed = lambda *_: None, lambda *_: ("h1", {"a.ts": "1"}), lambda *_: set()
host.one_pr, host.viewer = lambda *_: {"head": "h1", "author": "bo"}, lambda _repo=None: "me"
localgit.stored_patch = lambda *_: (git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD"))
app.emit_prs = lambda *_: None


def submit(_repo, _number, payload):
    sent.append(payload)
    github.extend({**{k: c[k] for k in ("path", "side", "body")}, "lines": [c["last"], c["last"]]} for c in payload["comments"])
    return {"url": "url", "comments": {c["draft_id"]: "posted" for c in payload["comments"]} | {i: "posted" for i in payload.get("folded", [])},
            "body": "posted" if payload["body"] else "skipped", "verdict": "posted", "error": None}


host.submit, host.own_comments = submit, lambda *_: github
finish = lambda: app.after_review(app.repos["o/r"], 1, {"a.ts": "1"}, "h1", True, 0, "Report")
drafts = lambda: app.store.drafts("o/r", 1)
change = lambda action, **more: app.draft({"repo": "o/r", "number": 1, "action": action, "id": "", "body": "", **more}, events.append)


def shown():
    app.emit_answers(None, "o/r", 1, events.append)
    return {a["id"]: a["taken"] for a in events[-1]["answers"] if a["kind"] != "draft"}


def post(summary=""):
    app.submit({"repo": "o/r", "number": 1, "summary": summary, "verdict": "comment", "head": "h1", "ids": [f"d{d['id']}" for d in drafts()]}, events.append)
    return events[-1]["text"]


app.store.add_note("o/r", 1, {**note, "text": "Wrong total"})
assert shown() == {"n1": ""}
finish(); assert shown() == {"n1": "open"}
change("edit", id="d1", body="In my own words")
assert shown() == {"n1": "open"}, "an edited comment still belongs to its note"
finish(); assert [d["body"] for d in drafts()] == ["In my own words"], "the note is not drafted again beside its edited comment"
assert post() == "Posted 1 comment to GitHub" and shown() == {"n1": "posted"}
finish(); assert drafts() == []

app.store.add_note("o/r", 1, {**note, "text": "Second"})
add = lambda: change("add", origin="n2", body="Second", **{k: note[k] for k in ("path", "side", "first", "last", "code")})
add(); add(); assert len(drafts()) == 1 and drafts()[0]["own"], "a double click adds one comment"
change("remove", id=f"d{drafts()[0]['id']}"); assert shown()["n2"] == "removed"
add(); assert len(drafts()) == 1, "a removed comment can be added again"
post(); assert shown() == {"n1": "posted", "n2": "posted"} and len(sent) == 2

add()
assert post() == "Nothing new to post, 1 already there" and len(sent) == 2 and drafts() == [], "GitHub has it already"
add(); change("add", origin="", body="New one", **{k: note[k] for k in ("path", "side", "first", "last", "code")})
assert post() == "Posted 1 comment to GitHub, 1 already there" and [c["body"] for c in sent[-1]["comments"]] == ["New one"]
add(); assert post("A summary") == "Posted your review to GitHub, 1 already there" and sent[-1]["comments"] == [] and sent[-1]["body"] == "A summary"

one = {"path": "a", "side": "new", "last": 3, "body": "x\ny"}
there = {"path": "a", "side": "new", "lines": [None, 3], "body": "x\r\ny "}
assert posting.unposted([one, one], []) == [one] and posting.unposted([one], [there]) == []
assert posting.unposted([{**one, "last": 4}], [there]) == [{**one, "last": 4}], "the same words on another line are another comment"

told = [d for d in app.store.all_drafts("o/r", 1) if d["state"] == "posted"]
for text in (review.prompt_for("t", "n", [], [], ((), ()), told), whole.prompt_for({}, "n", [], {}, "m", "", [], [], [], ((), ()), told)):
    assert "In my own words" in text and "Never report the same problem again" in text
assert prompts.posted_for([]) == []

localgit.run = lambda *_: "\n".join(json.dumps({"path": "a", "side": "RIGHT", "body": "b", "author": who, "lines": [1, 1]}) for who in ("me", "bo"))
assert [c["author"] for c in own_comments({"name": "o/r"}, 1)] == ["me"], "only the reviewer's own comments count"
