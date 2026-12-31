"""Only an adapter knows its service. The app runs with an origin that can do little, and says no instead of failing."""
import json, re, tempfile
from dataclasses import replace
from pathlib import Path

import hosts, localgit
from hosts import github
from api import home
from api.service import Service
from hosts.answers import Description, OwnComment, PullRequest, RecentPull, Remark, Seen, Thread
from hosts.contract import Features, mismatches
from notes.store import Store
from pulls import lookups, others
from tests.helpers import note, origin, refused
from tests.stand_in import PULL, SEEN, Bare, Full

SERVICE = Path(__file__).parents[1]
RAW = {"command": re.compile(r"""["'](gh|glab)["']"""), "address": re.compile(r"github\.com|gitlab\.com|bitbucket\.org"), "ref": re.compile(r"refs/(pull|merge-requests)/"),
       "adapter": re.compile(r"from hosts\.(?!answers\b)|import hosts\.|from hosts import .*\bgit(hub|lab)"), "service": re.compile(r"""(==|!=|\bin)\s*\(?["'](github|gitlab|bitbucket)["']""", re.I)}
OWN = {"config/updates.py": {"address"}}


def problems(text):
    return [name for name, rule in RAW.items() if rule.search(text)]


assert problems('run("gh", x)\n"https://github.com/o/r"\n"refs/pull/1/head"\nfrom hosts import github\nif kind == "gitlab":') == list(RAW)
for path in SERVICE.rglob("*.py"):
    place = path.relative_to(SERVICE).as_posix()
    if place.split("/")[0] not in ("hosts", "tests") and not place.startswith("."):
        assert not set(problems(path.read_text())) - OWN.get(place, set()), f"{place} knows a service. Only hosts/ may"

for one in (*hosts.CONNECTIONS.values(), Bare(), Full()):
    assert mismatches(one) == []
claims = type("Claims", (Bare,), {"features": Features(pulls=True, pictures=True)})()
forgets = type("Forgets", (Full,), {"features": Features(pulls=True)})()
assert mismatches(claims) == ["Plainhub: pictures is on, but picture is missing"] and "Fullhub: waiting is off, but waiting_for is there" in mismatches(forgets)
assert mismatches(type("Lost", (Bare,), {"features": Features(approve=True)})())


def started(adapter):
    hosts.CONNECTIONS["test"] = adapter
    others.LISTED.clear()
    folder, events = Path(tempfile.mkdtemp()), []
    (folder / "config.json").write_text(json.dumps({"guided": True, "repos": [{"name": "acme/orders", "connection": "test", "share": True}]}))
    app = Service(Store(folder / "s.sqlite"), folder, folder / "config.json")
    app.list_prs({}, events.append)
    app.open_pr({"repo": "acme/orders", "number": 7}, events.append)
    app.status({"action": "load", "repo": "acme/orders", "number": 7, "url": ""}, events.append)
    app.home({}, events.append)
    assert not [e for e in events if e["type"] in ("error", "status_failed")], events
    return app, events


def post(app, verdict, last=3):
    app.store.add_draft("acme/orders", 7, {**{k: note[k] for k in ("path", "side", "code")}, "first": 2, "last": last, "code": "same\n++new\u27e8U+202E\u27e9\n", "body": f"for {verdict}", "origin": ""}, own=True)
    said = []
    app.submit({"repo": "acme/orders", "number": 7, "summary": "", "verdict": verdict, "head": git_head(), "ids": [f"d{d['id']}" for d in app.store.drafts("acme/orders", 7)]}, said.append)
    return said[-1]["text"]


for wrong in ({"state": "OPEN"}, {"title": None}, {"draft": 0}, {"size": True}, {"tickets": ["AB-1", 2]}):
    refused(lambda: replace(PULL, **wrong), f"PullRequest.{next(iter(wrong))} cannot be")
refused(lambda: replace(SEEN, checks="skipped"), "Seen.checks cannot be 'skipped'")
try:
    Seen(checks="", checks_text="")
    raise AssertionError("a missing field has to fail")
except TypeError as error:
    assert "conflict" in str(error)
git_head = Bare().head
bare = Bare()
bare_app, events = started(bare)
of = lambda kind: [e for e in events if e["type"] == kind]
assert of("prs")[-1]["prs"][0]["checks"] == "" and of("files")[0]["files"] and not of("standing")
assert of("home")[-1]["reach"] == "ok" and not of("home")[-1]["waiting"]
for verdict, words in (("approve", "Plainhub does not support approving"), ("request_changes", "Plainhub does not support requesting changes")):
    refused(lambda: post(bare_app, verdict), words)
    assert bare.sent == [] and bare_app.store.drafts("acme/orders", 7), "the comment stays pending"
    bare_app.store.close_drafts("acme/orders", 7, [d["id"] for d in bare_app.store.drafts("acme/orders", 7)], "removed")
assert post(bare_app, "comment") == "Posted 1 comment to Plainhub" and [(c["first"], c["last"]) for c in bare.sent[0]["comments"]] == [(3, 3)], "without ranges it goes on the last line"
repo = bare_app.repos["acme/orders"]
told = [o for o in of("origins")[0]["origins"] if o["id"] == "test"][0]
assert told["name"] == "Plainhub" and told["repos"] == ["acme/orders"] and [f for f, on in told["features"].items() if on] == ["pulls"]
assert [e["type"] for e in events].index("origins") < [e["type"] for e in events].index("prs"), "the app knows what to hide before it draws the list"


def keys(app):
    said = []
    app.settings({"action": "show", "repo": "acme/orders", "key": "", "value": ""}, said.append)
    return {item["key"] for item in said[-1]["items"]}


assert "share" not in keys(bare_app) and "save_notes" in keys(bare_app)
refused(lambda: bare_app.settings({"action": "set", "repo": "acme/orders", "key": "share", "value": "on"}, events.append), "Plainhub does not support team notes")
assert lookups.state(repo, 7) == {} and not bare_app.shares(repo) and others.read_one(repo, 7).startswith("acme/orders#7 Retry orders\nopen, by bo")
assert hosts.parse_link("https://code.example/acme/orders/7") == ("acme/orders", 7) and hosts.parse_link("https://elsewhere.example/7") is None

nothing = type("Nothing", (Bare,), {"name": "Codeonly", "features": Features()})()
hosts.CONNECTIONS["test"], before = nothing, len(bare_app.store.prs())
bare_app.refresh(repo); bare_app.refresh_mine(); bare_app.refresh_standings()
refused(lambda: bare_app.open_pr({"repo": "acme/orders", "number": 7}, events.append), "Codeonly does not support pull requests")
assert len(bare_app.store.prs()) == before
listed = []
bare_app.emit_prs(listed.append)
assert before and listed[0]["prs"] == [], "without pull requests nothing is listed"

for lacks in ("waiting", "reviewed"):
    half = Full()
    half.features, half.waiting_for = replace(Full.features, **{lacks: False}), (lambda _repos: 1 / 0) if lacks == "waiting" else half.waiting_for
    half.reviewed_by = (lambda *_: 1 / 0) if lacks == "reviewed" else half.reviewed_by
    hosts.CONNECTIONS["test"] = half
    assert [len(found["waiting"]) for found in home.from_hosts([repo])] == ([0, 0] if lacks == "waiting" else [1, 1]), "only what it can answer is asked"

full = Full()
real, Service.shares = Service.shares, lambda *_: False
full_app, events = started(full)
Service.shares = real
assert of("prs")[-1]["prs"][0]["checks"] == "failed" and of("prs")[-1]["prs"][0]["mine"] == "approved" and of("standing")[0]["merge"] == "conflicts"
assert len(of("home")[-1]["waiting"]) == 1 and full_app.shares(full_app.repos["acme/orders"])
assert "share" in keys(full_app)
full.author = "me"
assert post(full_app, "approve") == "Posted 1 comment to Fullhub" and [(c["first"], c["last"]) for c in full.sent[0]["comments"]] == [(2, 3)]
assert lookups.state(full_app.repos["acme/orders"], 7) == {"state": "open", "merge": "conflicts", "review": "approved", "labels": ["bug"], "checks": "1 of 1 check failed", "checks not passed": {"build": "Failed"}}



def ticked(app):
    said = []
    app.open_pr({"repo": "acme/orders", "number": 7}, said.append)
    return {f["path"] for e in said if e["type"] == "files" for f in e["files"] if f["viewed"]}, [e["text"] for e in said if e["type"] == "error"]


def tick(app, on):
    digest = next(f["digest"] for e in events if e["type"] == "files" for f in e["files"] if f["path"] == "a.ts")
    app.set_viewed({"repo": "acme/orders", "number": 7, "path": "a.ts", "digest": digest, "head": git_head(), "on": on}, events.append)


def down(*_):
    raise RuntimeError("offline")


full.seen = frozenset({"run.sh"})
assert ticked(full_app) == ({"run.sh"}, []), "marked on the service, so marked here"
tick(full_app, True)
assert full.seen == {"run.sh", "a.ts"} and ticked(full_app)[0] == {"run.sh", "a.ts"}
full.seen = frozenset()
assert ticked(full_app) == (set(), []), "unmarked on the service, so unmarked here"
answers = [("older", {"a.ts", "run.sh"}), (git_head(), {"run.sh"})]
full.viewed = lambda *_: answers.pop(0)
assert ticked(full_app) == ({"run.sh"}, []) and not answers, "marks of another commit are asked again"
full.viewed = lambda *_: ("newer", {"a.ts", "run.sh"})
assert ticked(full_app) == ({"a.ts"}, []), "marks of another commit are never shown, only what this Mac remembers"
full.viewed = full.set_viewed = down
assert ticked(full_app) == ({"a.ts"}, ["Viewed files not read from Fullhub: offline"]), "without the service, what this Mac remembers"
try:
    tick(full_app, False)
    raise AssertionError("a tick that was not saved has to say so")
except RuntimeError as error:
    assert str(error) == "Viewed not saved on Fullhub: offline"
del full.viewed, full.set_viewed
tick(bare_app, True)
hosts.CONNECTIONS["test"] = bare
assert ticked(bare_app) == ({"a.ts"}, []), "an origin without viewed files keeps them on this Mac"

PR = {"number": 7, "title": "AB-1 Retry", "author": {"login": "bo"}, "headRefName": "retry", "headRefOid": "h1", "baseRefName": "main", "state": "OPEN", "isDraft": True, "updatedAt": "2026-01-01T00:00:00Z",
      "createdAt": "2026-01-01T00:00:00Z", "reviewDecision": None, "body": None, "url": "u", "additions": 1, "deletions": 1, "files": [{"path": "a.ts"}], "mergeCommit": None}
SAID = {"createdAt": "2026-01-02T00:00:00Z", "url": "u", "isMinimized": False}
TALK = {"comments": {"nodes": [{**SAID, "id": "c1", "author": {"login": "cover", "__typename": "Bot"}, "body": "80%"}, {**SAID, "id": "c2", "author": None, "body": "spam", "isMinimized": True}]},
        "reviews": {"nodes": [{**SAID, "id": "r1", "author": {"login": "bo", "__typename": "User"}, "body": "", "state": "APPROVED", "submittedAt": "2026-01-01T00:00:00Z"},
                              {**SAID, "id": "r2", "author": None, "body": "", "state": "COMMENTED", "submittedAt": "2026-01-01T00:00:00Z"}, {**SAID, "id": "r3", "author": None, "body": "x", "state": "PENDING", "submittedAt": None}]}}
ABOUT = {"author": None, "body": "Why", "createdAt": "2026-01-01T00:00:00Z", "lastEditedAt": "2026-01-02T00:00:00Z", "url": "u"}
of_pr = lambda found: json.dumps({"data": {"repository": {"pullRequest": found}}})
THREAD = {"id": "T1", "startLine": None, "originalLine": 3, "originalStartLine": None, "subjectType": "LINE", "viewerCanResolve": False, "viewerCanUnresolve": True, "viewerCanReply": True, "resolvedBy": {"login": "bo"},
          "isResolved": True, "isOutdated": False, "path": "a.ts", "line": 3, "diffSide": "LEFT", "comments": {"nodes": [{"author": None, "body": "b", "createdAt": "2026-01-01T00:00:00Z", "url": "u", "diffHunk": "@@ -3 +3 @@\n-x", "pullRequestReview": None}]}}
ANSWERS = (("lastEditedAt", of_pr(ABOUT)), ("reviews(last", of_pr(TALK)), ("viewerViewedState", '["h1",["a.ts"]]\n["h1",["n\\u00e9 b/x\u2028.ts"]]\n'), ("pr list", json.dumps([PR])), ("pr view", json.dumps(PR)), ("pr diff", "+one"), ("reviewThreads", json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": {"totalCount": 1, "nodes": [THREAD]}}}}})),
           ("/comments", json.dumps({"path": "a.ts", "side": "LEFT", "body": "b", "author": "me", "lines": [None, 3]})), ("api user ", "me\n"), ("repo view", json.dumps({"nameWithOwner": "acme/orders", "visibility": "PRIVATE"})))
real, localgit.run = localgit.run, lambda *command, **_: next(answer for words, answer in ANSWERS if words in " ".join(map(str, command)) + " ")


def neutral(adapter, repo):
    """What every adapter has to answer, with stored answers of its service in place."""
    pr, (threads, total), recent = adapter.one_pr(repo, 7), adapter.threads(repo, 7), adapter.recent_prs(repo, 5, 5)[0]
    assert isinstance(pr, PullRequest) and isinstance(recent, RecentPull) and total >= len(threads)
    assert isinstance(threads[0], Thread) and threads[0].comments[0].author
    assert all(isinstance(c, OwnComment) and c.author == adapter.viewer() for c in adapter.own_comments(repo, 7))
    about, text = adapter.read_pr(repo, 7)
    assert isinstance(about, RecentPull) and isinstance(text, str)
    assert isinstance(adapter.description(repo, 7), Description)
    assert not adapter.features.conversation or all(isinstance(r, Remark) for r in adapter.conversation(repo, 7))
    assert not adapter.features.viewed or all(isinstance(path, str) for path in adapter.viewed(repo, 7)[1])
    assert adapter.parse_link(adapter.pull_url(repo, 7)) == (repo["name"], 7) and len(adapter.refs(pr.number, pr.base)) == 2
    assert adapter.lookup(repo["name"]) == (repo["name"], False)


neutral(origin, {"name": "acme/orders", "ticket": r"AB-\d+"})
assert origin.recent_prs({"name": "acme/orders"}, 1, 1)[0].state == "draft" and origin.threads({"name": "acme/orders"}, 7)[0][0].side == "old"
assert [(r.id, r.author, r.bot, r.verdict) for r in origin.conversation({"name": "acme/orders"}, 7)] == [("r1", "bo", False, "approved"), ("c1", "cover", True, "")]
assert origin.description({"name": "acme/orders"}, 7).author == "ghost" and origin.description({"name": "acme/orders"}, 7).edited
gone = origin.threads({"name": "acme/orders"}, 7)[0][0]
assert (gone.lines, gone.resolved_by, gone.may_resolve) == ([3, 3], "bo", True), "a resolved thread asks whether it may be reopened"
moved = github.thread({**THREAD, "line": None, "startLine": None, "originalLine": 9, "originalStartLine": 7, "isResolved": False})
assert (moved.line, moved.lines, moved.may_resolve) == (None, [7, 9], False)
assert github.thread({**THREAD, "subjectType": "FILE", "line": None, "originalLine": None}).lines == []
assert origin.viewed({"name": "acme/orders"}, 7) == ("h1", {"a.ts", "né b/x\u2028.ts"})
sent = []
localgit.run = lambda *command, env, **_: sent.append(command) or "PR_node h1\n"
for on, change in ((True, "{markFileAsViewed("), (False, "{unmarkFileAsViewed(")):
    origin.set_viewed({"name": "acme/orders"}, 7, "h1", "@a.ts", on)
    assert change in sent[-1][4] and sent[-1][5:] == ("-f", "id=PR_node", "-f", "path=@a.ts")
origin.set_resolved({"name": "acme/orders"}, 7, "T1", True)
assert "{resolveReviewThread(" in sent[-1][4] and sent[-1][-1] == "id=T1"
origin.set_resolved({"name": "acme/orders"}, 7, "T1", False)
assert "{unresolveReviewThread(" in sent[-1][4]
origin.comment({"name": "acme/orders"}, 7, "Good")
assert "repos/acme/orders/issues/7/comments" in sent[-1] and "POST" in sent[-1]
try:
    origin.set_viewed({"name": "acme/orders"}, 7, "older", "a.ts", True)
    raise AssertionError("a file of an older commit must not be marked")
except RuntimeError as error:
    assert "new commits" in str(error) and "graphql" not in sent[-1]
localgit.run = real
