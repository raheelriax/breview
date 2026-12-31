"""The reviewer's draft, and posting it to GitHub."""

import localgit
from github import diff, posting
from hosts import get
from notes.store import taken


DECISIONS = {"comment": "COMMENTED", "approve": "APPROVED", "request_changes": "CHANGES_REQUESTED"}


class Drafts:
    def draft(self, args, emit):
        repo, number, action = self.repos[args["repo"]], int(args["number"]), args["action"]
        name, body = repo["name"], str(args["body"]).strip()
        if action in ("add", "edit") and not body:
            raise ValueError("Type a comment first")
        if action == "add":
            self.store.add_draft(name, number, args, own=True)
        elif action == "edit":
            self.store.edit_draft(name, number, int(args["id"][1:]), body)
        elif action == "remove":
            self.store.close_drafts(name, number, [int(args["id"][1:])], "removed")
        elif action == "summary":
            self.store.set_summary(name, number, body, args["verdict"] if args["verdict"] in posting.EVENTS else "comment")
        elif action == "post":
            chosen = [d for d in self.store.drafts(name, number) if f"d{d['id']}" == args["id"]]
            if not chosen:
                raise ValueError("This comment was already posted or removed")
            emit({"type": "posted", "text": self.post(repo, number, None, "comment", chosen, args["head"])})
            self.store.keep_review(name, number, DECISIONS["comment"], args["head"])
        clone = get(repo).bare_clone(repo, self.cache)
        self.emit_answers(clone, name, number, emit)
        if self.store.chat_drafts(name, number):
            self.emit_chat(clone, name, number, emit)

    def submit(self, args, emit):
        repo, number, name = self.repos[args["repo"]], int(args["number"]), args["repo"]
        if args["verdict"] not in posting.EVENTS:
            raise ValueError("Choose comment, approve or request changes")
        self.store.set_summary(name, number, args["summary"], args["verdict"])
        drafts = [d for d in self.store.drafts(name, number) if f"d{d['id']}" in args["ids"]]
        if len(drafts) != len(args["ids"]):
            raise ValueError("Your draft changed. Check it, then submit again")
        text = self.post(repo, number, args["summary"], args["verdict"], drafts, args["head"])
        self.store.keep_review(name, number, DECISIONS[args["verdict"]], args["head"])
        clone = get(repo).bare_clone(repo, self.cache)
        self.emit_answers(clone, name, number, emit)
        if self.store.chat_drafts(name, number):
            self.emit_chat(clone, name, number, emit)
        self.emit_prs(emit)
        emit({"type": "posted", "text": text})

    def post(self, repo, number, summary, verdict, drafts, head) -> str:
        """Without a summary, the one in the draft is left alone."""
        with self.posting:
            host = get(repo)
            name, clone = repo["name"], host.bare_clone(repo, self.cache)
            waiting = {d["id"] for d in self.store.drafts(name, number)}
            if not all(d["id"] in waiting for d in drafts):
                raise ValueError("These comments were already posted")
            now = host.one_pr(repo, number)
            if not head or {now["head"], localgit.tree(clone, number)[0]} != {head}:
                raise ValueError("New commits were pushed. Open the pull request again, check your draft, then submit")
            if verdict != "comment" and now["author"] == host.viewer(repo):
                raise ValueError("GitHub only allows comments on your own pull request")
            files = diff.parse_patch(*localgit.stored_patch(clone, number), limit=None)
            review = posting.build(files, drafts, summary or "", verdict, head)
            left = posting.unposted(review["comments"], host.own_comments(repo, number)) if review["comments"] else []
            twice, duplicate_ids = len(review["comments"]) - len(left), {c["draft_id"] for c in review["comments"]} - {c["draft_id"] for c in left}
            review["comments"] = left
            if left or not twice or verdict != "comment" or review["body"] != posting.BELOW:
                result = host.submit(repo, number, review)
                posted = duplicate_ids | {d["id"] for d in drafts if result["comments"].get(d["id"]) == "posted"}
                self.store.close_drafts(name, number, list(posted), "posted")
                if result["verdict"] == "failed":
                    raise RuntimeError(result["error"] or "The host refused the review")
                if summary is not None and result["body"] in ("posted", "skipped"):
                    self.store.set_summary(name, number, "", "comment")
            else:
                self.store.close_drafts(name, number, [d["id"] for d in drafts], "posted")
                if summary is not None:
                    self.store.set_summary(name, number, "", "comment")
        count = len(drafts) - twice
        told = f"Posted {count} comment{'' if count == 1 else 's'} to GitHub" if count else "Posted your review to GitHub" if not twice or review["body"] != posting.BELOW else "Nothing new to post"
        return f"{told}, {twice} already there" if twice else told

    def after_review(self, repo, number, tree, head, complete, since, report="") -> str:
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
            return " · " + self.post(repo, number, f"Automated review, not checked by a person before posting. {summary}", "comment", unread, head)
        kept = ", kept as a draft because it holds your own work" if mode == "post" and own_work else ", kept as a draft because some of it is from an earlier review" if mode == "post" and older else ""
        return f" · {len(drafts)} in your draft{kept}"
