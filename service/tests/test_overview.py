"""The Overview page: every part on its own, what is new, and the code a thread is about."""
import json, tempfile
from pathlib import Path

import hosts
from api.service import Service
from hosts.answers import Comment, Remark
from notes.store import Store
from pulls import diff
from tests.helpers import refused, talk
from tests.stand_in import Bare, Full

HUNK = "@@ -10,3 +20,4 @@ retry\n one\n-two\n+TWO\n+three\n+four"
code = lambda **more: [(r["k"], r["n"], r["t"]) for r in diff.thread_code(talk(**{"hunk": HUNK, **more}))]
assert code(lines=[22, 23]) == [("add", 22, "three"), ("add", 23, "four")]
assert code(lines=[32, 33]) == [("add", 32, "three"), ("add", 33, "four")], "numbered as they are now, also when lines were added above"
assert code(lines=[11, 11], side="old", hunk="@@ -10,2 +20,1 @@\n one\n-two") == [("del", 11, "two")]
PATCH = "diff --git a/x.ts b/x.ts\n--- a/x.ts\n+++ b/x.ts\n@@ -1 +1 @@\n-x\n+y\ndiff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n" + HUNK + "\n--- a/x.ts\n"
assert code(lines=[23, 23], hunk=diff.hunk_to(PATCH, "a.ts", "new", 23)) == [("add", 23, "four")] and code(lines=[11, 11], side="old", hunk=diff.hunk_to(PATCH, "a.ts", "old", 11)) == [("del", 11, "two")]
assert diff.hunk_to(PATCH, "a.ts", "new", 99) == "" and diff.hunk_to(PATCH, "b.ts", "new", 23) == ""
assert code(lines=[]) == [] and code(hunk="") == [] and code(hunk="nonsense") == []


def service(adapter):
    hosts.CONNECTIONS["test"] = adapter
    folder = Path(tempfile.mkdtemp())
    (folder / "config.json").write_text(json.dumps({"guided": True, "repos": [{"name": "acme/orders", "connection": "test"}]}))
    return Service(Store(folder / "s.sqlite"), folder, folder / "config.json")


def load(app, fresh=True):
    said = []
    app.overview.show({"repo": "acme/orders", "number": 7, "fresh": fresh}, said.append)
    return {e["type"]: e for e in said}


full = Full()
full.talk = [talk(id="T2", path="b.ts", review="R1"), talk(id="T1", path="a.ts", lines=[1, 9], hunk="@@ -0,0 +1,9 @@\n" + "\n".join(f"+{n}" for n in range(1, 10)), resolved=True, resolved_by="me"), talk(id="T3", path="b.ts", line=None, lines=[], review="R1")]
full.said = [Remark(id="R1", author="bo", bot=False, verdict="changes_requested", body="<b>No</b>\u202e", created=5.0, url="u"), Remark(id="C1", author="me", bot=False, verdict="", body="ok", created=9e9, url="u")]
app = service(full)
first = load(app)
assert first["about"]["body"] == "Why" and first["about"]["number"] == 7
threads, remarks = first["talk"]["threads"], first["talk"]["remarks"]
assert [t["id"] for t in threads] == ["T1", "T3", "T2"], "in the order of the files, a whole file before its lines"
assert threads[0]["by"] == "you" and len(threads[0]["code"]) == 6 and threads[0]["more"] == 3
assert remarks[0]["body"] == "No⟨U+202E⟩" and [r["threads"] for r in remarks] == [2, 0]
assert not any(c["fresh"] for t in threads for c in t["comments"]) and not any(r["fresh"] for r in remarks), "nothing is new on the first visit"

full.talk = [talk(comments=[Comment(author="bo", body="old", created=1.0), Comment(author="bo", body="new", created=9e9), Comment(author="me", body="mine", created=9e9)])]
marks = lambda found: [c["fresh"] for c in found["talk"]["threads"][0]["comments"]]
assert marks(load(app)) == [False, True, False] and marks(load(app, fresh=False)) == [False, True, False], "loading again keeps the marks"

full.talk = [talk(path="a.ts"), talk(id="T2", path=None, line=None, lines=[])]
assert [(t["id"], t["path"], t["line"]) for t in load(app)["talk"]["threads"]][0] == ("T2", "", 0), "a thread without a file comes first"


full.talk, full.read_pr = [talk(line=23, lines=[23, 23])], lambda *_: (None, PATCH)
assert load(app)["talk"]["threads"][0]["code"] == [{"k": "add", "n": 23, "t": "four"}], "a service that sends no code gets it from the patch"


def lost(*_):
    raise RuntimeError("offline")


full.threads = lost
broken = load(app)
assert broken["about"]["failed"] == "" and broken["talk_failed"]["failed"] == "Fullhub said: offline", "one part does not take the other with it"
del full.threads
full.read_pr = lost
assert load(app)["talk"]["threads"][0]["code"] == [], "without the patch the thread still shows"
full.description = lost
assert "about_failed" in load(app) and "talk" in load(app)

bare = Bare()
bare.talk, bare.said = [talk()], full.said
plain = load(service(bare))["talk"]
assert plain["remarks"] == [] and plain["threads"][0]["resolve"] is False


def resolve(app, on=True):
    said = []
    app.overview.resolve({"repo": "acme/orders", "number": 7, "id": "T1", "on": on}, said.append)
    return said


full = Full()
full.talk = [talk(), talk(id="T2")]
app = service(full)
assert resolve(app) == [{"type": "resolved", "repo": "acme/orders", "number": 7, "id": "T1", "on": True, "failed": ""}]
assert [t.resolved for t in full.talk] == [True, False], "only the thread that was asked for"
assert resolve(app, on=False)[0]["on"] is False and not full.talk[0].resolved
full.set_resolved = lost
assert resolve(app)[0]["failed"] == "Fullhub said: offline"
bare = Bare()
bare.set_resolved = lambda *_: full.sent.append("resolved")
refused(lambda: resolve(service(bare)), "resolving threads")
assert "resolved" not in full.sent
