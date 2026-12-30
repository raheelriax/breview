"""Private questions about a whole pull request. They are never shared or posted."""
import asyncio, subprocess
from concurrent.futures import ThreadPoolExecutor

from agents import cli, prompts, review, sdk
from config import settings
from github import client, others


class Chats:
    def chat(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        name, question = repo["name"], args["question"].strip()
        if not question:
            raise ValueError("Type a question first")
        clone = client.bare_clone(repo, self.cache)
        head, tree = client.tree(clone, number)
        said = [c for c in self.store.chat(name, number) if c["answer"]]
        id = self.store.ask_chat(name, number, question, head, int(args["again"]), repo["save_notes"])
        self.emit_chat(clone, name, number, emit)
        emit({"type": "status", "text": "Reading the description and comments"})
        with ThreadPoolExecutor(2) as pool:
            about, rest = pool.submit(client.overview, repo, number), pool.submit(others.gather, repo, clone, number, self.cache)
            about, rest = about.result(), rest.result()
        more, *tools = self.elsewhere(repo, question, emit)
        names, _ = client.changes(clone, number, [])
        notes = [prompts.recall(a) for a in self.notes(repo, number, tree, head, set()) if not a["source"] and a["kind"] in ("bug", "concern")]
        root, indexed = self.workspaces.prepare(clone, name, number, emit, cli.indexable(repo))
        emit({"type": "status", "text": "Thinking"})

        def tell(event):
            emit({**event, "text": review.doing(event["text"])} if event["type"] == "status" else event)

        prompt = prompts.chat_for(question, about, names, notes, said, prompts.others_for(*rest) + more)
        answer, _, _ = asyncio.run(sdk.until_stopped(sdk.ask(root, indexed, prompt, tell, settings.brain(repo), prompts.CHAT, 30, rest[1], *tools), emit.closed))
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
        clone = client.bare_clone(repo, self.cache) if self.store.chat(repo["name"], number) else None
        self.emit_chat(clone, repo["name"], number, emit)

    def emit_chat(self, clone, name, number, emit):
        said = self.store.chat(name, number)
        heads = [c["head"] for c in said[1:]] + [client.tree(clone, number)[0]] if said else []
        emit({"type": "chat", "repo": name, "number": number, "talks": [
            {"id": c["id"], "question": c["question"], "answer": c["answer"], "moved": c["head"] != after, "commits": client.commits_between(clone, c["head"], after)}
            for c, after in zip(said, heads)]})
