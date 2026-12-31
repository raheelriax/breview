"""Comments that the reviewer asks for in the chat: placed on their lines, and posted only by a click."""
import tempfile
import hosts
from pathlib import Path

from agents import comments, prompts
from api import chats, drafts
from api.service import Service
from pulls import diff
from notes.store import Store
from tests.helpers import refused

PATCH = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,3 +1,4 @@\n one\n-two\n+two!\n+three\n four\n"
RAW = f":100644 100644 {'1' * 40} {'2' * 40} M\0a.py\0"
files = {f["path"]: f for f in diff.parse_patch(RAW, PATCH, limit=None)}
block = lambda where, body="Please rename this.": f"`````comment {where}\n{body}\n`````"
taken = lambda text: comments.taken(text, files)

text, placed = taken(f"It is ready below.\n\n{block('a.py:2-3 new', 'Try this:\n```suggestion\ntwo\n```')}")
assert text == "It is ready below." and placed == [{"path": "a.py", "side": "new", "first": 2, "last": 3, "code": placed[0]["code"], "body": "Try this:\n```suggestion\ntwo\n```"}]
assert "two!" in placed[0]["code"] and taken(block("a.py:2 old"))[1][0]["code"].strip() == "two"
assert taken(block("a.py:2 new"))[0] == "The comment is ready below." and "comments are" in taken(block("a.py:2 new") + "\n\n" + block("a.py:3 new"))[0]
for wrong in ("b.py:1 new", "a.py:90 new", "a.py:3-2 new"):
    text, placed = taken(block(wrong))
    assert not placed and "could not be placed" in text and "> Please rename this." in text
assert taken("Use `comment a.py:2 new` here.")[1] == [] and "`````comment" in prompts.CHAT

folder = Path(tempfile.mkdtemp())
(folder / "config.json").write_text('{"repos": [{"name": "acme/orders"}]}')
store = Store(folder / "s.sqlite")
service, heard, sent, asked = Service(store, folder, folder / "config.json"), [], [], []
real = chats.get, drafts.get, chats.localgit, drafts.localgit, chats.sdk.ask, service.workspaces.prepare, chats.others.gather


class PretendHost(hosts.GitHub):
    bare_clone = staticmethod(lambda repo, cache: folder)
    overview = staticmethod(lambda repo, number: {"title": "x"})
    one_pr = staticmethod(lambda repo, number: {"head": "h1", "author": "bo"})
    viewer = staticmethod(lambda repo=None: "ana")
    own_comments = staticmethod(lambda repo, number: [])
    submit = staticmethod(lambda repo, number, review: sent.append(review) or {
        "url": "url", "comments": {c["draft_id"]: "posted" for c in review["comments"]} | {i: "posted" for i in review.get("folded", [])},
        "body": "posted" if review["body"] else "skipped", "verdict": "posted", "error": None})


class PretendGit:
    tree = staticmethod(lambda clone, number: ("h1", {}))
    changes = staticmethod(lambda clone, number, paths: ("M\ta.py", ""))
    commits_between = staticmethod(lambda clone, old, new: 0)
    stored_patch = staticmethod(lambda clone, number: (RAW, PATCH))


async def answer(_root, _indexed, prompt, *_rest):
    asked.append(prompt)
    return f"Ready below.\n\n{block('a.py:2 new')}", set(), False


hear = lambda event: heard.append(event)
hear.closed = lambda: False
chats.get = drafts.get = lambda repo: PretendHost
chats.localgit = drafts.localgit = PretendGit
chats.sdk.ask, service.workspaces.prepare, chats.others.gather = answer, lambda *_: (folder, False), lambda *_: ([], (folder,))
service.emit_answers = lambda *_: heard.append({"type": "answers"})
ask = lambda: service.chat({"repo": "acme/orders", "number": 7, "question": "Post it", "again": 0}, hear)
cards = lambda: [[(c["id"], c["state"], c["body"]) for c in t["comments"]] for t in [e for e in heard if e["type"] == "chat"][-1]["talks"]]
act = lambda action, id, body="", head="h1": service.draft({"repo": "acme/orders", "number": 7, "action": action, "id": id, "body": body, "verdict": "comment", "head": head}, hear)

store.set_summary("acme/orders", 7, "My own summary", "approve")
ask()
assert cards() == [[("d1", "open", "Please rename this.")]] and sent == [], "nothing is posted without a click"
assert [e for e in heard if e["type"] == "chat"][-1]["talks"][0]["answer"] == "Ready below." and {"type": "answers"} in heard
ask()
assert cards() == [[], [("d1", "open", "Please rename this.")]] and "[Comment on a.py:2-2, open]" in asked[-1], "the same comment is not added twice"
act("edit", "d1", "Better words.")
assert cards()[1] == [("d1", "open", "Better words.")]
refused(lambda: act("post", "d1", head="old"), "New commits")
act("post", "d1")
assert len(sent) == 1 and sent[0]["verdict"] == "comment" and [c["body"] for c in sent[0]["comments"]] == ["Better words."]
assert cards()[1] == [("d1", "posted", "Better words.")] and tuple(store.summary("acme/orders", 7)) == ("My own summary", "approve"), "the draft summary is kept"
refused(lambda: act("post", "d1"), "already posted")
ask()
act("remove", "d2")
assert cards()[2] == [("d2", "removed", "Please rename this.")]
chats.get, drafts.get, chats.localgit, drafts.localgit, chats.sdk.ask, service.workspaces.prepare, chats.others.gather = real

from api import questions

real = (questions.get, questions.localgit, questions.sdk.ask, service.workspaces.prepare, questions.others.gather,
        chats.get, drafts.get, chats.localgit, drafts.localgit)
questions.get = chats.get = drafts.get = lambda repo: PretendHost
questions.localgit = chats.localgit = drafts.localgit = PretendGit
questions.sdk.ask, service.workspaces.prepare, questions.others.gather = answer, lambda *_: (folder, False), lambda *_: ([], (folder,))
line = {"repo": "acme/orders", "number": 7, "path": "a.py", "side": "new", "first": 2, "last": 2, "code": "two!\n", "excerpt": "two!", "question": "Post it here", "fresh": False, "thread": []}
before = len(asked)
for turn in (1, 2):
    service.ask(line, hear)
    waiting = store.drafts("acme/orders", 7)
    assert [d["body"] for d in waiting] == ["Please rename this."] and len(asked) == before + turn, "asked again, because a saved answer would not place the comment"
act("post", f"d{waiting[0]['id']}")
assert len(sent) == 2 and store.drafts("acme/orders", 7) == []
(questions.get, questions.localgit, questions.sdk.ask, service.workspaces.prepare, questions.others.gather,
 chats.get, drafts.get, chats.localgit, drafts.localgit) = real
