"""Sessions, answers and notes in the local store."""
import tempfile
from pathlib import Path

from agents import prompts, review
from notes.store import Store
from tests.helpers import good, mine


store = Store(Path(tempfile.mkdtemp()) / "s.sqlite")
pr = lambda n, head="h1", state="open": {"repo": "r", "number": n, "head": head, "state": state, "updated": str(n)}
store.replace_open("r", [pr(1), pr(2)]); store.open_session(pr(1))
store.replace_open("r", [pr(1, "h2"), pr(3)])
assert [(p["number"], p["session"]) for p in store.prs()] == [(3, ""), (1, "changed")]
store.replace_open("r", []); assert [p["number"] for p in store.prs()] == [1]
store.set_viewed("r", 1, "a", "d", True); assert store.viewed("r", 1) == {"a": "d"}
store.set_viewed("r", 1, "a", "d", False); assert store.viewed("r", 1) == {}
store.set_pref("group", "ticket"); assert (store.pref("group", "repo"), store.pref("then", "none")) == ("ticket", "none")

store.set_custom("r", 1, " Mine "); assert store.prs()[0]["custom"] == "Mine"
store.set_custom("r", 1, ""); assert store.prs()[0]["custom"] == ""

ask = {"repo": "r", "number": 1, "path": "a", "side": "new", "first": 1, "last": 2, "code": "x", "question": "What  is THIS?", "excerpt": "> +x"}
state = lambda tree, head: [(a["answer"], a["outdated"]) for a in store.answers("r", 1, tree, head)]
store.save_answer(ask, "m", "A", {"a": "1", "b": "2"}, None)
assert state({"a": "1", "b": "2"}, "h9") == [("A", False)] and state({"a": "1", "b": "3"}, "h1") == [("A", True)] == state({"a": "1"}, "h1")
store.save_answer({**ask, "question": "what is this?"}, "m", "B", {"a": "1"}, "h1")
assert state({"a": "1"}, "h1") == [("B", False)] and state({"a": "1"}, "h2") == [("B", True)]
earlier = store.annotations("r", 1, {}, "h2", set())
text = prompts.prompt_for({**ask, "question": "And why?"}, earlier, None, "M\ta", "+" * 30000)
assert "M\ta" in text and "[cut here, more not shown]" in text and len(text) < 26000
assert "a, lines 1-2." in text and "written before the code changed): B" in text and text.endswith("Question: And why?")
assert "old version" in prompts.prompt_for({**ask, "side": "old"}, [], None) and "the file a" in prompts.prompt_for({**ask, "side": "file"}, [], None)

store.start_review("r", 1, ["a"])

note = review.checked(mine, good)
assert (note["code"], note["text"]) == ("TWO\nthree\n", "wrong")
for bad in ({"path": "b"}, {"first": 9, "last": 9}, {"first": 3, "last": 2}, {"side": "file"}, {"kind": "about"}, {"text": " "}, {"side": "old"}):
    try:
        review.checked(mine, {**good, **bad})
        raise AssertionError(bad)
    except ValueError:
        pass
store.add_note("r", 1, {**note, "oid": "1"})
about = {"path": "a", "side": "file", "first": 0, "last": 0, "code": "", "kind": "about", "text": "old", "oid": "0"}
store.add_note("r", 7, about); store.add_note("r", 8, {**about, "text": "newer"}); store.add_note("r", 7, {**about, "path": "z"})
seen = lambda number: [(a["kind"], a["source"], a["answer"], a["outdated"]) for a in store.annotations("r", number, {"a": "1"}, "h1", {"a"})]
assert seen(1) == [("answer", 0, "B", False), ("bug", 0, "wrong", False), ("about", 8, "newer", True)], seen(1)
store.add_note("r", 1, {**about, "text": "mine", "oid": "1"})
assert seen(1)[-1] == ("about", 0, "mine", False) and ("bug", 1, "wrong", False) in seen(9)
store.finish_review("r", 1, {"a": "d1"}); assert store.reviewed("r", 1) == {"a": "d1"}
store.finish_review("r", 1, {"a//0": "d1", "a//1": "d1", "ab//0": "d2"})
store.start_review("r", 1, ["a"]); assert store.reviewed("r", 1) == {"ab//0": "d2"} and [k for k, *_ in seen(1)] == ["answer", "about"]
