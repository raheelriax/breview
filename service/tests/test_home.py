"""The Home page."""
import tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from api import home
from hosts import github
from notes.store import Store
from api.service import Service
from tests.helpers import origin

now = datetime(2026, 12, 29, 15, 0, tzinfo=timezone.utc)
at = lambda *when: datetime(2026, 12, *when, tzinfo=timezone.utc).timestamp()
assert [tuple(home.when(t, now).values()) for t in (at(29, 14, 55), at(29, 13, 0), at(28, 9, 0), at(25, 9, 0), at(2, 9, 0))] == [("minutes", 5, "", ""), ("hours", 2, "", ""), ("yesterday", 0, "", ""), ("weekday", 0, "fri", ""), ("date", 2, "", "dec")]
monday, sunday = home.starts(datetime(2026, 12, 29, 15), 0), home.starts(datetime(2026, 12, 29, 15), 6)
assert [datetime.fromtimestamp(d["week"]).day for d in (monday, sunday)] == [28, 27] and datetime.fromtimestamp(monday["month"]).day == 1
assert home.first_line("\n**Bold** words\nmore") == "Bold** words"

repo = {"name": "acme/orders", "ticket": "[A-Z]+-[0-9]+"}
node = {"number": 7, "title": "T", "author": None, "headRefName": "b", "headRefOid": "c3", "baseRefName": "main", "state": "OPEN", "isDraft": False,
        "updatedAt": "2026-12-29T10:00:00Z", "createdAt": "2026-12-01T10:00:00Z", "reviewDecision": None, "body": "", "url": "u", "repository": {"nameWithOwner": "Acme/Orders"}}
names = {"acme/orders": repo}
review = lambda state, day, oid: {"state": state, "submittedAt": f"2026-12-{day}T10:00:00Z", "commit": {"oid": oid}}
commits = {"nodes": [{"commit": {"oid": f"c{n}", "committedDate": f"2026-12-2{n}T10:00:00Z"}} for n in (1, 2, 3)]}
mine = github.my_review({**node, "commits": commits, "reviews": {"nodes": [review("CHANGES_REQUESTED", 21, "c1"), review("COMMENTED", 21, "c1")]}}, names)
assert mine.decision == "CHANGES_REQUESTED" and mine.commits == 2 and mine.pr.author == "ghost"
assert github.my_review({**node, "commits": commits, "reviews": {"nodes": [review("COMMENTED", 22, "gone")]}}, names).commits == 1
assert github.my_review({**node, "commits": commits, "reviews": {"nodes": [review("APPROVED", 24, "c3")]}}, names).commits == 0
assert github.my_review({**node, "commits": commits, "reviews": {"nodes": [{"state": "PENDING", "submittedAt": None, "commit": None}]}}, names) is None

folder = Path(tempfile.mkdtemp())
config = folder / "config.json"
config.write_text('{"repos": [{"name": "acme/orders"}]}')
store = Store(folder / "s.sqlite")
service = Service(store, folder, config)
pr = github.summary(service.repos["acme/orders"], {**node, "author": {"login": "mira"}, "title": "Known"})
store.save(asdict(pr))
draft = {"path": "a", "side": "new", "first": 1, "last": 1, "code": "x", "body": "one", "origin": ""}
store.add_draft("acme/orders", 7, draft)
store.add_note("acme/orders", 7, {**draft, "kind": "bug", "text": "Wrong total", "oid": "o"})
store.add_note("acme/orders", 7, {**draft, "kind": "concern", "text": "Check this", "oid": "o"})
real_viewer, real_waiting, real_reviewed = origin.viewer, origin.waiting_for, origin.reviewed_by
try:
    origin.viewer = lambda: "me"
    origin.waiting_for = lambda repos: [github.asked({**node, "number": 9, "timelineItems": {"nodes": [{"createdAt": "2026-12-28T10:00:00Z", "actor": {"login": "sam"}, "requestedReviewer": {"login": "me"}}]}}, names, "me")]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    origin.reviewed_by = lambda repos, me, since, live: [] if live else [github.my_review({**node, "number": 8, "state": "MERGED", "commits": commits, "reviews": {"nodes": [{"state": "APPROVED", "submittedAt": today, "commit": {"oid": "c3"}}]}}, names)]
    events = []
    service.home.show({}, events.append)
    assert [e["reach"] for e in events] == ["loading", "loading", "ok"] and not events[0]["waiting"]
    last = events[-1]
    said = lambda row: [(f["key"], f["n"], f["who"], f["when"]["unit"]) for f in row["facts"]]
    assert said(last["ready"][0]) == [("drafts", 1, "", ""), ("edited", 0, "", "now")] and said(last["feedback"][0]) == [("finished", 0, "", "now"), ("notes", 2, "", "")]
    assert last["feedback"][0]["line"] == "Wrong total" and (last["feedback"][0]["bugs"], last["feedback"][0]["checks"], last["feedback"][0]["unread"]) == (1, 1, 2)
    assert said(last["waiting"][0])[0][:3] == ("asked", 0, "sam") and last["recent"][0]["icon"] == "approved" and [f[0] for f in said(last["recent"][0])] == ["approved", "at", "merged"]
    assert last["counts"] == [{"repo": "acme/orders", "today": 1, "week": 1, "month": 1}]
    service.home.see({"repo": "acme/orders", "number": 7}, None)

    def broken(repos):
        raise RuntimeError("no network")
    origin.waiting_for = broken
    events.clear()
    service.home.show({}, events.append)
    assert [e["reach"] for e in events] == ["ok", "offline"] and not events[1]["feedback"] and events[1]["recent"]
finally:
    origin.viewer, origin.waiting_for, origin.reviewed_by = real_viewer, real_waiting, real_reviewed
print("ok: home")

from api import pulls
key = ("acme/orders", 7)
store.keep_review(*key, "APPROVED", "c1"); store.keep_review(*key, "COMMENTED", "c2")
known = next(p for p in store.prs() if p["number"] == 7)
facts = store.facts()
told = pulls.about(known, facts, now)
assert (told["mine"], told["moved"], told["pending"], told["days"]) == ("approved", True, True, 0), told
assert pulls.about({**known, "head": "c2", "updated": "2026-12-20T10:00:00Z"}, facts, now) | {"agent": ""} == {"mine": "approved", "moved": False, "pending": True, "agent": "", "days": 9, "size": 0}
assert pulls.about({**known, "number": 99}, facts, now)["mine"] == "" and facts["agent"][key] == "seen"
assert github.summary(service.repos["acme/orders"], {**node, "author": {"login": "a"}, "additions": 3, "deletions": 4}).size == 7

store.set_pref("hidden", '["acme/other"]')
assert service.pulls.filters() == ["repo:acme/orders"], "hidden repositories become a filter"
service.pulls.set_prefs({"group": "repo", "then": "none", "sort": "size", "flip": True, "filters": ["state:draft"], "shut": [], "list_wide": 420}, None)
assert service.pulls.filters() == ["state:draft"] and store.pref("flip", "") == "yes" and store.pref("list_wide", "") == "420"
