"""Where the report of a review by the reviewer's own rules goes: into the draft, and never straight to GitHub."""
import tempfile
import hosts
from pathlib import Path

from api import drafts, service
from config import settings
from notes.store import Store
from tests.helpers import git, note


sent, config = [], Path(tempfile.mkdtemp()) / "config.json"
settings.save({"repos": [{"name": "o/r"}]}, config)
app = service.Service(Store(Path(tempfile.mkdtemp()) / "s.sqlite"), Path(tempfile.mkdtemp()), config)
class PretendHost(hosts.GitHub):
    bare_clone = staticmethod(lambda *_: None)
    one_pr = staticmethod(lambda *_: {"head": "h1", "author": "me"})
    viewer = staticmethod(lambda _repo=None: "me")
    own_comments = staticmethod(lambda *_: [])
    submit = staticmethod(lambda _repo, _number, review: sent.append(review) or {
        "url": "url", "comments": {c["draft_id"]: "posted" for c in review["comments"]} | {i: "posted" for i in review.get("folded", [])},
        "body": "posted" if review["body"] else "skipped", "verdict": "posted", "error": None})


class PretendGit:
    tree = staticmethod(lambda *_: ("h1", {"a.ts": "1"}))
    changed = staticmethod(lambda *_: set())
    stored_patch = staticmethod(lambda *_: (git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD")))


drafts.get, drafts.localgit = lambda repo: PretendHost, PretendGit
summary = lambda number: app.store.summary("o/r", number)[0]


def finish(number, mode, report):
    app.repos["o/r"].update(after_review=mode)
    app.store.answer_chat(app.store.ask_chat("o/r", number, "/check", "h1", 0, True), report)
    app.after_review(app.repos["o/r"], number, {"a.ts": "1"}, "h1", True, 0, report)


app.store.add_note("o/r", 1, {**note, "text": "[P1] Wrong total"})
finish(1, "notes", "First"); assert not app.store.drafts("o/r", 1) and not summary(1)
finish(1, "draft", "First"); assert app.store.drafts("o/r", 1)[0]["body"] == "[P1] Wrong total" and summary(1) == "First" and not sent
finish(1, "draft", "Second"); assert summary(1) == "Second", "a new report replaces the old one"
app.store.set_summary("o/r", 1, "My words", "comment")
finish(1, "draft", "Third"); assert summary(1) == "My words" and not sent
app.store.add_note("o/r", 2, {**note, "text": "[P1] Wrong tax"})
finish(2, "post", "The report @all"); assert len(sent) == 1 and "@all" not in str(sent) and "Wrong tax" in str(sent)
