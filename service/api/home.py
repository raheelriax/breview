"""The Home page: what waits for the user, and what they reviewed."""
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta
from functools import cache

from api.repos import Repos
from pulls import diff
from hosts import grouped
from hosts.answers import PullRequest
from notes.store import Store

DECIDED = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes", "COMMENTED": "commented"}
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
KEPT = 54
NONE = Future()
NONE.set_result([])


class Home:
    def __init__(self, store: Store, repos: Repos):
        self.store, self.repos, self.reviewed_there = store, repos, None

    def show(self, _args, emit):
        """Sends what is on this Mac at once, and what the hosts know when it arrives."""
        emit(self.event(self.reviewed_there, "ok" if self.reviewed_there else "loading"))
        try:
            for found in from_hosts(list(self.repos.values())):
                if found["whole"]:
                    self.reviewed_there = found
                if found["whole"] or not self.reviewed_there:
                    emit(self.event(found, "ok" if found["whole"] else "loading"))
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
            emit(self.event(self.reviewed_there, "offline"))

    def see(self, args, _emit):
        self.store.see(args["repo"], int(args["number"]))

    def event(self, remote: dict | None, reach: str) -> dict:
        repos, known = self.repos, {(p["repo"], p["number"]): p for p in self.store.prs()}

        def row(key, facts, pr=None, **more):
            settings = repos.get(key[0])
            pr = {"session": "", "custom": "", **(pr or {}), **known.get(key, {})}
            if not settings or "title" not in pr:
                return None
            pr |= {"mode": settings["after_review"], "notes": settings["show_notes"], "confirm": settings["confirm_submit"], "fold": settings["fold_viewed"], "split": settings["diff_view"] == "split"}
            return {"pr": pr, "facts": facts, "icon": "", "bugs": 0, "checks": 0, "line": "", "unread": 0, **more}

        ready = [row(key, [fact("drafts", count), fact("edited", at=edited)]) for key, count, edited in self.store.waiting_drafts()]
        feedback = []
        for key, notes, seen in self.store.finished_notes():
            fresh = [n for n in notes if n["created"] > seen]
            if fresh and known.get(key, {}).get("state") == "open":
                worst = min(fresh, key=lambda n: ("bug", "concern").index(n["kind"]) if n["kind"] in ("bug", "concern") else 2)
                feedback.append(row(key, [fact("finished", at=max(n["created"] for n in notes)), fact("notes", len(notes))],
                                    bugs=sum(n["kind"] == "bug" for n in notes), checks=sum(n["kind"] == "concern" for n in notes),
                                    line=diff.shown(first_line(worst["text"])), unread=len(fresh)))
        found = remote or {"waiting": [], "reviewed": []}
        waiting = [row(key_of(w.pr), [fact("asked", at=w.asked_at, who=w.asked_by or "")], asdict(w.pr)) for w in found["waiting"]]
        fresh, recent, counts = [], [], {name: {"repo": name, "today": 0, "week": 0, "month": 0} for name in repos}
        days = starts(datetime.now().astimezone())
        for r in found["reviewed"]:
            pr = r.pr
            said = DECIDED.get(r.decision, "reviewed")
            for name, start in days.items():
                if pr.repo in counts and r.times[-1] >= start:
                    counts[pr.repo][name] += 1
            if r.commits and pr.state == "open":
                fresh.append(row(key_of(pr), [fact("commits", r.commits, r.pushed), fact(said)], asdict(pr)))
            else:
                ended = [fact(pr.state)] if pr.state != "open" else []
                recent.append(row(key_of(pr), [fact(said), fact("at", at=r.times[-1]), *ended], asdict(pr), icon="commented" if said == "reviewed" else said))
        now = datetime.now()
        return {"type": "home", "reach": reach, "known": "" if remote is None else "all" if remote["whole"] else "open", "date": {"day": DAYS[now.weekday()], "n": now.day, "month": MONTHS[now.month - 1]}, "counts": list(counts.values()), "ready": real(ready),
                "feedback": real(feedback), "waiting": real(waiting), "fresh": real(fresh), "recent": real(recent)[:KEPT]}


def key_of(pr: PullRequest) -> tuple:
    return pr.repo, pr.number


def real(rows: list) -> list[dict]:
    return [r for r in rows if r]


def fact(key: str, n: int = 0, at: float | None = None, who: str = "") -> dict:
    """One thing to say about a pull request. The app has the words for it."""
    return {"key": key, "n": n, "who": who, "when": when(at) if at is not None else moment("")}


def moment(unit: str, n: int = 0, day: str = "", month: str = "") -> dict:
    return {"unit": unit, "n": n, "day": day, "month": month}


def first_line(text: str) -> str:
    return next((line.strip("*# ") for line in text.splitlines() if line.strip("*# ")), "")[:200]


def when(at: float, now: datetime | None = None) -> dict:
    now = now or datetime.now().astimezone()
    then = datetime.fromtimestamp(at, now.tzinfo)
    seconds, days = (now - then).total_seconds(), (now.date() - then.date()).days
    if seconds < 60:
        return moment("now")
    if seconds < 3600:
        return moment("minutes", int(seconds // 60))
    if days == 0 or seconds < 6 * 3600:
        return moment("hours", int(seconds // 3600))
    if days == 1:
        return moment("yesterday")
    return moment("weekday", day=DAYS[then.weekday()]) if days < 7 else moment("date", then.day, month=MONTHS[then.month - 1])


@cache
def first_weekday() -> int:
    """The day a week starts on in macOS, with Monday as 0."""
    script = "ObjC.import('Foundation'); $.NSCalendar.currentCalendar.firstWeekday"
    try:
        done = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True, timeout=10)
        return (int(done.stdout) - 2) % 7
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def starts(now: datetime, weekday: int | None = None) -> dict:
    """When today, this week and this month began, on this Mac's clock."""
    midnight = datetime(now.year, now.month, now.day)
    back = (now.weekday() - (first_weekday() if weekday is None else weekday)) % 7
    return {"today": midnight.timestamp(), "week": (midnight - timedelta(days=back)).timestamp(), "month": midnight.replace(day=1).timestamp()}


def from_hosts(repos: list[dict]):
    """First what is open, which is quick, then everything. With a single host its failure still reaches the
    caller as before (shown as offline); with several, one host's failure no longer blanks the others' results."""
    if not repos:
        yield {"waiting": [], "reviewed": [], "whole": True}
        return
    since = min(starts(datetime.now().astimezone()).values())
    groups = [(host, group) for host, group in grouped(repos) if host.features.waiting or host.features.reviewed]

    def safe(future) -> list:
        try:
            return future.result()
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
            if len(groups) == 1:
                raise
            return []

    with ThreadPoolExecutor(3 * len(groups) or 1) as pool:
        jobs = []
        for host, group in groups:
            me = host.viewer()
            asking = pool.submit(host.waiting_for, group) if host.features.waiting else NONE
            live, closed = (pool.submit(host.reviewed_by, group, me, since, on) if host.features.reviewed else NONE for on in (True, False))
            jobs.append((asking, live, closed))
        waiting = sorted((w for asking, _, _ in jobs for w in safe(asking)), key=lambda w: w.asked_at)
        for whole in (False, True):
            found = [r for _, live, closed in jobs for r in safe(live) + (safe(closed) if whole else [])]
            reviewed = sorted(found, key=lambda r: r.times[-1], reverse=True)
            yield {"waiting": waiting, "reviewed": reviewed, "whole": whole}
