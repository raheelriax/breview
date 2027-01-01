"""The notes, answers and draft of a pull request, as the app shows them next to the code."""
import localgit
from api.repos import Repos
from notes.store import Store, taken
from pulls import diff


class Answers:
    def __init__(self, store: Store, repos: Repos):
        self.store, self.repos = store, repos

    def notes(self, repo, number, tree, head, paths) -> list[dict]:
        """Everything known about these files that this repository's settings allow."""
        def wanted(a):
            if a["author"] and not repo["share"]:
                return False
            if not a["source"] or repo["other_prs"] == "all":
                return True
            return repo["other_prs"] == "current" and not (a["kind"] == "about" and a["outdated"])
        return [a for a in self.store.annotations(repo["name"], number, tree, head, paths) if wanted(a)]

    def emit(self, clone, name, number, emit):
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
