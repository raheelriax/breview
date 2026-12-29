"""Reviews by the agent."""
import asyncio, hashlib, subprocess, threading, time

from agents import cli, review, sdk
from config import commands, settings
from github import client, diff
from notes import share


class Reviews:
    def review(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        name, clone = repo["name"], client.bare_clone(repo, self.cache)
        head, tree = client.tree(clone, number)
        files = [f for f in diff.parse_patch(*client.stored_patch(clone, number), limit=None) if f["rows"]]
        if repo["prompt"]:
            mark = hashlib.sha256(repo["prompt"].encode()).hexdigest()[:8]
            files = [{**f, "digest": f"{f['digest']}-{mark}"} for f in files]
        seen = self.store.reviewed(name, number)
        skipped = [f for f in files if review.SKIPPED.search(f["path"])]
        todo = [f for f in files if f not in skipped and seen.get(f["path"]) != f["digest"]]
        if not todo:
            drafted = self.after_review(repo, number, tree, head, True, time.time())
            self.emit_answers(clone, name, number, emit)
            emit({"type": "status", "text": review.outcome(0, 0, len(skipped)) + drafted})
            return
        root, indexed = self.workspaces.prepare(clone, name, number, emit, cli.indexable(repo))
        emit({"type": "status", "text": f"Reviewing {len(todo)} files"})
        known = [a for a in self.notes(repo, number, tree, head, {f["path"] for f in todo}) if not (a["source"] and a["outdated"])]
        title = next((p["title"] for p in self.store.prs() if (p["repo"], p["number"]) == (name, number)), "")
        names, _ = client.changes(clone, number, [])
        shown, began = 0.0, time.time()

        def save(note):
            nonlocal shown
            self.store.add_note(name, number, {**note, "oid": tree.get(note["path"], "missing")}, repo["save_notes"])
            if time.time() - shown > 1:
                shown = time.time()
                self.emit_answers(clone, name, number, emit)

        work = review.review(root, indexed, title, names, todo, known, seen,
                             lambda paths: self.store.start_review(name, number, paths), save,
                             lambda key, digest: self.store.finish_review(name, number, {key: digest}, repo["save_notes"]), emit,
                             *review.guides(repo["skills"], browse=not settings.unattended(repo), asked=commands.expand(repo["prompt"], repo.get("path"))), settings.brain(repo))
        try:
            done = asyncio.run(sdk.until_stopped(work, emit.closed))
            drafted = self.after_review(repo, number, tree, head, len(done) == len(todo), began)
            drafted += self.share_notes(repo, clone, number)
        finally:
            self.emit_answers(clone, name, number, emit)
        emit({"type": "status", "text": review.outcome(len(done), len(todo) - len(done), len(skipped)) + drafted})

    def share_notes(self, repo, clone, number) -> str:
        if not (repo["share"] and repo["save_notes"]):
            return ""
        try:
            share.sync(self.store, repo, clone, number)
            return " · shared with your team"
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            return f" · not shared yet: {error}"

    def prepare(self, args, _emit):
        repo = self.repos[args["repo"]]
        work = lambda: self.workspaces.prepare(client.bare_clone(repo, self.cache), repo["name"], int(args["number"]), index=cli.indexable(repo))
        threading.Thread(target=work, daemon=True).start()
