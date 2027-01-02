"""Private questions about a whole pull request. They are never shared or posted."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import localgit, platforms
from agents import cli, comments, prompts, review, sdk
from agents.workspace import Workspaces
from api.answers import Answers
from api.elsewhere import Elsewhere
from api.repos import Repos
from config import settings
from pulls import diff, others
from hosts import get
from notes.store import Store


class Chats:
    def __init__(self, store: Store, cache: Path, repos: Repos, workspaces: Workspaces, answers: Answers, elsewhere: Elsewhere):
        self.store, self.cache, self.repos, self.workspaces, self.answers, self.elsewhere = store, cache, repos, workspaces, answers, elsewhere

    def chat(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        name, question = repo["name"], args["question"].strip()
        if not question:
            raise ValueError("Type a question first")
        clone = get(repo).bare_clone(repo, self.cache)
        head, tree = localgit.tree(clone, number)
        wrote = self.store.chat_drafts(name, number)
        said = [{**c, "answer": comments.recalled({**c, "comments": wrote.get(f"chat{c['id']}", [])})} for c in self.store.chat(name, number) if c["answer"]]
        id = self.store.ask_chat(name, number, question, head, int(args["again"]), repo["save_notes"])
        self.emit_chat(clone, name, number, emit)
        emit({"type": "status", "text": "Reading the description and comments"})
        with ThreadPoolExecutor(2) as pool:
            about, rest = pool.submit(get(repo).overview, repo, number), pool.submit(others.gather, repo, clone, number, self.cache)
            about, rest = about.result(), rest.result()
        more, *tools = self.elsewhere.offer(repo, question, emit)
        names, _ = localgit.changes(clone, number, [])
        notes = [prompts.recall(a) for a in self.answers.notes(repo, number, tree, head, set()) if not a["source"] and a["kind"] in ("bug", "concern")]
        root, indexed = self.workspaces.prepare(clone, name, number, emit, cli.indexable(repo))
        emit({"type": "status", "text": "Thinking"})

        def tell(event):
            emit({**event, "text": review.doing(event["text"])} if event["type"] == "status" else event)

        prompt = prompts.chat_for(question, about, names, notes, said, prompts.others_for(*rest) + more)
        answer, _, _ = asyncio.run(sdk.until_stopped(sdk.ask(root, indexed, prompt, tell, settings.brain(repo), prompts.CHAT, 30, rest[1], *tools), emit.closed))
        if comments.BLOCK.search(answer):
            answer = self.place_comments(clone, name, number, answer, f"chat{id}")
            self.answers.emit(clone, name, number, emit)
        self.store.answer_chat(id, answer)
        self.emit_chat(clone, name, number, emit)

    def place_comments(self, clone, name, number, answer, origin) -> str:
        """Puts the comments of an answer in the draft and returns the rest of the answer."""
        files = {f["path"]: f for f in diff.parse_patch(*localgit.stored_patch(clone, number), limit=None)}
        answer, placed = comments.taken(answer, files)
        for one in placed:
            self.store.draft_from_chat(name, number, {**one, "origin": origin})
        return answer

    def show(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        if args["action"] == "copy":
            answer = next((c["answer"] for c in self.store.chat(repo["name"], number) if c["id"] == int(args["id"])), "")
            platforms.here().require("copy", "copy")
            platforms.here().copy(answer)
            return
        if args["action"] == "clear":
            self.store.clear_chat(repo["name"], number)
        clone = get(repo).bare_clone(repo, self.cache) if self.store.chat(repo["name"], number) else None
        self.emit_chat(clone, repo["name"], number, emit)

    def emit_chat(self, clone, name, number, emit):
        said, wrote = self.store.chat(name, number), self.store.chat_drafts(name, number)
        heads = [c["head"] for c in said[1:]] + [localgit.tree(clone, number)[0]] if said else []
        emit({"type": "chat", "repo": name, "number": number, "talks": [
            {"id": c["id"], "question": c["question"], "answer": c["answer"], "moved": c["head"] != after, "commits": localgit.commits_between(clone, c["head"], after),
             "comments": [{"id": f"d{d['id']}", "path": d["path"], "side": d["side"], "first": d["first"], "last": d["last"], "body": d["body"], "state": d["state"]} for d in wrote.get(f"chat{c['id']}", [])]}
            for c, after in zip(said, heads)]})
