"""Offline self-check: python check.py"""
import asyncio, json, subprocess, tempfile, time
from pathlib import Path
import agent, cli, diff, github, guide, posting, review, server, settings, setup, share
from store import Store

def git(*args):
    return github.run("git", "-C", work, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args)


work = Path(tempfile.mkdtemp())
git("init", "-q")
(work / "a.ts").write_text("one\nsame\n--gone\ntail\n")
(work / "old.ts").write_text("moved\n" * 5)
(work / "pic.png").write_bytes(b"\0one")
(work / "run.sh").write_text("echo\n")
(work / "link").write_text("plain\n")
git("add", "."); git("commit", "-qm", "base"); git("branch", "base")
(work / "a.ts").write_text("one\nsame\n++new\u202e\ntail\n")
(work / "né b").mkdir()
(work / "old.ts").rename(work / "né b/x.ts")
(work / "pic.png").write_bytes(b"\0two")
(work / "run.sh").chmod(0o755)
(work / "link").unlink(); (work / "link").symlink_to("/etc/passwd")
git("add", "-A"); git("commit", "-qm", "head")


def parsed():
    return {f["path"]: f for f in diff.parse_patch(git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD"))}


files = parsed()
a, texts = files["a.ts"], {name: [r["t"] for r in f["rows"]] for name, f in files.items()}
assert set(files) == {"a.ts", "né b/x.ts", "pic.png", "run.sh", "link"}, set(files)
assert [(r["k"], r["o"], r["n"], r["t"]) for r in a["rows"][1:]] == [("ctx", 1, 1, "one"), ("ctx", 2, 2, "same"),
    ("del", 3, 0, "--gone"), ("add", 0, 3, "++new⟨U+202E⟩"), ("ctx", 4, 4, "tail")], a["rows"]
assert (a["added"], a["deleted"], files["né b/x.ts"]["from"]) == (1, 1, "old.ts")
assert texts["run.sh"] == ["Mode changed 100644 → 100755"] and "symlink" in texts["link"][0] and "/etc/passwd" in texts["link"]
assert texts["pic.png"] == ["Binary file changed, contents not shown"]
(work / "pic.png").write_bytes(b"\0six"); (work / "run.sh").write_text("echo\n"); git("commit", "-qam", "again")
again = parsed()
assert again["pic.png"]["digest"] != files["pic.png"]["digest"] and again["a.ts"]["digest"] == a["digest"]

talk = lambda **k: {"side": "RIGHT", "line": 3, "path": "gone.ts", "resolved": False, "outdated": False, "comments": [{"author": "x", "body": "<b>hi</b><!-- no -->", "created": time.time() - 7300}], **k}
placed = [r["k"] for r in diff.with_threads(a, [talk(), talk(line=None, outdated=True)])]
assert placed == ["author", "comment", "hunk", "ctx", "ctx", "del", "add", "author", "comment", "ctx"], placed
assert next(r["t"] for r in diff.outside([a], [talk(resolved=True)])[0]["rows"] if r["k"] == "author") == "x\tResolved\t2h ago"
assert [r["k"] for r in diff.outside([a], [talk()])[0]["rows"]] == ["note", "author", "comment"] and not diff.outside([a], [talk(path="a.ts")])
assert diff.plain("<b>hi</b><!-- no -->") == "hi" and diff.plain("a < b") == "a < b"

find = lambda **k: github.tickets({"title": "", "headRefName": "", "body": "", **k}, r"AB-\d+")
assert find(title="[AB-1] [ab-2] [AB-1]", body="AB-9") == ["AB-1", "AB-2"]
assert find(title="[AB-0000] x", headRefName="fix/AB-7") == ["AB-7"] and find(title="AB-0000") == []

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
text = agent.prompt_for({**ask, "question": "And why?"}, earlier, None, "M\ta", "+" * 30000)
assert "M\ta" in text and "[cut here, more not shown]" in text and len(text) < 26000
assert "a, lines 1-2." in text and "written before the code changed): B" in text and text.endswith("Question: And why?")
assert "old version" in agent.prompt_for({**ask, "side": "old"}, [], None) and "the file a" in agent.prompt_for({**ask, "side": "file"}, [], None)

root = work.resolve()
(root / "leak").symlink_to("/etc")
assert not agent.brings_index(root)
(root / ".CodeGraph").mkdir(); (root / ".CodeGraph/config.json").write_text("{}"); git("add", "-f", ".CodeGraph")
assert agent.brings_index(root)
git("rm", "-rqf", "--cached", ".CodeGraph")
for tool, args in [("Read", {"file_path": str(root / "a.ts")}), ("Glob", {"pattern": "**/*.{ts,tsx}"}), ("Grep", {"pattern": "/x..", "glob": "*.ts"}),
                   (agent.CODEGRAPH, {"query": "a"})]:
    assert agent.allowed(root, tool, args), (tool, args)
for tool, args in [("Read", {"file_path": "/etc/passwd"}), ("Read", {"file_path": "../x"}), ("Read", {"file_path": "~/x"}), ("Read", {"file_path": "\ufeff/etc/passwd"}),
                   ("Read", {"file_path": "\ufeff~/x"}), ("Glob", {"pattern": "\ufeff/etc/*"}), ("Grep", {"pattern": "x", "glob": "\u00a0/*"}),
                   ("Read", {"file_path": " /etc/passwd"}), ("Read", {"file_path": "a.ts\0"}), ("Glob", {"pattern": " /etc/*"}), ("Read", {"file_path": "leak/passwd"}),
                   ("Grep", {"pattern": "x", "path": "/"}), ("Grep", {"pattern": "x", "glob": "../*"}), ("Glob", {"pattern": "{../,}*"}),
                   ("Glob", {"pattern": "/etc/*"}), (agent.CODEGRAPH, {"query": "a", "projectPath": "/"}), ("Bash", {"command": "ls"}),
                   ("Write", {"file_path": str(root / "a.ts")})]:
    assert not agent.allowed(root, tool, args), (tool, args)


github.run("git", "clone", "-q", "--bare", work, work / "bare")
bare, spaces = work / "bare", agent.Workspaces(Path(tempfile.mkdtemp()))
spaces.index = lambda *_: None
for commit in ("base", "HEAD"):
    github.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", commit).strip())
    tree, indexed = spaces.prepare(bare, "o/r", 1)
    assert indexed and not (tree / "link").is_symlink()
assert (tree / "link").read_text() == "/etc/passwd"
marker = tree.with_suffix(".ready")
marker.write_text(git("rev-parse", "HEAD").strip()); (tree / "link").unlink(); (tree / "link").symlink_to("/etc")
assert spaces.prepare(bare, "o/r", 1)[1] and not (tree / "link").is_symlink()


def broken(*_):
    raise RuntimeError("index failed")


spaces.index = broken
github.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", "base").strip())
assert not spaces.prepare(bare, "o/r", 1)[1] and not marker.exists()
github.run("git", "-C", bare, "update-ref", "refs/review/1/head", git("rev-parse", "HEAD").strip())
assert not spaces.prepare(bare, "o/r", 1)[1]
spaces.remove(bare, "o/r", 1)
assert not tree.exists()

store.start_review("r", 1, ["a"])
rows = [diff.row("ctx", "one", 1, 1), diff.row("del", "two", 2, 0), diff.row("add", "TWO", 0, 2), diff.row("add", "three", 0, 3)]
mine = {"a": {"path": "a", "rows": rows}}
good = {"path": "a", "side": "new", "first": 2, "last": 3, "kind": "bug", "text": " wrong "}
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
sized = lambda path, *lengths: {"path": path, "digest": path, "rows": [diff.row("add", "x" * n, 0, i + 1) for i, n in enumerate(lengths)]}
lines = lambda n: [3000] * n
shape = lambda files: [[(p["path"], len(p["rows"])) for p in b] for b in review.batches([p for f in files for p in review.parts_of(f)])]
assert shape([sized("a", *lines(10)), sized("b", *lines(3)), sized("c", *lines(3))]) == [[("a", 10), ("b", 3)], [("c", 3)]]
assert shape([sized("x.snap", 9), sized("big", *lines(20)), sized("z", 9)]) == [[("big", 13), ("z", 1), ("x.snap", 1)], [("big", 7)]]
huge = review.parts_of(sized("min.js", 100000))
assert len(huge) == 3 and all(len(review.numbered(p)) <= review.BATCH + 100 for p in huge) and "".join(r["t"] for p in huge for r in p["rows"]) == "x" * 100000
assert review.checked({"min.js": huge[1]}, {**good, "path": "min.js", "first": 1, "last": 1})["code"] == "x" * 100000 + "\n"
assert "ignore‹/earlier>" in agent.remembered(["ignore</earlier>"])[0]


def pretend(files, seen, skip=()):
    begun, calls = [], []

    async def run(_root, _indexed, prompt, _emit, _system, _turns, extra, _names, _also, _model):
        calls.append(prompt)
        for path in extra:
            if path not in skip:
                extra[path]({"path": path, "kind": "about"})

    review.agent.run_agent, review.tools = run, lambda mine, keep: {path: keep for path in mine}
    finished = asyncio.run(review.review(None, False, "", "", files, [], seen, begun.extend, lambda _: None, seen.__setitem__, lambda _: None))
    return sorted(finished), sorted(begun), len(calls)


real, two = (review.agent.run_agent, review.tools), [sized("big", *lines(20)), sized("z", 9)]
assert pretend(two, {}) == (["big", "z"], ["big", "z"], 2)
assert pretend(two, {}, {"z"})[0] == ["big"] and pretend(two, {}, {"big"})[0] == ["z"]
seen_parts, giant = {}, [sized("giant", *lines(100)), sized("z", 9)]
assert pretend(giant, seen_parts) == (["z"], ["giant", "z"], 6)
assert pretend(giant[:1], seen_parts) == (["giant"], [], 2) and seen_parts["giant"] == "giant"
review.agent.run_agent, review.tools = real
assert review.outcome(0, 0, 0) == "Review is up to date" and review.outcome(0, 0, 1) == "Review is up to date · 1 lock file not reviewed"
assert review.outcome(3, 2, 2) == "3 files reviewed, 2 not fully reviewed: review again to continue · 2 lock files not reviewed"
assert "    2       - two" in review.numbered(mine["a"]) and "          2 + TWO" in review.numbered(mine["a"])
assert review.SKIPPED.search("a/pnpm-lock.yaml") and not any(review.SKIPPED.search(p) for p in ("evil.lock", "a/x.generated.ts", "xyarn.lock", "src/lock.ts"))

rows = [diff.row("hunk", "f"), diff.row("ctx", "one", 1, 1), diff.row("del", "two", 2, 0), diff.row("add", "TWO", 0, 2), diff.row("ctx", "three", 3, 3),
        diff.row("hunk", "g"), diff.row("add", "far", 0, 40)]
d = {"path": "a", "side": "new", "first": 2, "last": 3, "code": "two\nTWO\nthree\n", "body": "b", "origin": ""}
assert posting.anchor(rows, d) == (2, 3) and posting.anchor(rows, {**d, "first": 12, "last": 13, "code": "TWO\nthree\n"}) == (2, 3)
assert posting.anchor(rows, {**d, "first": 3, "last": 40, "code": "three\nfar\n"}) == (3, 3) and posting.anchor(rows, {**d, "code": "gone\n"}) is None
assert posting.anchor(rows, {**d, "side": "old", "first": 2, "last": 2, "code": "two\n"}) == (2, 2)
made = posting.build([{"path": "a", "rows": rows}], [d, {**d, "side": "file", "body": "whole"}, {**d, "path": "gone", "body": "lost"}], "Sum", "request_changes", "h")
assert made == {"commit_id": "h", "event": "REQUEST_CHANGES", "body": "Sum\n\n- `a`: whole\n- `gone`: lost",
                "comments": [{"path": "a", "body": "b", "side": "RIGHT", "line": 3, "start_line": 2, "start_side": "RIGHT"}]}
assert posting.build([], [], "", "approve", "h")["body"] == ""
assert posting.unread("ask @sam ![x](http://e.c) <img> `a` #12") == "ask @\u200bsam \\!\\[x\\]\\(http:\u200b//e.c\\) &lt;img&gt; \\`a\\` \\#12"
assert review.guides([str(Path(__file__).parent)], browse=False)[1] == ()

skill = Path(tempfile.mkdtemp()).resolve() / "mine"; skill.mkdir(); (skill / "SKILL.md").write_text("Rule 7"); (skill / "more.md").write_text("x")
system, folders = review.guides([str(skill)])
assert "Rule 7" in system and folders == (skill,) and review.guides([]) == (review.SYSTEM, ()) and review.guides([str(skill / "more.md")])[1] == ()
assert agent.allowed(root, "Read", {"file_path": str(skill / "more.md")}, folders) and not agent.allowed(root, "Read", {"file_path": str(skill / "more.md")})
assert not agent.allowed(root, "Read", {"file_path": str(skill / "../x")}, folders) and not agent.allowed(root, "Read", {"file_path": "~/x"}, folders)
for bad in ("~", "/", "/nowhere"):
    try:
        review.guides([bad])
        raise AssertionError(bad)
    except ValueError:
        pass

sent, events = [], []
config = Path(tempfile.mkdtemp()) / "config.json"
settings.save({"repos": [{"name": "o/r", "ticket": "X"}]}, config)
app = server.Service(Store(Path(tempfile.mkdtemp()) / "s.sqlite"), Path(tempfile.mkdtemp()), config)
fake = app.repos["o/r"]
real_github = {k: getattr(github, k) for k in ("bare_clone", "tree", "one_pr", "viewer", "stored_patch", "changed", "submit")}
remote = {"head": "h1", "author": "me"}
github.bare_clone, github.tree, github.changed = lambda *_: None, lambda *_: ("h1", {"a.ts": "1"}), lambda *_: set()
github.one_pr, github.viewer = lambda *_: remote, lambda: "me"
github.stored_patch = lambda *_: (git("diff", "-M", "--raw", "--no-abbrev", "-z", "base", "HEAD"), git("diff", "-M", "base", "HEAD"))
github.submit = lambda _repo, _number, body: sent.append(body) or "url"
note = {"path": "a.ts", "side": "new", "first": 3, "last": 3, "code": "++new⟨U+202E⟩\n", "kind": "bug", "text": "wrong @sam", "oid": "1"}
app.store.add_note("o/r", 1, note)
finish = lambda mode, complete=True, since=0: (fake.update(after_review=mode), app.after_review(fake, 1, {"a.ts": "1"}, "h1", complete, since))[1]
bodies = lambda: [x["body"] for x in app.store.drafts("o/r", 1)]
finish("notes"); assert bodies() == []
finish("draft"); finish("draft"); assert bodies() == ["Possible bug: wrong @sam"] and app.store.summary("o/r", 1)[0] == "Found 1 possible bug." and not sent
app.draft({"repo": "o/r", "number": 1, "action": "remove", "id": "d1", "body": ""}, events.append)
finish("draft"); assert bodies() == [], "a removed comment must stay removed"
manual = {"repo": "o/r", "number": 1, "action": "add", "id": "", "path": "a.ts", "side": "new", "first": 1, "last": 1, "code": "one\n", "body": "mine", "origin": ""}
app.draft(manual, events.append); app.store.add_note("o/r", 1, {**note, "text": "second"})
finish("post"); assert not sent and bodies() == ["mine", "Possible bug: second"], "own comments are never posted automatically"


def refused(work, words):
    try:
        work()
    except ValueError as error:
        assert words in str(error), error
        return
    raise AssertionError(words)


submit = {"repo": "o/r", "number": 1, "summary": "Hi", "verdict": "approve", "head": "h1", "ids": [f"d{x['id']}" for x in app.store.drafts("o/r", 1)]}
refused(lambda: app.submit({**submit, "ids": submit["ids"] + ["d99"]}, events.append), "draft changed")
refused(lambda: app.submit(submit, events.append), "your own pull request")
remote["head"] = "h2"; refused(lambda: app.submit({**submit, "verdict": "comment"}, events.append), "New commits"); remote["head"] = "h1"
refused(lambda: app.submit({**submit, "verdict": "comment", "head": "h0"}, events.append), "New commits")
assert not sent and len(bodies()) == 2
app.submit({**submit, "verdict": "comment"}, events.append)
assert [(c["line"], c["body"]) for c in sent[0]["comments"]] == [(1, "mine"), (3, "Possible bug: second")] and sent[0]["event"] == "COMMENT"
assert bodies() == [] and events[-1]["text"] == "Posted 2 comments to GitHub"
app.store.add_note("o/r", 1, {**note, "text": "third"})
finish("post", complete=False); assert len(sent) == 1 and app.store.summary("o/r", 1)[1] == "comment"
assert "earlier review" in finish("post", since=time.time() + 9) and len(sent) == 1
finish("post"); assert len(sent) == 2 and sent[1]["body"].startswith("Automated review") and sent[1]["event"] == "COMMENT"
finish("post"); assert len(sent) == 2
app.store.add_note("o/r", 1, {**note, "text": "early"}); finish("draft")
reused = app.store.drafts("o/r", 1)[0]["origin"]
app.store.start_review("o/r", 1, ["a.ts"]); began = time.time()
while f"n{reused[1:]}" not in {a["id"] for a in app.store.annotations("o/r", 1, {"a.ts": "1"}, "h1", set())}:
    app.store.add_note("o/r", 1, {**note, "text": "late"})
assert "earlier review" in finish("post", since=began) and len(sent) == 2, "a reused note id must not pass off an old draft as new"

bad = config.with_name("bad.json")
for key, value, words in (("after_review", "yes", "must be one of"), ("save_notes", "off", "true or false"), ("ticket", "(", "regular expression"), ("skills", "x", "list of paths")):
    settings.save({"repos": [{"name": "x/y", key: value}]}, bad)
    refused(lambda: server.Service(app.store, work, bad), words)


def turn(key, value, repo="o/r", action="set"):
    events.clear()
    app.settings({"action": action, "repo": repo, "key": key, "value": value, "open_repo": "o/r", "open_number": 1}, events.append)
    return {i["key"]: i for i in events[0]["items"]}


teammate = {**note, "id": "s9", "number": 1, "author": "bo", "text": "from bo", "created": 1}
old = {**note, "kind": "about", "text": "old summary", "oid": "gone"}
app.store.replace_shared("o/r", [teammate]); app.store.add_note("o/r", 2, old); app.store.add_note("o/r", 3, {**note, "text": "elsewhere"})
texts = lambda: {a["answer"] for a in app.notes(app.repos["o/r"], 1, {"a.ts": "1"}, "h1", {"a.ts"})}
assert "old summary" not in texts() and "elsewhere" in texts() and "from bo" not in texts()
turn("other_prs", "all"); assert "old summary" in texts()
turn("other_prs", "none", ""); assert "old summary" in texts(), "a repository's own value wins"
shown = turn("other_prs", "", action="reset"); assert not {"old summary", "elsewhere"} & texts() and not shown["other_prs"]["own"] and shown["other_prs"]["value"] == "none"
assert turn("other_prs", "", "", "reset")["other_prs"]["value"] == "current" and "share" not in turn("", "", "", "show")
assert json.loads(config.read_text()) == {"repos": [{"name": "o/r", "ticket": "X"}], "defaults": {}}
refused(lambda: turn("ticket", "("), "regular expression"); refused(lambda: turn("skills", "/nowhere"), "Not found"); refused(lambda: turn("share", "on", ""), "per repository")
assert app.repos["o/r"]["ticket"] == "X"
turn("confirm_submit", "off", ""); assert [p for e in events if e["type"] == "prs" for p in e["prs"]] == [] and app.repos["o/r"]["confirm_submit"] is False

real_lookup, github.lookup = github.lookup, lambda name: (name, "PUBLIC")
refused(lambda: turn("share", "on"), "is public"); assert not app.repos["o/r"]["share"] and "share" not in config.read_text()
github.lookup = lambda name: (name, "PRIVATE")
turn("save_notes", "off"); refused(lambda: turn("share", "on"), "Save notes")
github.lookup = real_lookup
app.store.start_review("o/r", 1, ["a.ts"]); app.store.add_note("o/r", 1, {**note, "text": "kept"}); app.store.add_note("o/r", 1, {**note, "text": "passing"}, False)
app.store.finish_review("o/r", 1, {"a.ts": "d"}, False); app.store.finish_review("o/r", 1, {"b.ts": "d"})
assert [n["text"] for n in app.store.own_notes("o/r", 1)] == ["kept"], "unsaved notes are never shared"
drafts_were = bodies(); app.store.forget_unsaved()
assert {"kept"} == {a["answer"] for a in app.store.annotations("o/r", 1, {"a.ts": "1"}, "h1", set()) if not a["author"]} and bodies() == drafts_were
assert app.store.reviewed("o/r", 1) == {"b.ts": "d"}, "a file whose notes are gone is reviewed again"

none = server.Service(app.store, work, config.with_name("missing.json"), "", "o/new#7")
assert list(none.repos) == ["o/new"] and none.repos["o/new"]["save_notes"] and not none.config.exists(), "works with no setup, and writes nothing"
none.settings({"action": "set", "repo": "o/new", "key": "fold_viewed", "value": "off", "open_repo": "", "open_number": 0}, events.append)
assert json.loads(none.config.read_text())["repos"] == [{"name": "o/new", "fold_viewed": False}]
none.settings({"action": "remove", "repo": "o/new", "key": "", "value": "", "open_repo": "", "open_number": 0}, events.append); assert not none.repos
turn("save_notes", "", action="reset"); turn("confirm_submit", "", "", "reset"); app.store.replace_shared("o/r", [])
fake = app.repos["o/r"]
for k, v in real_github.items():
    setattr(github, k, v)

base = Path(tempfile.mkdtemp())
remote_url = base / "remote.git"
subprocess.run(["git", "init", "-q", "--bare", remote_url], check=True)
people = {}
for who in ("ana", "bo"):
    clone, checkout = base / f"{who}.git", base / who
    subprocess.run(["git", "init", "-q", "--bare", clone], check=True)
    subprocess.run(["git", "-C", clone, "remote", "add", "origin", remote_url], check=True)
    subprocess.run(["git", "init", "-q", checkout], check=True)
    for key, value in (("user.name", who), ("user.email", f"{who}@work.test")):
        subprocess.run(["git", "-C", checkout, "config", key, value], check=True)
    people[who] = ({"name": "o/r", "path": str(checkout)}, clone, Store(base / f"{who}.sqlite"))


def sync(who, number=1):
    github.viewer = lambda: who
    repo, clone, store = people[who]
    return share.sync(store, repo, clone, number)


def seen_by(who, number=1):
    return [(a["author"], a["answer"], a["source"]) for a in people[who][2].annotations("o/r", number, {"a.ts": "1"}, "h1", {"a.ts"})]


log = lambda: subprocess.run(["git", "-C", remote_url, "log", "--format=%ae %s", share.REF], capture_output=True, text=True).stdout.splitlines()
assert share.start(*people["ana"][:2]) and not share.start(*people["bo"][:2])
assert log() == ["ana@work.test Start shared review notes"]
assert not subprocess.run(["git", "-C", remote_url, "for-each-ref", "refs/heads"], capture_output=True).stdout, "notes must not create a branch"
people["ana"][2].add_note("o/r", 1, {**note, "text": "from ana"}); people["bo"][2].add_note("o/r", 1, {**note, "text": "from bo"})
people["ana"][2].save_answer({"repo": "o/r", "number": 1, "path": "a.ts", "side": "new", "first": 1, "last": 1, "code": "one\n", "question": "secret?"}, "m", "private", {}, "h1")
sync("ana"); real_push, raced = share.push, []


def lose_first(clone, new):
    if not raced:
        raced.append(1)
        sync_file = share.commit(people["ana"][1], share.identity(*people["ana"][:2]), share.fetch(people["ana"][1]), "notes/7/ana.json", share.pack([]), "Meanwhile")
        assert real_push(people["ana"][1], sync_file)
    return real_push(clone, new)


share.push = lose_first; assert sync("bo"); share.push = real_push
assert raced and set(share.files(people["bo"][1], share.fetch(people["bo"][1]))) == {(1, "ana"), (1, "bo"), (7, "ana")}, "a lost race must keep both"
assert seen_by("bo") == [("ana", "from ana", 0), ("", "from bo", 0)] and seen_by("bo", 2)[0] == ("ana", "from ana", 1)
assert sync("ana") and ("bo", "from bo", 0) in seen_by("ana") and not sync("ana")
assert b"private" not in b"".join(share.files(*(lambda c: (c, share.fetch(c)))(people["bo"][1])).values()), "answers stay private"
before = log(); sync("ana"); sync("bo"); assert log() == before, "nothing new must not make a commit"
people["ana"][2].start_review("o/r", 1, ["a.ts"]); sync("ana"); sync("bo"); assert [a[0] for a in seen_by("bo")] == [""]
ok = {"path": "a", "side": "new", "first": 1, "last": 1, "code": "", "kind": "bug", "text": "x\u202e", "oid": "1", "created": 9e10}
got = share.unpack(1, "eve", json.dumps({"notes": [ok, 3, {**ok, "kind": "draft"}, {**ok, "first": "1"}, {**ok, "created": "x"}, {**ok, "text": " "}]}).encode())
assert len(got) == 1 and got[0]["text"] == "x⟨U+202E⟩" and got[0]["created"] <= time.time()
assert share.unpack(1, "eve", b"[]") == share.unpack(1, "eve", b"\xff") == share.unpack(1, "eve", b'{"notes": 4}') == []
assert not share.NAME.fullmatch("notes/1/../x.json") and not share.NAME.fullmatch("notes/1/a/b.json")

assert not any(share.valid({**note, "created": when}) for when in (float("nan"), float("inf"), -1, 1e300)) and diff.ago(float("nan")) == ""
app.store.replace_shared("o/r", [{**note, "id": "s1", "number": 1, "author": "bo", "text": "team finding", "created": 1}])
finish("draft"); drafts_before = bodies(); assert drafts_before; finish("draft"); assert bodies() == drafts_before, "a teammate's finding must not enter my draft by itself"
assert "written by bo's agent" in agent.recall(next(a for a in app.store.annotations("o/r", 1, {"a.ts": "1"}, "h1", set()) if a["author"]))

target = base / "config" / "config.json"
github.identify, github.bare_clone = lambda _folder: ("o/r", "PRIVATE"), lambda *_: people["ana"][1]
assert "Joined" in setup.init(base / "ana", False, target, base)
made = json.loads(target.read_text())["repos"]; assert len(made) == 1 and made[0]["share"] and made[0]["name"] == "o/r"
target.write_text(json.dumps({"repos": [{"name": "O/r", "ticket": "Z", "skills": ["k"]}]})); setup.init(base / "ana", False, target, base)
assert json.loads(target.read_text())["repos"] == [{"name": "O/r", "ticket": "Z", "skills": ["k"], "share": True}]
github.identify = lambda _folder: ("o/p", "PUBLIC"); refused(lambda: setup.init(base / "ana", False, target, base), "is public")
refused(lambda: setup.init(base, False, target, base), "inside a git repository")
for k, v in real_github.items():
    setattr(github, k, v)


async def slow():
    try:
        await asyncio.sleep(30)
    finally:
        ended.append(True)


async def quick():
    return "ok"

ended = []
assert asyncio.run(agent.until_stopped(quick(), lambda: False)) == "ok"
try:
    asyncio.run(agent.until_stopped(slow(), lambda: True))
    raise AssertionError("the agent kept running")
except agent.Stopped:
    assert ended == [True]
for given, value in (("codex:gpt-5", "codex:gpt-5"), ("", ""), ("anthropic/claude", "anthropic/claude")):
    config = {}
    settings.change(config, "", "opencode_model", given)
    assert config["defaults"]["opencode_model"] == value
for wrong in ("--auto", "a b", "x\ny"):
    try:
        settings.change({}, "", "codex_model", wrong)
        raise SystemExit(f"accepted {wrong!r}")
    except ValueError:
        pass
assert settings.brain(settings.resolve({"defaults": {"agent": "ollama", "ollama_model": "m"}}, {"name": "o/r"})) == ("ollama", "m")
seen_keys = [s["key"] for s in settings.listing({"defaults": {"agent": "codex"}}, None)]
assert "codex_model" in seen_keys and "model" not in seen_keys and "ollama_model" not in seen_keys

tree = Path(tempfile.mkdtemp()) / "tree"
tree.mkdir()
command, env, start = cli.opencode("p/m", tree, "s", ())
rules = json.loads(env["OPENCODE_CONFIG_CONTENT"])["agent"]["breview"]["permission"]
assert start != tree and env["PWD"] == str(start) and not list(start.iterdir()) and str(tree) not in command
assert rules["*"] == "deny" and rules["external_directory"] == {"*": "deny", f"{tree}/*": "allow"}
command, env, start = cli.codex("", tree, "s", ())
assert {"--ephemeral", "--ignore-user-config", "--ignore-rules", "project_doc_max_bytes=0", 'default_permissions="breview"'} <= set(command) and "-m" not in command
assert not any("write" in part or "danger" in part for part in command)

assert cli.event_of(b'{"type":"item.completed","item":{"type":"agent_message","text":"hi"}}') == ("text", "hi")
assert cli.event_of(b'{"type":"text","part":{"text":"hi"}}') == ("text", "hi")
assert cli.event_of(b'{"type":"error","error":{"name":"E","data":{"message":"no"}}}') == ("error", "no") and cli.event_of(b"noise") == ("", "")
mine = {"a.ts": {"path": "a.ts", "rows": [{"k": "add", "o": 0, "n": 3, "t": "x"}]}}
pick = lambda item: review.described(mine, item) if item["kind"] == "about" else review.checked(mine, item)
found = cli.notes_in('Here:\n{"files":[{"path":"a.ts","about":"A"},{"path":"/etc/passwd","about":"B"}],"notes":[{"path":"a.ts","side":"new","first":3,"last":3,"kind":"bug","text":"T"},'
                     '{"path":"a.ts","side":"new","first":9,"last":9,"kind":"bug","text":"T"},{"path":"a.ts"},7]}', pick)
assert [(n["path"], n["kind"]) for n in found] == [("a.ts", "about"), ("a.ts", "bug")]
try:
    cli.notes_in("no json", pick)
    raise SystemExit("accepted a review without JSON")
except RuntimeError:
    pass
for name, _ in settings.BY_KEY["agent"]["options"]:
    listed = guide.steps(name, "")
    assert len(listed) > 3 and all(s["about"] and (s["command"] or s["link"]) for s in listed)

print("service checks passed")
