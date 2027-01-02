"""The status of a pull request: which run of a check counts, and how it is told."""
import copy, tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from api import standing
from api.service import Service
from config import settings
import platforms
from hosts import github_status as status, shared
from hosts.answers import Label, Seen
from pulls import lookups
from notes.store import Store
from tests.helpers import origin, refused
from tests.stand_in import Computer

now = datetime(2026, 1, 1, 12, 10, tzinfo=timezone.utc)
at = lambda minute, second=0: f"2026-01-01T12:{minute:02}:{second:02}Z"


def ran(name, result, start=0, end=(3, 0), flow="CI", required=False):
    done = result not in ("IN_PROGRESS", "QUEUED")
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED" if done else result, "conclusion": result if done else None, "startedAt": at(start), "completedAt": at(*end) if done else None,
            "detailsUrl": "https://ci/1", "isRequired": required, "checkSuite": {"workflowRun": {"workflow": {"name": flow}}}}


note = lambda *args, **more: status.check(ran(*args, **more), now)["note"]
assert [note("a", "FAILURE"), note("a", "FAILURE", end=(0, 41)), note("a", "TIMED_OUT", end=(9, 0)), note("a", "CANCELLED"), note("a", "ACTION_REQUIRED")] == [
    "Failed after 3 min", "Failed after 41 s", "Timed out after 9 min", "Cancelled", "Needs action"]
assert [note("a", "IN_PROGRESS", 6), note("a", "QUEUED"), note("a", "SUCCESS", end=(0, 52)), note("a", "SKIPPED")] == ["Running for 4 min", "Waiting to start", "Passed in 52 s", "Skipped"]
assert status.check({"__typename": "StatusContext", "context": "sonar", "state": "PENDING", "createdAt": at(0), "targetUrl": None, "isRequired": True}, now)["kind"] == "running"

nodes = [ran("title", "FAILURE", 0), ran("title", "SUCCESS", 5, (5, 9)), ran("zebra", "SUCCESS", required=True), ran("build", "SUCCESS"), ran("build", "FAILURE", flow="Docs"), ran("e2e", "IN_PROGRESS")]
found = status.checks(nodes, now)
told = lambda some: shared.told([c["kind"] for c in some])
assert [(c["title"], c["kind"]) for c in found] == [("zebra", "passed"), ("CI / build", "passed"), ("Docs / build", "failed"), ("e2e", "running"), ("title", "passed")], found
assert told(found) == ("failed", "1 of 5 checks failed") and told(found[3:4]) == ("running", "1 of 1 check running") and told([]) == ("", "")

pull = {"state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "reviewDecision": None, "url": "https://github.com/o/r/pull/1", "baseRefName": "main", "number": 1,
        "labels": {"nodes": [{"name": "bug", "color": "d73a4a"}]}, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}}}}]}}
answer = {"pullRequest": pull, "pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [pull]}}
real, status.ask = status.ask, lambda *_, **__: copy.deepcopy(answer)
whole, seen = status.one(origin, {"name": "o/r"}, 1)
assert (whole.merge, whole.review, whole.labels, whole.text) == ("conflicts", "", [Label(name="bug", color=0xd73a4a)], "1 of 5 checks failed")
assert status.many(origin, {"name": "o/r"}) == {1: seen} and seen == Seen(checks="failed", checks_text="1 of 5 checks failed", conflict=True)
live = lookups.state({"name": "o/r"}, 1)
assert list(live["checks not passed"]) == ["Docs / build", "e2e"] and live["checks not passed"]["Docs / build"] == "Failed after 3 min" and live["merge"] == "conflicts"
pull.update(state="MERGED", reviewDecision="REVIEW_REQUIRED"); assert [getattr(status.one(origin, {"name": "o/r"}, 1)[0], key) for key in ("merge", "review", "phase")] == ["", "", "merged"]
pull.update(state="OPEN", commits={"nodes": []}); assert status.one(origin, {"name": "o/r"}, 1)[0].text == "No checks"
pull.update(mergeable="MERGEABLE", mergeStateStatus="BEHIND"); assert status.one(origin, {"name": "o/r"}, 1)[0].merge == "behind"

config = Path(tempfile.mkdtemp()) / "config.json"
settings.save({"repos": [{"name": "o/r"}]}, config)
app, said, computer = Service(Store(config.with_name("s.sqlite")), config.parent, config), [], Computer()
app.standing.refresh(); assert app.standing.of("o/r", 1)["checks_text"] == "" and app.standing.of("o/r", 9) == standing.NOTHING
app.standing.known["o/r", 1] = asdict(seen)


def offline(*_, **__):
    raise RuntimeError("no network")


status.ask = offline
app.standing.refresh(); assert app.standing.of("o/r", 1) == asdict(seen), "the last known icons stay"
app.standing.status({"action": "load", "repo": "o/r", "number": 1, "url": ""}, said.append); assert said[-1]["type"] == "status_failed" and "no network" in said[-1]["text"]
status.ask = real
platforms.here = lambda: computer
app.standing.status({"action": "open", "repo": "o/r", "number": 1, "url": "https://ci/1"}, said.append); assert computer.opened == ["https://ci/1"]
for bad in ("file:///etc/passwd", "-a Calculator", "javascript:1", ""):
    refused(lambda: app.standing.status({"action": "open", "repo": "o/r", "number": 1, "url": bad}, said.append), "https")
