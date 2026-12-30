"""Private questions about a whole pull request. They are never shared or posted."""
import asyncio, subprocess

import localgit
from agents import cli, prompts, review, sdk
from config import settings
from hosts import get


class Chats:
    def chat(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        name, question = repo["name"], args["question"].strip()
        if not question:
            raise ValueError("Type a question first")
        clone = get(repo).bare_clone(repo, self.cache)
        head, tree = localgit.tree(clone, number)
        said = [c for c in self.store.chat(name, number) if c["answer"]]
        id = self.store.ask_chat(name, number, question, head, int(args["again"]), repo["save_notes"])
        self.emit_chat(clone, name, number, emit)
        emit({"type": "status", "text": "Reading the description and comments"})
        about = get(repo).overview(repo, number)
        names, _ = localgit.changes(clone, number, [])
        notes = [prompts.recall(a) for a in self.notes(repo, number, tree, head, set()) if not a["source"] and a["kind"] in ("bug", "concern")]
        root, indexed = self.workspaces.prepare(clone, name, number, emit, cli.indexable(repo))
        emit({"type": "status", "text": "Thinking"})

        def tell(event):
            emit({**event, "text": review.doing(event["text"])} if event["type"] == "status" else event)

        prompt = prompts.chat_for(question, about, names, notes, said)
        answer, _, _ = asyncio.run(sdk.until_stopped(sdk.ask(root, indexed, prompt, tell, settings.brain(repo), prompts.CHAT, 30), emit.closed))
        self.store.answer_chat(id, answer)
        self.emit_chat(clone, name, number, emit)

    def chats(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        if args["action"] == "copy":
            answer = next((c["answer"] for c in self.store.chat(repo["name"], number) if c["id"] == int(args["id"])), "")
            subprocess.run(["pbcopy"], input=answer.encode(), check=True, timeout=5)
            return
        if args["action"] == "clear":
            self.store.clear_chat(repo["name"], number)
        clone = get(repo).bare_clone(repo, self.cache) if self.store.chat(repo["name"], number) else None
        self.emit_chat(clone, repo["name"], number, emit)

    def emit_chat(self, clone, name, number, emit):
        said = self.store.chat(name, number)
        heads = [c["head"] for c in said[1:]] + [localgit.tree(clone, number)[0]] if said else []
        emit({"type": "chat", "repo": name, "number": number, "talks": [
            {"id": c["id"], "question": c["question"], "answer": c["answer"], "moved": c["head"] != after, "commits": localgit.commits_between(clone, c["head"], after)}
            for c, after in zip(said, heads)]})
