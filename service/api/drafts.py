"""The reviewer's draft, and posting it."""

import subprocess, threading
from pathlib import Path

import localgit
from api.answers import Answers
from api.chats import Chats
from api.overview import Overview
from api.pulls import Pulls
from api.repos import Repos
from pulls import diff, posting
from hosts import get
from notes.store import Store, taken


DECISIONS = {"comment": "COMMENTED", "approve": "APPROVED", "request_changes": "CHANGES_REQUESTED"}


class Drafts:
    def __init__(self, store: Store, cache: Path, repos: Repos, answers: Answers, chats: Chats, pulls: Pulls, overview: Overview):
        self.store, self.cache, self.repos, self.posting = store, cache, repos, threading.Lock()
        self.answers, self.chats, self.pulls, self.overview = answers, chats, pulls, overview

    def draft(self, args, emit):
        repo, number, action = self.repos[args["repo"]], int(args["number"]), args["action"]
        name, body = repo["name"], str(args["body"]).strip()
        if action in ("add", "edit", "reply") and not body:
            raise ValueError("Type a comment first")
        if action == "add":
            self.store.add_draft(name, number, args, own=True)
        elif action == "reply":
            get(repo).require("reply", "replying in a thread")
            self.store.add_reply(name, number, args, args["thread"], bool(args["resolve"]))
        elif action == "edit":
            self.store.edit_draft(name, number, int(args["id"][1:]), body, bool(args.get("resolve")))
        elif action == "remove":
            self.store.close_drafts(name, number, [int(args["id"][1:])], "removed")
        elif action == "summary":
            self.store.set_summary(name, number, body, args["verdict"] if args["verdict"] in posting.VERDICTS else "comment")
        elif action == "post":
            chosen = [d for d in self.store.drafts(name, number) if f"d{d['id']}" == args["id"]]
            if not chosen:
                raise ValueError("This comment was already posted or removed")
            emit({"type": "posted", "text": self.send(repo, number, None, "comment", chosen, args["head"], emit)})
        self.show_draft(repo, number, emit)

    def submit(self, args, emit):
        repo, number, name = self.repos[args["repo"]], int(args["number"]), args["repo"]
        if args["verdict"] not in posting.VERDICTS:
            raise ValueError("Choose comment, approve or request changes")
        self.store.set_summary(name, number, args["summary"], args["verdict"])
        drafts = [d for d in self.store.drafts(name, number) if f"d{d['id']}" in args["ids"]]
        if len(drafts) != len(args["ids"]):
            raise ValueError("Your draft changed. Check it, then submit again")
        text = self.send(repo, number, args["summary"], args["verdict"], drafts, args["head"], emit)
        self.show_draft(repo, number, emit)
        self.pulls.emit_prs(emit)
        emit({"type": "posted", "text": text})

    def send(self, repo, number, summary, verdict, drafts, head, emit) -> str:
        try:
            text = self.post(repo, number, summary, verdict, drafts, head)
        except posting.Unfinished:
            self.show_draft(repo, number, emit)
            self.resolve_posted(repo, number, drafts, emit)
            self.tell_unposted(repo, number, drafts, emit)
            raise
        except Exception:
            self.tell_unposted(repo, number, drafts, emit)
            raise
        self.resolve_posted(repo, number, drafts, emit)
        self.store.keep_review(repo["name"], number, DECISIONS[verdict], head)
        return text

    def tell_unposted(self, repo, number, drafts, emit):
        waiting = {d["id"] for d in self.store.drafts(repo["name"], number)}
        emit({"type": "unposted", "repo": repo["name"], "number": number, "left": sum(d["id"] in waiting for d in drafts), "of": len(drafts)})

    def resolve_posted(self, repo, number, drafts, emit):
        waiting = {d["id"] for d in self.store.drafts(repo["name"], number)}
        for thread in dict.fromkeys(d["thread"] for d in drafts if d["resolve"] and d["id"] not in waiting):
            self.overview.resolve({"repo": repo["name"], "number": number, "id": thread, "on": True}, emit)

    def show_draft(self, repo, number, emit):
        name, clone = repo["name"], get(repo).bare_clone(repo, self.cache)
        self.answers.emit(clone, name, number, emit)
        if self.store.chat_drafts(name, number):
            self.chats.emit_chat(clone, name, number, emit)

    def post(self, repo, number, summary, verdict, drafts, head) -> str:
        """Without a summary, the one in the draft is left alone."""
        with self.posting:
            host = get(repo)
            name, clone = repo["name"], host.bare_clone(repo, self.cache)
            waiting = {d["id"] for d in self.store.drafts(name, number)}
            if not all(d["id"] in waiting for d in drafts):
                raise ValueError("These comments were already posted")
            if verdict != "comment":
                host.require(verdict, posting.VERDICTS[verdict])
            now = host.one_pr(repo, number)
            if not head or {now.head, localgit.tree(clone, number)[0]} != {head}:
                raise ValueError("New commits were pushed. Open the pull request again, check your draft, then submit")
            if verdict != "comment" and not host.features.own_verdict and now.author == host.viewer():
                raise ValueError(f"{host.name} only allows comments on your own pull request")
            files = diff.parse_patch(*localgit.stored_patch(clone, number), limit=None)
            review = posting.build(files, drafts, summary or "", verdict, head)
            if not host.features.line_ranges:
                review["comments"] = [{**c, "first": c["last"], "start": c["end"]} for c in review["comments"]]
            left = posting.unposted(review["comments"], host.own_comments(repo, number)) if review["comments"] else []
            replies = posting.unsaid(review["replies"], host.threads(repo, number)[0], host.viewer()) if review["replies"] else []
            twice, result = len(review["comments"]) - len(left) + len(review["replies"]) - len(replies), posting.NOTHING_SENT
            more = verdict != "comment" or bool(review["body"])
            if left or replies or not twice or more:
                result = host.submit(repo, number, {**review, "comments": left, "replies": replies})
            posted = posting.arrived(review, left, result.comments)
            self.store.close_drafts(name, number, posted, "posted")
            problem = posting.missing(len(drafts), len(posted), result)
            if summary is not None and result.body in ("posted", "skipped"):
                self.store.set_summary(name, number, "", verdict if problem else "comment")
            if problem:
                raise posting.Unfinished(problem)
        count = len(drafts) - twice
        told = f"Posted {count} comment{'' if count == 1 else 's'} to {host.name}" if count else f"Posted your review to {host.name}" if not twice or more else "Nothing new to post"
        return f"{told}, {twice} already there" if twice else told

    def after_review(self, repo, number, tree, head, complete, since, emit, report="") -> str:
        """Drafts the findings. Posts them only when the repository asks for it and nothing of the reviewer's own is in the draft."""
        name, mode = repo["name"], repo["after_review"]
        if mode == "notes":
            return ""
        drafts = self.store.all_drafts(name, number)
        findings = [a for a in self.store.annotations(name, number, tree, head, set()) if a["kind"] in ("bug", "concern") and not a["outdated"] and not a["author"]]
        for a in findings:
            if taken(a, drafts):
                continue
            label = "" if report else "Possible bug: " if a["kind"] == "bug" else "Worth checking: "
            self.store.add_draft(name, number, {**{k: a[k] for k in ("path", "side", "first", "last", "code")}, "body": label + a["answer"], "origin": a["id"]})
        drafts, (summary, verdict) = self.store.drafts(name, number), self.store.summary(name, number)
        report = report if mode == "draft" else ""
        if drafts and (not summary or report and summary in [c["answer"] for c in self.store.chat(name, number)]):
            summary = report or posting.overview(findings)
            self.store.set_summary(name, number, summary, verdict)
        own_work = any(d["own"] or not d["origin"] or d["origin"].startswith("chat") for d in drafts) or verdict != "comment" or summary != posting.overview(findings)
        if not drafts:
            return ""
        new = {a["id"] for a in findings if a["created"] >= since}
        older = any(d["origin"] not in new or d["created"] < since for d in drafts)
        if mode == "post" and complete and not own_work and not older:
            unread = [{**d, "body": posting.unread(d["body"])} for d in drafts]
            try:
                return " · " + self.post(repo, number, f"Automated review, not checked by a person before posting. {summary}", "comment", unread, head)
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
                self.tell_unposted(repo, number, drafts, emit)
                return f" · not posted: {error}"
        kept = ", kept as a draft because it holds your own work" if mode == "post" and own_work else ", kept as a draft because some of it is from an earlier review" if mode == "post" and older else ""
        return f" · {len(drafts)} in your draft{kept}"
