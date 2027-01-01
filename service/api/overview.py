"""The Overview page: the description, the threads in the code and the conversation. Each part loads on its own."""
import json, subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace

from hosts import get
from notes.store import Store
from pulls import diff

FAILURES = (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)
CODE_MOST = 6


def text(body: str) -> str:
    return diff.shown(diff.plain(body).expandtabs(4))


class Overview:
    def __init__(self, store: Store, repos: Callable[[], dict]):
        self.store, self.repos = store, repos

    def show(self, args, emit):
        repo, number = self.repos()[args["repo"]], int(args["number"])
        host, key = get(repo), {"repo": repo["name"], "number": number}
        host.require("pulls", "pull requests")
        since = self.store.visit(repo["name"], number, args["fresh"])
        with ThreadPoolExecutor(2) as pool:
            jobs = {pool.submit(self.about_event, host, repo, number): "about", pool.submit(self.talk_event, host, repo, number, since): "talk"}
            for job in as_completed(jobs):
                try:
                    emit({"type": jobs[job], **key, **job.result(), "failed": ""})
                except FAILURES as error:
                    emit({"type": f"{jobs[job]}_failed", **key, "failed": failure(error, host.name)})

    def about_event(self, host, repo, number) -> dict:
        found = host.description(repo, number)
        return {"author": found.author, "body": text(found.body), "when": diff.ago(found.created), "edited": found.edited, "url": found.url}

    def resolve(self, args, emit):
        repo, number, on = self.repos()[args["repo"]], int(args["number"]), bool(args["on"])
        host = get(repo)
        host.require("resolve", "resolving threads")
        said = {"type": "resolved", "repo": repo["name"], "number": number, "id": args["id"], "on": on}
        try:
            host.set_resolved(repo, number, args["id"], on)
            emit({**said, "failed": ""})
        except FAILURES as error:
            emit({**said, "failed": failure(error, host.name)})

    def reply(self, args, emit):
        """Posts at once: in a thread, or on the whole pull request when there is no thread."""
        repo, number, thread, body = self.repos()[args["repo"]], int(args["number"]), args["id"], str(args["body"]).strip()
        host = get(repo)
        if not body:
            raise ValueError("Type a comment first")
        host.require("reply" if thread else "conversation", "replying in a thread" if thread else "comments on the whole pull request")
        said = {"type": "replied", "repo": repo["name"], "number": number, "id": thread}
        try:
            host.reply(repo, number, thread, body) if thread else host.comment(repo, number, body)
        except FAILURES as error:
            emit({**said, "failed": failure(error, host.name)})
            return
        emit({**said, "failed": ""})
        if thread and args["resolve"]:
            self.resolve({**args, "on": True}, emit)

    def with_code(self, host, repo, number, threads) -> list:
        bare = lambda t: not t.hunk and t.line and t.path and not t.outdated
        if not any(map(bare, threads)):
            return threads
        try:
            _, patch = host.read_pr(repo, number)
        except FAILURES:
            return threads
        return [replace(t, hunk=diff.hunk_to(patch, t.path, t.side, t.line)) if bare(t) else t for t in threads]

    def talk_event(self, host, repo, number, since) -> dict:
        with ThreadPoolExecutor(3) as pool:
            me, found = pool.submit(host.viewer), pool.submit(host.threads, repo, number)
            said = pool.submit(host.conversation, repo, number) if host.features.conversation else None
            me, (threads, total), said = me.result(), found.result(), said.result() if said else []
        threads = self.with_code(host, repo, number, threads)
        fresh = lambda one: since is not None and one.created > since and one.author != me
        comment = lambda c: {"author": c.author, "body": text(c.body), "when": diff.ago(c.created), "fresh": fresh(c)}

        def thread(t):
            code = diff.thread_code(t)
            return {"id": t.id, "path": t.path or "", "side": t.side, "line": t.line or 0, "first": t.lines[0] if t.lines else 0, "last": t.lines[1] if t.lines else 0, "outdated": t.outdated,
                    "resolved": t.resolved, "by": "you" if t.resolved_by == me else t.resolved_by, "resolve": host.features.resolve and t.may_resolve, "reply": host.features.reply and t.may_reply, "url": t.url, "review": t.review,
                    "code": code[:CODE_MOST], "more": max(len(code) - CODE_MOST, 0), "comments": [comment(c) for c in t.comments]}
        placed = sorted((t for t in threads if t.comments), key=lambda t: (t.path or "", t.lines[-1:] or [0]))
        started = {}
        for t in placed:
            started[t.review] = started.get(t.review, 0) + 1
        return {"total": total, "threads": [thread(t) for t in placed],
                "remarks": [{**comment(r), "id": r.id, "bot": r.bot, "verdict": r.verdict, "url": r.url, "threads": started.get(r.id, 0) if r.verdict else 0} for r in said]}


def failure(error: Exception, name: str) -> str:
    if isinstance(error, (RuntimeError, ValueError)) and str(error) and not isinstance(error, json.JSONDecodeError):
        return f"{name} said: {' '.join(diff.shown(str(error)).split())[:200]}"
    return f"{name} did not answer."
