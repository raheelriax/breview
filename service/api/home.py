"""The Home page: what waits for the user, and what they reviewed."""
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import cache

from github import diff
from hosts import get

DECIDED = {"APPROVED": ("approved", "you approved"), "CHANGES_REQUESTED": ("changes", "you requested changes"), "COMMENTED": ("commented", "you commented")}
KEPT = 54


class Home:
    def home(self, _args, emit):
        """Sends what is on this Mac at once, and what GitHub knows when it arrives."""
        emit(self.home_event(self.reviewed_on_github, "ok" if self.reviewed_on_github else "loading"))
        try:
            for found in from_github(list(self.repos.values())):
                if found["whole"]:
                    self.reviewed_on_github = found
                if found["whole"] or not self.reviewed_on_github:
                    emit(self.home_event(found, "ok" if found["whole"] else "loading"))
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
            emit(self.home_event(self.reviewed_on_github, "offline"))

    def see(self, args, _emit):
        self.store.see(args["repo"], int(args["number"]))

    def home_event(self, remote: dict | None, reach: str) -> dict:
        repos, known = self.repos, {(p["repo"], p["number"]): p for p in self.store.prs()}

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
        waiting = [row(key_of(p), f"{who} asked {when(at)}" if who else f"asked {when(at)}", p) for p, who, at in found["waiting"]]
        fresh, recent, counts = [], [], {name: {"repo": name, "today": 0, "week": 0, "month": 0} for name in repos}
        days = starts(datetime.now().astimezone())
        for r in found["reviewed"]:
            pr = r["pr"]
            icon, said = DECIDED.get(r["decision"], ("commented", "you reviewed"))
            for name, start in days.items():
                if pr["repo"] in counts and r["times"][-1] >= start:
                    counts[pr["repo"]][name] += 1
            if r["commits"] and pr["state"] == "open":
                fresh.append(row(key_of(pr), f"{plural(r['commits'], 'new commit')}, {when(r['pushed'])} · {said}", pr))
            else:
                ended = f" · {pr['state']}" if pr["state"] != "open" else ""
                recent.append(row(key_of(pr), f"{said} · {when(r['times'][-1])}{ended}", pr, icon=icon))
        now = datetime.now()
        return {"type": "home", "reach": reach, "known": "" if remote is None else "all" if remote["whole"] else "open", "date": f"{now:%A}, {now.day} {now:%B}", "counts": list(counts.values()), "ready": real(ready),
                "feedback": real(feedback), "waiting": real(waiting), "fresh": real(fresh), "recent": real(recent)[:KEPT]}


def key_of(pr: dict) -> tuple:
    return pr["repo"], pr["number"]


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


def stamp(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def from_github(repos: list[dict]):
    """First what is open, which is quick, then everything."""
    if not repos:
        yield {"waiting": [], "reviewed": [], "whole": True}
        return
    # All repos share one host for now; once a second host exists this needs to group repos by host and merge results.
    host = get(repos[0])
    by_name, me = {r["name"].lower(): r for r in repos}, host.viewer()
    since = min(starts(datetime.now().astimezone()).values())
    with ThreadPoolExecutor(3) as pool:
        asking = pool.submit(host.waiting_for, repos)
        live, closed = (pool.submit(host.reviewed_by, repos, me, since, on) for on in (True, False))
        waiting = sorted((asked(p, by_name, me) for p in asking.result()), key=lambda w: w[2])
        for whole in (False, True):
            found = live.result() + (closed.result() if whole else [])
            reviewed = sorted((r for p in found if (r := my_review(p, by_name))), key=lambda r: r["times"][-1], reverse=True)
            yield {"waiting": waiting, "reviewed": reviewed, "whole": whole}


def described(pr: dict, by_name: dict) -> dict:
    repo = by_name[pr["repository"]["nameWithOwner"].lower()]
    return get(repo).summary(repo, {**pr, "author": pr["author"] or {"login": "ghost"}})


def asked(pr: dict, by_name: dict, me: str) -> tuple:
    events = pr["timelineItems"]["nodes"]
    mine = [e for e in events if (e["requestedReviewer"] or {}).get("login") == me] or events
    last = mine[-1] if mine else {"createdAt": pr["createdAt"], "actor": None}
    return described(pr, by_name), (last["actor"] or {}).get("login", ""), stamp(last["createdAt"])


def my_review(pr: dict, by_name: dict) -> dict | None:
    mine = [r for r in pr["reviews"]["nodes"] if r["submittedAt"]]
    if not mine:
        return None
    decided = [r["state"] for r in mine if r["state"] in ("APPROVED", "CHANGES_REQUESTED")]
    seen, at = (mine[-1]["commit"] or {}).get("oid"), stamp(mine[-1]["submittedAt"])
    commits = [n["commit"] for n in pr.get("commits", {"nodes": []})["nodes"]]
    ids = [c["oid"] for c in commits]
    newer = [] if seen == pr["headRefOid"] else commits[ids.index(seen) + 1:] if seen in ids else [c for c in commits if stamp(c["committedDate"]) > at]
    return {"pr": described(pr, by_name), "decision": decided[-1] if decided else mine[-1]["state"], "head": seen, "times": [stamp(r["submittedAt"]) for r in mine],
            "commits": len(newer), "pushed": stamp(newer[-1]["committedDate"]) if newer else 0}
