"""The Home page: what waits for the user, and what they reviewed."""
import subprocess
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta
from functools import cache

from pulls import diff
from hosts import grouped
from hosts.answers import PullRequest
from notes.store import Store

DECIDED = {"APPROVED": ("approved", "you approved"), "CHANGES_REQUESTED": ("changes", "you requested changes"), "COMMENTED": ("commented", "you commented")}
KEPT = 54
NONE = Future()
NONE.set_result([])


class Home:
    def __init__(self, store: Store, repos: Callable[[], dict]):
        self.store, self.repos, self.reviewed_there = store, repos, None

    def show(self, _args, emit):
        """Sends what is on this Mac at once, and what the hosts know when it arrives."""
        emit(self.event(self.reviewed_there, "ok" if self.reviewed_there else "loading"))
        try:
            for found in from_hosts(list(self.repos().values())):
                if found["whole"]:
                    self.reviewed_there = found
                if found["whole"] or not self.reviewed_there:
                    emit(self.event(found, "ok" if found["whole"] else "loading"))
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
            emit(self.event(self.reviewed_there, "offline"))

    def see(self, args, _emit):
        self.store.see(args["repo"], int(args["number"]))

    def event(self, remote: dict | None, reach: str) -> dict:
        repos, known = self.repos(), {(p["repo"], p["number"]): p for p in self.store.prs()}

        def row(key, about, pr=None, **more):
            settings = repos.get(key[0])
            pr = {"session": "", "custom": "", **(pr or {}), **known.get(key, {})}
            if not settings or "title" not in pr:
                return None
            pr |= {"mode": settings["after_review"], "notes": settings["show_notes"], "confirm": settings["confirm_submit"], "fold": settings["fold_viewed"], "split": settings["diff_view"] == "split"}
            return {"pr": pr, "about": f"{key[0].split('/')[-1]} #{key[1]} · {about}", "icon": "", "bugs": 0, "checks": 0, "line": "", "unread": 0, **more}

        ready = [row(key, f"{plural(count, 'pending comment')} · edited {when(edited)}") for key, count, edited in self.store.waiting_drafts()]
        feedback = []
        for key, notes, seen in self.store.finished_notes():
            fresh = [n for n in notes if n["created"] > seen]
            if fresh and known.get(key, {}).get("state") == "open":
                worst = min(fresh, key=lambda n: ("bug", "concern").index(n["kind"]) if n["kind"] in ("bug", "concern") else 2)
                unread = "none read" if len(fresh) == len(notes) else f"{len(fresh)} unread"
                feedback.append(row(key, f"finished {when(max(n['created'] for n in notes))} · {plural(len(notes), 'note')}, {unread}",
                                    bugs=sum(n["kind"] == "bug" for n in notes), checks=sum(n["kind"] == "concern" for n in notes),
                                    line=diff.shown(first_line(worst["text"])), unread=len(fresh)))
        found = remote or {"waiting": [], "reviewed": []}
        waiting = [row(key_of(w.pr), f"{w.asked_by} asked {when(w.asked_at)}" if w.asked_by else f"asked {when(w.asked_at)}", asdict(w.pr)) for w in found["waiting"]]
        fresh, recent, counts = [], [], {name: {"repo": name, "today": 0, "week": 0, "month": 0} for name in repos}
        days = starts(datetime.now().astimezone())
        for r in found["reviewed"]:
            pr = r.pr
            icon, said = DECIDED.get(r.decision, ("commented", "you reviewed"))
            for name, start in days.items():
                if pr.repo in counts and r.times[-1] >= start:
                    counts[pr.repo][name] += 1
            if r.commits and pr.state == "open":
                fresh.append(row(key_of(pr), f"{plural(r.commits, 'new commit')}, {when(r.pushed)} · {said}", asdict(pr)))
            else:
                ended = f" · {pr.state}" if pr.state != "open" else ""
                recent.append(row(key_of(pr), f"{said} · {when(r.times[-1])}{ended}", asdict(pr), icon=icon))
        now = datetime.now()
        return {"type": "home", "reach": reach, "known": "" if remote is None else "all" if remote["whole"] else "open", "date": f"{now:%A}, {now.day} {now:%B}", "counts": list(counts.values()), "ready": real(ready),
                "feedback": real(feedback), "waiting": real(waiting), "fresh": real(fresh), "recent": real(recent)[:KEPT]}


def key_of(pr: PullRequest) -> tuple:
    return pr.repo, pr.number


def real(rows: list) -> list[dict]:
    return [r for r in rows if r]


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def first_line(text: str) -> str:
    return next((line.strip("*# ") for line in text.splitlines() if line.strip("*# ")), "")[:200]


def when(at: float, now: datetime | None = None) -> str:
    now = now or datetime.now().astimezone()
    then = datetime.fromtimestamp(at, now.tzinfo)
    seconds, days = (now - then).total_seconds(), (now.date() - then.date()).days
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if days == 0 or seconds < 6 * 3600:
        return f"{int(seconds // 3600)} h ago"
    if days == 1:
        return "yesterday"
    return f"{then:%A}" if days < 7 else f"{then.day} {then:%b}"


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
