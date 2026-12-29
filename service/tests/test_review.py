"""Splitting a review into parts, and the reviewer's own skills."""
import asyncio, tempfile, threading
from pathlib import Path

from agents import access, prompts, review
from tests.helpers import good, lines, mine, sized, work


shape = lambda files: [[(p["path"], len(p["rows"])) for p in b] for b in review.batches([p for f in files for p in review.parts_of(f)])]
assert shape([sized("a", *lines(10)), sized("b", *lines(3)), sized("c", *lines(3))]) == [[("a", 10), ("b", 3)], [("c", 3)]]
assert shape([sized("x.snap", 9), sized("big", *lines(20)), sized("z", 9)]) == [[("big", 13), ("z", 1), ("x.snap", 1)], [("big", 7)]]
huge = review.parts_of(sized("min.js", 100000))
assert len(huge) == 3 and all(len(review.numbered(p)) <= review.BATCH + 100 for p in huge) and "".join(r["t"] for p in huge for r in p["rows"]) == "x" * 100000
assert review.checked({"min.js": huge[1]}, {**good, "path": "min.js", "first": 1, "last": 1})["code"] == "x" * 100000 + "\n"
assert "ignore‹/earlier>" in prompts.remembered(["ignore</earlier>"])[0]


def pretend(files, seen, skip=()):
    begun, calls = [], []

    async def run(_root, _indexed, prompt, _emit, _system, _turns, extra, _names, _also, _model):
        calls.append(prompt)
        for path in extra:
            if path not in skip:
                extra[path]({"path": path, "kind": "about"})

    review.sdk.run_agent, review.tools = run, lambda mine, keep: {path: keep for path in mine}
    finished = asyncio.run(review.review(None, False, "", "", files, [], seen, begun.extend, lambda _: None, seen.__setitem__, lambda _: None))
    return sorted(finished), sorted(begun), len(calls)


real, two = (review.sdk.run_agent, review.tools), [sized("big", *lines(20)), sized("z", 9)]
assert pretend(two, {}) == (["big", "z"], ["big", "z"], 2)
assert pretend(two, {}, {"z"})[0] == ["big"] and pretend(two, {}, {"big"})[0] == ["z"]
seen_parts, giant = {}, [sized("giant", *lines(100)), sized("z", 9)]
assert pretend(giant, seen_parts) == (["z"], ["giant", "z"], 6)
assert pretend(giant[:1], seen_parts) == (["giant"], [], 2) and seen_parts["giant"] == "giant"
review.sdk.run_agent, review.tools = real
assert review.outcome(0, 0, 0) == "Review is up to date" and review.outcome(0, 0, 1) == "Review is up to date · 1 lock file not reviewed"
assert review.outcome(3, 2, 2) == "3 files reviewed, 2 not fully reviewed: review again to continue · 2 lock files not reviewed"
assert "    2       - two" in review.numbered(mine["a"]) and "          2 + TWO" in review.numbered(mine["a"])
assert review.SKIPPED.search("a/pnpm-lock.yaml") and not any(review.SKIPPED.search(p) for p in ("evil.lock", "a/x.generated.ts", "xyarn.lock", "src/lock.ts"))

root = work.resolve()
assert review.guides([str(Path(__file__).parent)], browse=False)[1] == ()

skill = Path(tempfile.mkdtemp()).resolve() / "mine"; skill.mkdir(); (skill / "SKILL.md").write_text("Rule 7"); (skill / "more.md").write_text("x")
system, folders = review.guides([str(skill)])
assert "Rule 7" in system and folders == (skill,) and review.guides([]) == (review.SYSTEM, ()) and review.guides([str(skill / "more.md")])[1] == ()
assert access.allowed(root, "Read", {"file_path": str(skill / "more.md")}, folders) and not access.allowed(root, "Read", {"file_path": str(skill / "more.md")})
assert not access.allowed(root, "Read", {"file_path": str(skill / "../x")}, folders) and not access.allowed(root, "Read", {"file_path": "~/x"}, folders)
for bad in ("~", "/", "/nowhere"):
    try:
        review.guides([bad])
        raise AssertionError(bad)
    except ValueError:
        pass

working, most = 0, 0
counting = threading.Lock()


async def slow(*_):
    global working, most
    with counting:
        working += 1
        most = max(most, working)
    await asyncio.sleep(0.1)
    with counting:
        working -= 1


def many():
    files = [sized(name, *lines(20)) for name in "abc"]
    asyncio.run(review.review(None, False, "", "", files, [], {}, lambda _: None, lambda _: None, lambda *_: None, lambda _: None))


review.sdk.run_agent = slow
together = [threading.Thread(target=many) for _ in range(3)]
for thread in together:
    thread.start()
for thread in together:
    thread.join()
review.sdk.run_agent = real[0]
assert most == 6 and working == 0, most

assert [review.step_of(t) for t in ("Read src/a.ts", "Grep withRetry", "Explore who calls it", "sed -n 1,9p a.ts", "Read ")] == [
    ("read", "src/a.ts"), ("search", "withRetry"), ("search", "who calls it"), ("run", "sed -n 1,9p a.ts"), ("run", "Read")]


async def talking(_root, _indexed, _prompt, emit, *_):
    emit({"type": "text", "text": "Checking the wait."})
    emit({"type": "status", "text": "Read big"})
    emit({"type": "status", "text": "Grep wait"})


review.sdk.run_agent, heard = talking, []
asyncio.run(review.review(None, False, "", "", [sized("big", 3)], [], {}, lambda _: None, lambda _: None, lambda *_: None, heard.append))
assert [(e["kind"], e["text"], e["words"]) for e in heard if e["type"] == "step"] == [("read", "big", "Checking the wait."), ("search", "wait", "")]
assert all("seconds" in e for e in heard)
