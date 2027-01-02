"""The list of pull requests, and opening one."""
import json, subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import localgit, platforms
from agents.workspace import Workspaces
from api import home, trouble
from api.answers import Answers
from api.repos import Repos
from api.standing import Standing
from config import settings
from pulls import diff
from hosts import described, get, grouped, signed_out
from notes import share
from notes.store import Store

BATCH = 400
OLD_SORTS = {"newest": "created", "oldest": "created"}

STATES = {"A": "added", "D": "deleted", "R": "renamed"}


def about(pr: dict, facts: dict, now: datetime) -> dict:
    """What the list filters by: the user's review, pending comments, the agent's review and the days since the last change."""
    key = pr["repo"], pr["number"]
    decision, head = facts["mine"].get(key, ("", ""))
    then = datetime.fromisoformat(pr["updated"].replace("Z", "+00:00")).astimezone(now.tzinfo) if pr["updated"] else now
    return {"mine": home.DECIDED.get(decision, "commented") if decision else "", "moved": bool(decision) and head != pr["head"],
            "pending": key in facts["pending"], "agent": facts["agent"].get(key, ""), "days": max((now.date() - then.date()).days, 0), "size": pr.get("size", 0)}


class Pulls:
    def __init__(self, store: Store, cache: Path, repos: Repos, workspaces: Workspaces, answers: Answers, standing: Standing):
        self.store, self.cache, self.repos, self.workspaces, self.answers, self.standing = store, cache, repos, workspaces, answers, standing

    def list_prs(self, _args, emit):
        sort = self.store.pref("sort", "updated")
        emit(platforms.described())
        emit(described(list(self.repos.values())))
        emit({"type": "prefs", "group": self.store.pref("group", "repo"), "then": self.store.pref("then", "none"),
              "hide_list": bool(self.store.pref("hide_list", "")), "hide_tree": bool(self.store.pref("hide_tree", "")),
              "list_wide": int(self.store.pref("list_wide", "0")), "tree_wide": int(self.store.pref("tree_wide", "0")),
              "zoom": int(self.store.pref("zoom", "100")), "sort": OLD_SORTS.get(sort, sort),
              "flip": bool(self.store.pref("flip", "yes" if sort == "oldest" else "")), "filters": self.filters(), "repos": list(self.repos), "shut": json.loads(self.store.pref("shut", "[]")), "agent": bool(self.store.pref("agent", "")), "notify": bool(self.store.pref("notify", "")), "mute": json.loads(self.store.pref("mute", "[]")), "offered": bool(self.store.pref("offered", ""))})
        self.emit_prs(emit)
        self.repos.visit_folder()
        with ThreadPoolExecutor(8) as pool:
            jobs = {name: pool.submit(self.refresh, repo) for name, repo in self.repos.items()}
            jobs["Your reviews"] = pool.submit(self.refresh_mine)
        self.emit_prs(emit)
        for name, job in jobs.items():
            if job.exception():
                emit({"type": "error", "text": f"{name}: {job.exception()}"})
        emit({"type": "signed_out", "ids": signed_out({name: job.exception() for name, job in jobs.items() if job.exception() and name in self.repos}, self.repos)})
        self.standing.refresh()
        self.emit_prs(emit)

    def refresh(self, repo: dict):
        host = get(repo)
        if not host.features.pulls:
            return
        current = host.open_prs(repo)
        self.store.replace_open(repo["name"], [asdict(p) for p in current])
        live = {p.number for p in current}
        for pr in self.store.prs():
            if pr["repo"] == repo["name"] and pr["state"] == "open" and pr["number"] not in live:
                now = host.one_pr(repo, pr["number"])
                self.store.save(asdict(now))
                if now.state != "open":
                    self.workspaces.remove(host.bare_clone(repo, self.cache), repo["name"], pr["number"])

    def filters(self) -> list[str]:
        """The chosen filters. Repositories hidden before there were filters become a filter on the others."""
        hidden = json.loads(self.store.pref("hidden", "[]"))
        return json.loads(self.store.pref("filters", json.dumps([f"repo:{name}" for name in self.repos if name not in hidden] if hidden else [])))

    def refresh_mine(self):
        for host, group in grouped(list(self.repos.values())):
            if not host.features.reviewed:
                continue
            for review in host.my_reviews(group):
                self.store.keep_review(review.pr.repo, review.pr.number, review.decision, review.head)

    def emit_prs(self, emit):
        repos, now, facts = self.repos, datetime.now().astimezone(), self.store.facts()
        emit({"type": "prs", "prs": [{**p, **about(p, facts, now), **self.standing.of(p["repo"], p["number"]), "mode": r["after_review"], "notes": r["show_notes"], "confirm": r["confirm_submit"], "fold": r["fold_viewed"], "split": r["diff_view"] == "split"}
                                     for p in self.store.prs() if (r := repos.get(p["repo"])) and get(r).features.pulls]})

    def open_pr(self, args, emit):
        repo, number, host = self.repos[args["repo"]], int(args["number"]), get(self.repos[args["repo"]])
        host.require("pulls", "pull requests")
        emit({"type": "status", "text": "Fetching changes"})
        with ThreadPoolExecutor(4) as pool:
            seen = pool.submit(host.viewed, repo, number) if host.features.viewed else None
            fresh, talk = pool.submit(host.one_pr, repo, number), pool.submit(host.threads, repo, number)
            clone = pool.submit(host.bare_clone, repo, self.cache)
            try:
                now, (threads, total), clone = fresh.result(), talk.result(), clone.result()
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
                if trouble.why(error) == "gone":
                    error.who = host.connection.account or next(iter(host.accounts(host.connection.server)), "")
                raise
        files, pr = diff.parse_patch(*host.patch(clone, repo, now)), asdict(now)
        viewed = self.viewed_files(host, repo, number, clone, files, seen, emit)
        files += diff.outside(files, threads)
        self.store.save(pr)
        self.store.open_session(pr)
        start, rows, listed = 0, [], []
        for file in files:
            mine = [t for t in threads if t.path in (file["path"], file["from"])]
            body = [diff.row("file", file["path"]), *diff.with_threads(file, mine)]
            listed.append({"path": file["path"], "old": file["from"], "state": STATES.get(file.get("status"), "changed"), "added": file["added"], "deleted": file["deleted"],
                           "row": start, "digest": file["digest"], "viewed": file["path"] in viewed,
                           "comments": len(mine)})
            rows += body
            start += len(body)
        emit({"type": "files", "head": pr["head"], "files": listed, "total": len(rows), "start": self.auto_start(repo, pr)})
        for at in range(0, len(rows), BATCH):
            emit({"type": "rows", "rows": rows[at:at + BATCH]})
        self.answers.emit(clone, repo["name"], number, emit)
        if share.on(repo):
            try:
                if share.sync(self.store, repo, clone, number):
                    self.answers.emit(clone, repo["name"], number, emit)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                emit({"type": "status", "text": f"Team notes not updated: {error}"})
        if total > len(threads):
            emit({"type": "error", "text": f"Showing {len(threads)} of {total} comment threads"})

    def auto_start(self, repo, pr) -> str:
        """Whether opening this pull request starts an agent review. Findings that post themselves are never started unasked."""
        if pr["state"].lower() != "open" or self.store.reviewed(repo["name"], pr["number"]):
            return "off"
        return "ask" if repo["auto_review"] == "on" and settings.unattended(repo) else repo["auto_review"]

    def set_custom(self, args, _emit):
        self.store.set_custom(args["repo"], int(args["number"]), str(args["name"])[:60])

    def viewed_files(self, host, repo, number, clone, files, seen, emit) -> set[str]:
        try:
            if seen:
                head, marked = seen.result()
                drawn = localgit.run("git", "-C", clone, "rev-parse", f"refs/review/{number}/head").strip()
                if head != drawn:
                    head, marked = host.viewed(repo, number)
                if head == drawn:
                    return marked
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
            emit({"type": "error", "text": f"Viewed files not read from {host.name}: {error}"})
        kept = self.store.viewed(repo["name"], number)
        return {f["path"] for f in files if kept.get(f["path"]) == f["digest"]}

    def set_viewed(self, args, _emit):
        repo, number, path = self.repos[args["repo"]], int(args["number"]), args["path"]
        self.store.set_viewed(args["repo"], number, path, args["digest"], args["on"])
        host = get(repo)
        if host.features.viewed:
            try:
                host.set_viewed(repo, number, args["head"], path, args["on"])
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
                raise RuntimeError(f"Viewed not saved on {host.name}: {error}") from error

    def set_prefs(self, args, _emit):
        for key in ("group", "then"):
            self.store.set_pref(key, str(args[key]))
        for key in ("hide_list", "hide_tree", "agent", "notify", "offered"):
            self.store.set_pref(key, "yes" if args.get(key) else "")
        for key in ("list_wide", "tree_wide"):
            self.store.set_pref(key, str(int(args.get(key, 0))))
        self.store.set_pref("zoom", str(int(args.get("zoom", 100))))
        self.store.set_pref("sort", str(args.get("sort", "updated")))
        self.store.set_pref("flip", "yes" if args.get("flip") else "")
        for key in ("filters", "shut", "mute"):
            self.store.set_pref(key, json.dumps([str(name) for name in args.get(key, [])]))
