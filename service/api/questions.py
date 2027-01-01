"""Questions about a line, a range or a file."""
import asyncio
from concurrent.futures import ThreadPoolExecutor

import localgit
from agents import cli, comments, prompts, sdk
from config import settings
from pulls import others
from hosts import get
from notes.store import same_place, same_question


class Questions:
    def ask(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        question = same_question(args["question"])
        if not question:
            raise ValueError("Type a question first")
        clone = get(repo).bare_clone(repo, self.cache)
        head, tree = localgit.tree(clone, number)
        here = [a for a in self.store.answers(repo["name"], number, tree, head) if same_place(a, args)]
        thread = [a for a in self.answers.notes(repo, number, tree, head, {args["path"]}) if a["id"] in args["thread"]]
        label = ":".join(settings.brain(repo)).removeprefix("claude:")
        same = [a for a in here if (a["asked"], a["code"], a["model"]) == (question, args["code"], label)]
        saved = same[-1] if same else None
        wrote = f"chat-line:{question}"
        if saved and wrote not in self.store.chat_drafts(repo["name"], number) and not saved["outdated"] and not args["fresh"] and repo["reuse_answers"]:
            emit({"type": "text", "text": saved["answer"]})
        else:
            with ThreadPoolExecutor(1) as pool:
                rest = pool.submit(others.gather, repo, clone, number, self.cache)
                root, indexed = self.workspaces.prepare(clone, repo["name"], number, emit, cli.indexable(repo))
                rest = rest.result()
            emit({"type": "status", "text": "Thinking" if indexed else "Thinking, without the code index"})
            earlier = [a for a in thread if same_question(a["question"]) != question]
            more, *tools = self.elsewhere.offer(repo, question, emit)
            names, patch = localgit.changes(clone, number, [args["path"]])
            prompt = prompts.prompt_for(args, earlier, saved["answer"] if saved and saved["outdated"] else None, names, patch, prompts.others_for(*rest) + more)
            answer, files, searched = asyncio.run(sdk.until_stopped(sdk.ask(root, indexed, prompt, emit, settings.brain(repo), f"{sdk.SYSTEM} {prompts.POSTING}", 16, rest[1], *tools), emit.closed))
            if comments.BLOCK.search(answer):
                answer = self.chats.place_comments(clone, repo["name"], number, answer, wrote)
            basis = {name: tree.get(name, "missing") for name in {args["path"], *files}}
            self.store.save_answer(args, label, answer, basis, head if searched else None, repo["save_notes"])
        self.answers.emit(clone, repo["name"], number, emit)
