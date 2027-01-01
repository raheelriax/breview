"""Pull requests of the other repositories in the app, for private questions only. An agent review never gets them, because it can be posted."""
import asyncio, re
from collections.abc import Callable

from agents import cli, prompts
from config import settings
import hosts
from notes.store import Store
from pulls import others

NAMED = re.compile(r"(https://[^\s<>()\"']+)|(?<![\w./-])((?:[A-Za-z0-9.:-]+/)*[A-Za-z0-9._-]+)(?:#|/pull/)(\d{1,9})\b")
TOOLS, MOST = ("mcp__elsewhere__list_pull_requests", "mcp__elsewhere__read_pull_request"), 3


class Elsewhere:
    def __init__(self, store: Store, repos: Callable[[], dict]):
        self.store, self.repos = store, repos

    def named(self, repo: dict, question: str) -> tuple[list[tuple], list[str]]:
        """The pull requests a question names as OWNER/NAME#1, NAME#1 or a link, and the names that are not in the app."""
        found, unknown = [], []
        for link, name, number in NAMED.findall(question):
            if link:
                name, number = hosts.parse_link(link) or ("", 0)
                if not name:
                    continue
            full = [n for n in self.repos() if n.lower() == name.lower()] or [n for n in self.repos() if not link and n.lower().endswith(f"/{name}".lower())]
            if len(full) != 1:
                unknown.append(f"{name}#{number}")
            elif full[0] != repo["name"] and (full[0], int(number)) not in found:
                found.append((full[0], int(number)))
        return found[:MOST], unknown

    def offer(self, repo: dict, question: str, emit) -> tuple[list[str], dict, tuple]:
        """What to add to the prompt, and the tool for reading more. Only repositories with the same agent and model are offered,
        so that code never goes to a model that was not chosen for it. A pull request the reviewer names is always read."""
        def read(name, number):
            emit({"type": "status", "text": f"Reading {name}#{number}"})
            return others.read_one(self.repos()[name], number)

        found, unknown = self.named(repo, question)
        texts = []
        for name, number in found:
            try:
                texts.append(read(name, number))
            except (RuntimeError, OSError, ValueError) as error:
                unknown.append(f"{name}#{number} ({error})")
        brain = settings.brain(repo)
        offered = {n for n, r in self.repos().items() if n != repo["name"] and settings.brain(r) == brain}
        reads = brain[0] not in cli.NAMES
        parts = prompts.elsewhere_for(sorted(offered), texts, unknown, reads)
        return (parts, *(self.tools(offered, read) if offered and reads else ({}, ())))

    def tools(self, offered: set, read) -> tuple[dict, tuple]:
        from claude_agent_sdk import create_sdk_mcp_server, tool

        def titles(name):
            return "\n".join(f"#{p['number']} by {p['author']}: {p['title']}" for p in self.store.prs() if p["repo"] == name and p["state"] == "open") or "None are open"

        async def answer(args, work):
            try:
                if args["repository"] not in offered:
                    raise ValueError("repository must be one from the list, written exactly as given")
                text, wrong = await asyncio.to_thread(work), False
            except (RuntimeError, OSError, ValueError, TypeError) as error:
                text, wrong = str(error), True
            return {"content": [{"type": "text", "text": text}], "is_error": wrong}

        @tool("list_pull_requests", "The titles of the open pull requests in another repository of the reviewer", {"repository": str})
        async def list_pull_requests(args):
            return await answer(args, lambda: titles(args["repository"]))

        @tool("read_pull_request", "The description and diff of a pull request in another repository of the reviewer", {"repository": str, "number": int})
        async def read_pull_request(args):
            return await answer(args, lambda: read(args["repository"], int(args["number"])))

        return {"elsewhere": create_sdk_mcp_server("elsewhere", tools=[list_pull_requests, read_pull_request])}, TOOLS
