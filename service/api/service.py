"""What the app can ask for. Each group of requests has its own file."""
import re, threading
from pathlib import Path

from agents import workspace
from api.adding import Adding
from api.chats import Chats
from api.connections import Connections
from api.drafts import Drafts
from api.elsewhere import Elsewhere
from api.home import Home
from api.options import Options
from api.overview import Overview
from api.pictures import Pictures
from api.pulls import Pulls
from api.questions import Questions
from api.reviews import Reviews
from api.standing import Standing
from api.updates import Updates
from config import settings
import localgit
from pulls import diff
from notes.store import Store, taken

ASKED = re.compile(rf"({settings.REPO.pattern})#\d+")


class Service(Pulls, Options, Drafts, Reviews, Questions, Chats, Connections, Adding):
    def __init__(self, store: Store, cache: Path, config: Path = settings.CONFIG, folder: str = "", asked: str = ""):
        self.store, self.cache, self.config, self.folder = store, cache, config, folder
        self.workspaces, self.posting = workspace.Workspaces(cache), threading.Lock()
        self.steps_told = {}
        self.changing, self.stopping, self.visiting = threading.Lock(), threading.Event(), []
        if named := ASKED.fullmatch(asked):
            self.visiting.append({"name": named[1]})
        self.pictures = Pictures(store, cache)
        self.updates = Updates(store, cache, config)
        self.home = Home(store, lambda: self.repos)
        self.standing = Standing(lambda: self.repos)
        self.elsewhere = Elsewhere(store, lambda: self.repos)
        self.overview = Overview(store, lambda: self.repos)
        self.load()

    def notes(self, repo, number, tree, head, paths) -> list[dict]:
        """Everything known about these files that this repository's settings allow."""
        def wanted(a):
            if a["author"] and not repo["share"]:
                return False
            if not a["source"] or repo["other_prs"] == "all":
                return True
            return repo["other_prs"] == "current" and not (a["kind"] == "about" and a["outdated"])
        return [a for a in self.store.annotations(repo["name"], number, tree, head, paths) if wanted(a)]

    def emit_answers(self, clone, name, number, emit):
        head, tree = localgit.tree(clone, number)
        drafts = self.store.all_drafts(name, number)
        found = [{**a, "taken": taken(a, drafts)} for a in self.notes(self.repos[name], number, tree, head, localgit.changed(clone, number))]
        found += [{**d, "id": f"d{d['id']}", "source": 0, "kind": "draft", "question": "", "answer": d["body"], "outdated": False, "author": ""}
                  for d in self.store.drafts(name, number)]
        summary, verdict = self.store.summary(name, number)
        emit({"type": "answers", "repo": name, "number": number, "answers": [for_app(a) for a in found], "summary": summary, "verdict": verdict})


def for_app(item: dict) -> dict:
    shown = ("id", "source", "path", "side", "first", "last", "code", "kind", "question", "answer", "outdated", "author")
    reply = {"thread": item.get("thread", ""), "resolve": bool(item.get("resolve"))}
    return {**{k: item[k] for k in shown}, **reply, "taken": item.get("taken", ""), "when": diff.ago(item["created"])}
