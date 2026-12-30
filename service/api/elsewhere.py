"""Pull requests of the other repositories in the app, for private questions only. An agent review never gets them, because it can be posted."""
import asyncio, re

from agents import cli, prompts
from config import settings
from github import others

NAMED = re.compile(r"(?<![\w./-])(?:https://github\.com/)?((?:[A-Za-z0-9-]+/)?[A-Za-z0-9._-]+)(?:#|/pull/)(\d{1,9})\b")
TOOL, MOST = "mcp__elsewhere__read_pull_request", 3


class Elsewhere:
    def named(self, repo: dict, question: str) -> tuple[list[tuple], list[str]]:
        """The pull requests a question names as OWNER/NAME#1, NAME#1 or a link, and the names that are not in the app."""
        found, unknown = [], []
        for name, number in NAMED.findall(question):
            full = [n for n in self.repos if name.lower() in (n.lower(), n.lower().split("/")[1])]
            if len(full) != 1:
                unknown.append(f"{name}#{number}")
            elif full[0] != repo["name"] and (full[0], int(number)) not in found:
                found.append((full[0], int(number)))
        return found[:MOST], unknown

    def elsewhere(self, repo: dict, question: str, emit) -> tuple[list[str], dict, tuple]:
        """What to add to the prompt, and the tool for reading more. Only repositories with the same agent and model are offered,
        so that code never goes to a model that was not chosen for it. A pull request the reviewer names is always read."""
        def read(name, number):
            emit({"type": "status", "text": f"Reading {name}#{number}"})
            return others.read_one(self.repos[name], number)

        found, unknown = self.named(repo, question)
        texts = []
        for name, number in found:
            try:
                texts.append(read(name, number))
            except (RuntimeError, OSError, ValueError) as error:
                unknown.append(f"{name}#{number} ({error})")
        brain = settings.brain(repo)
        offered = {n for n, r in self.repos.items() if n != repo["name"] and settings.brain(r) == brain}
        titles = [f"{p['repo']}#{p['number']} by {p['author']}: {p['title']}" for p in self.store.prs() if p["repo"] in offered and p["state"] == "open"]
        reads = brain[0] not in cli.NAMES
        parts = prompts.elsewhere_for(titles[:80], texts, unknown, reads)
        return (parts, *(tools(offered, read) if titles and reads else ({}, ())))


def tools(offered: set, read) -> tuple[dict, tuple]:
    from claude_agent_sdk import create_sdk_mcp_server, tool

    @tool("read_pull_request", "Read the description and diff of a pull request in another repository of the reviewer", {"repository": str, "number": int})
    async def read_pull_request(args):
        try:
            if args["repository"] not in offered:
                raise ValueError("repository must be one from the list, written exactly as given")
            text, wrong = await asyncio.to_thread(read, args["repository"], int(args["number"])), False
        except (RuntimeError, OSError, ValueError, TypeError) as error:
            text, wrong = str(error), True
        return {"content": [{"type": "text", "text": text}], "is_error": wrong}

    return {"elsewhere": create_sdk_mcp_server("elsewhere", tools=[read_pull_request])}, (TOOL,)
