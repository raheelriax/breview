"""The status of a pull request on GitHub: its checks, whether it can be merged, the review decision and its labels."""
import json
from datetime import datetime, timezone

from hosts.answers import Check, Label, Seen, Status
from pulls import diff

CHECK = """__typename ...on CheckRun{name status conclusion startedAt completedAt detailsUrl %s checkSuite{workflowRun{workflow{name}}}}
...on StatusContext{context state createdAt targetUrl %s}"""
ROLLUP = "commits(last:1){nodes{commit{statusCheckRollup{contexts(first:100%s){pageInfo{hasNextPage endCursor} nodes{%s}}}}}}"
NEEDED = "isRequired(pullRequestNumber:$number)"
ONE = """query($owner:String!,$name:String!,$number:Int!,$after:String){repository(owner:$owner,name:$name){pullRequest(number:$number){
state isDraft mergeable mergeStateStatus reviewDecision url baseRefName labels(first:50){nodes{name color}} %s}}}""" % (ROLLUP % (",after:$after", CHECK % (NEEDED, NEEDED)))
MANY = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){pullRequests(states:OPEN,first:50,after:$after,
orderBy:{field:UPDATED_AT,direction:DESC}){pageInfo{hasNextPage endCursor} nodes{number mergeable %s}}}}""" % (ROLLUP % ("", CHECK % ("", "")))
PAGES = 4
FAILED = {"FAILURE": "Failed", "ERROR": "Failed", "STARTUP_FAILURE": "Failed to start", "TIMED_OUT": "Timed out", "CANCELLED": "Cancelled", "ACTION_REQUIRED": "Needs action", "STALE": "Out of date"}
MERGE = {"CONFLICTING": "conflicts", "MERGEABLE": "clean"}


def ask(host, query: str, repo: dict, **values) -> dict:
    owner, name = host.path(repo).split("/")
    given = [part for key, value in values.items() if value is not None for part in ("-F" if isinstance(value, int) else "-f", f"{key}={value}")]
    return json.loads(host.gh("api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}", *given))["data"]["repository"]


def seconds(start: str | None, end: datetime | None) -> int:
    return max(int((end - datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds()), 0) if start and end else 0


def spent(count: int) -> str:
    return f"{count} s" if count < 60 else f"{round(count / 60)} min" if count < 5400 else f"{round(count / 3600)} h"


def check(node: dict, now: datetime) -> dict:
    """One check as the app shows it. kind is failed, running, passed or skipped."""
    flow = (((node.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow") or {}).get("name") or ""
    out = {"name": diff.shown(node.get("name") or node.get("context") or "Check"), "flow": diff.shown(flow), "required": bool(node.get("isRequired")),
           "url": node.get("detailsUrl") or node.get("targetUrl") or "", "began": node.get("startedAt") or node.get("createdAt") or ""}
    if node["__typename"] == "StatusContext":
        kind = "failed" if node["state"] in FAILED else "passed" if node["state"] == "SUCCESS" else "running"
        return {**out, "kind": kind, "note": {"failed": "Failed", "passed": "Passed", "running": "Waiting for a result"}[kind]}
    if node["status"] != "COMPLETED":
        began = node["status"] == "IN_PROGRESS" and node.get("startedAt")
        return {**out, "kind": "running", "note": f"Running for {spent(seconds(began, now))}" if began else "Waiting to start"}
    end = node.get("completedAt")
    took = seconds(node.get("startedAt"), datetime.fromisoformat(end.replace("Z", "+00:00")) if end else None)
    result = node.get("conclusion") or "NEUTRAL"
    if result in FAILED:
        return {**out, "kind": "failed", "note": FAILED[result] + (f" after {spent(took)}" if took and result in ("FAILURE", "TIMED_OUT") else "")}
    if result == "SKIPPED":
        return {**out, "kind": "skipped", "note": "Skipped"}
    return {**out, "kind": "passed", "note": f"Passed in {spent(took)}"}


def checks(nodes: list[dict], now: datetime) -> list[dict]:
    """The latest run of every check, because GitHub also lists the runs that a newer one replaced. Required ones come first."""
    latest = {}
    for one in (check(node, now) for node in nodes):
        key = one["name"], one["flow"]
        if key not in latest or one["began"] >= latest[key]["began"]:
            latest[key] = one
    names = [name for name, _ in latest]
    for one in latest.values():
        one["title"] = f"{one['flow']} / {one['name']}" if one["flow"] and names.count(one["name"]) > 1 else one["name"]
    return sorted(latest.values(), key=lambda c: (not c["required"], c["title"].lower()))


def told(found: list[dict]) -> tuple[str, str]:
    """The checks in one word and in one sentence."""
    failed, running = (sum(c["kind"] == kind for c in found) for kind in ("failed", "running"))
    word = "check" if len(found) == 1 else "checks"
    if failed:
        return "failed", f"{failed} of {len(found)} {word} failed"
    if running:
        return "running", f"{running} of {len(found)} {word} running"
    return ("passed", f"{len(found)} {word} passed") if found else ("", "")


def contexts(pr: dict) -> dict:
    commits = pr["commits"]["nodes"]
    return ((commits[0]["commit"]["statusCheckRollup"] if commits else None) or {}).get("contexts") or {"nodes": [], "pageInfo": {"hasNextPage": False}}


def brief(pr: dict, found: list[dict]) -> Seen:
    """What the list shows."""
    state, text = told(found)
    return Seen(checks=state, checks_text=text, conflict=pr["mergeable"] == "CONFLICTING")


def one(host, repo: dict, number: int) -> tuple[Status, Seen]:
    """Everything for the header, and what the list shows."""
    nodes, after = [], None
    for _ in range(PAGES):
        pr = ask(host, ONE, repo, number=number, after=after)["pullRequest"]
        page = contexts(pr)
        nodes += page["nodes"]
        after = page["pageInfo"].get("endCursor")
        if not page["pageInfo"]["hasNextPage"]:
            break
    found = checks(nodes, datetime.now(timezone.utc))
    live = pr["state"] == "OPEN"
    merge = ("behind" if pr["mergeStateStatus"] == "BEHIND" else MERGE.get(pr["mergeable"], "unknown")) if live else ""
    state, text = told(found)
    return Status(phase="draft" if live and pr["isDraft"] else pr["state"].lower(), state=state, text=text or "No checks", merge=merge, base=pr["baseRefName"], url=pr["url"], checks_url=f"{pr['url']}/checks",
                  review=(pr["reviewDecision"] or "").lower() if live or pr["reviewDecision"] == "APPROVED" else "",
                  labels=[Label(name=diff.shown(label["name"]), color=int(label["color"], 16)) for label in pr["labels"]["nodes"]],
                  checks=[Check(**{key: c[key] for key in ("title", "kind", "note", "required", "url")}) for c in found]), brief(pr, found)


def many(host, repo: dict) -> dict[int, Seen]:
    """What the list shows for the open pull requests, by number."""
    out, after = {}, None
    for _ in range(PAGES):
        page = ask(host, MANY, repo, after=after)["pullRequests"]
        now = datetime.now(timezone.utc)
        out |= {pr["number"]: brief(pr, checks(contexts(pr)["nodes"], now)) for pr in page["nodes"]}
        after = page["pageInfo"]["endCursor"]
        if not page["pageInfo"]["hasNextPage"]:
            break
    return out
