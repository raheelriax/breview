"""The steps before the agent of a review starts."""
import time

from agents import setup


def prepare(indexed, *texts):
    def work(tell):
        for text in texts:
            tell({"type": "status", "text": text})
        return "root", indexed
    return work


def kinds(work, gather=lambda: ([], ())):
    heard = []
    place, rest, _ = setup.ready(work, gather, heard.append, 3)
    assert place[0] == "root" and rest == ([], ()) and heard[-1]["type"] == "progress" and heard[-1]["total"] == 3
    return [e["kind"] for e in heard if e["type"] == "step"]


BOTH = ("Checking out the pull request", "Indexing the code")
assert kinds(prepare(True, *BOTH)) in (["setup", "checkout", "index"], ["setup", "checkout", "index", "others"])
assert kinds(prepare(True)) in (["setup"], ["setup", "others"]), "a prepared pull request has nothing to wait for"
assert kinds(prepare(False, *BOTH))[:4] == ["setup", "checkout", "index", "unindexed"], "a failed index is not shown as done"
assert kinds(prepare(True), lambda: time.sleep(0.7) or ([], ()))[-1] == "others"


def broken(_tell):
    raise RuntimeError("no such commit")


try:
    setup.ready(broken, lambda: None, lambda _: None, 1)
    raise SystemExit("a failed checkout must stop the review")
except RuntimeError as error:
    assert str(error) == "no such commit"

heard = []
tell = setup.later(heard.append, 20)
tell({"type": "progress", "seconds": 2}); tell({"type": "status", "text": "x"})
assert heard == [{"type": "progress", "seconds": 22}, {"type": "status", "text": "x"}] and not tell.closed()
