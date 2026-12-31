"""Notes shared through git, and breview init."""
import json, subprocess, tempfile, time
from pathlib import Path

from config import init
from hosts import Found
from pulls import diff
from notes import share
from notes.store import Store
from tests.helpers import note, origin, refused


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
    origin.viewer = lambda: who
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


def lose_first(repo, clone, new):
    if not raced:
        raced.append(1)
        sync_file = share.commit(people["ana"][1], share.identity(*people["ana"][:2]), share.fetch(people["ana"][0], people["ana"][1]), "notes/7/ana.json", share.pack([]), "Meanwhile")
        assert real_push(people["ana"][0], people["ana"][1], sync_file)
    return real_push(repo, clone, new)


share.push = lose_first; assert sync("bo"); share.push = real_push
assert raced and set(share.files(people["bo"][1], share.fetch(people["bo"][0], people["bo"][1]))) == {(1, "ana"), (1, "bo"), (7, "ana")}, "a lost race must keep both"
assert seen_by("bo") == [("ana", "from ana", 0), ("", "from bo", 0)] and seen_by("bo", 2)[0] == ("ana", "from ana", 1)
assert sync("ana") and ("bo", "from bo", 0) in seen_by("ana") and not sync("ana")
assert b"private" not in b"".join(share.files(*(lambda r, c: (c, share.fetch(r, c)))(*people["bo"][:2])).values()), "answers stay private"
before = log(); sync("ana"); sync("bo"); assert log() == before, "nothing new must not make a commit"
people["ana"][2].start_review("o/r", 1, ["a.ts"]); sync("ana"); sync("bo"); assert [a[0] for a in seen_by("bo")] == [""]
ok = {"path": "a", "side": "new", "first": 1, "last": 1, "code": "", "kind": "bug", "text": "x\u202e", "oid": "1", "created": 9e10}
got = share.unpack(1, "eve", json.dumps({"notes": [ok, 3, {**ok, "kind": "draft"}, {**ok, "first": "1"}, {**ok, "created": "x"}, {**ok, "text": " "}]}).encode())
assert len(got) == 1 and got[0]["text"] == "x⟨U+202E⟩" and got[0]["created"] <= time.time()
assert share.unpack(1, "eve", b"[]") == share.unpack(1, "eve", b"\xff") == share.unpack(1, "eve", b'{"notes": 4}') == []
assert not share.NAME.fullmatch("notes/1/../x.json") and not share.NAME.fullmatch("notes/1/a/b.json")

assert not any(share.valid({**note, "created": when}) for when in (float("nan"), float("inf"), -1, 1e300)) and diff.ago(float("nan")) == ""

target = base / "config" / "config.json"
init.identify, origin.bare_clone = lambda _folder: Found("o/r", False, origin), lambda *_: people["ana"][1]
assert "Joined" in init.init(base / "ana", False, target, base)
made = json.loads(target.read_text())["repos"]; assert len(made) == 1 and made[0]["share"] and made[0]["name"] == "o/r"
target.write_text(json.dumps({"repos": [{"name": "O/r", "ticket": "Z", "skills": ["k"]}]})); init.init(base / "ana", False, target, base)
assert json.loads(target.read_text())["repos"] == [{"name": "O/r", "ticket": "Z", "skills": ["k"], "share": True}]
init.identify = lambda _folder: Found("o/p", True, origin); refused(lambda: init.init(base / "ana", False, target, base), "is public")
refused(lambda: init.init(base, False, target, base), "inside a git repository")
