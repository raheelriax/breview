"""The other pull requests of a repository, as the agent gets them."""
import tempfile
from pathlib import Path

import localgit
from agents import access, prompts, review
from github import others
from tests.helpers import git, sized, work

git("switch", "-qc", "same", "base"); (work / "a.ts").write_text("one\nretry\n"); git("commit", "-qam", "same")
git("switch", "-qc", "merged", "base"); (work / "old.ts").write_text("gone\n"); git("commit", "-qam", "merged")
localgit.run("git", "clone", "-q", "--bare", work, work / "bare")
bare, cache = work / "bare", Path(tempfile.mkdtemp())
oid = lambda name: git("rev-parse", name).strip()
for number, name in ((1, "same~1"), (2, "same"), (3, "base")):
    git("update-ref", f"refs/pull/{number}/head", oid(name))
localgit.run("git", "-C", bare, "update-ref", "refs/review/1/base", oid("base"))
localgit.run("git", "-C", bare, "update-ref", "refs/review/1/head", oid("same"))


def pull(number, title, files, state="OPEN", **more):
    return {"number": number, "title": title, "author": {"login": "bo"}, "state": state, "isDraft": False, "headRefName": "b", "headRefOid": oid("same"),
            "baseRefName": "base", "body": "Why", "files": [{"path": f} for f in files], "mergeCommit": None, "updatedAt": "2026-01-01T00:00:00Z", **more}


prs = [pull(1, "This one", ["a.ts"]), pull(3, "Colours\u202e", ["z.ts"], headRefOid=oid("base"), body="see\U000e0041"), pull(2, "Retry orders", ["a.ts"]),
       pull(4, "Remove old", ["old.ts"], "MERGED", mergeCommit={"oid": oid("merged")}), pull(5, "Lost", [], "MERGED", mergeCommit={"oid": "1" * 40})]
real, others.listed = others.listed, lambda _repo: prs
text = lambda number: (folders[0] / others.file_of(number)).read_text()
found, folders = others.gather({"name": "o/r"}, bare, 1, cache)
assert found == ["#2 open, by bo: Retry orders | a.ts"], found
index = lambda: (folders[0] / others.INDEX).read_text().splitlines()
assert "#3 open, by bo: Colours⟨U+202E⟩ | z.ts" in index() and "see⟨U+E0041⟩" in text(3) and len(index()) == 5
assert "+retry" in text(2) and "Why" in text(2) and "+gone" in text(4) and "Not available" in text(5)

prs = prs[:3]
others.gather({"name": "o/r"}, bare, 1, cache)
assert len(index()) == 5, "kept for a few minutes"
others.LISTED.clear()
assert len(others.gather({"name": "o/r"}, bare, 1, cache)[0]) == 1 and len(index()) == 3 and not (folders[0] / others.file_of(4)).exists()

root = Path(tempfile.mkdtemp()).resolve()
assert access.allowed(root, "Read", {"file_path": str(folders[0] / others.file_of(2))}, folders)
assert not access.allowed(root, "Read", {"file_path": str(cache.resolve() / "others/o/private/pull-request-1.md")}, folders), "another repository stays closed"
prompt = review.prompt_for("{}", "", [sized("a.ts", 3)], [], (found, folders))
assert "#2 open" in prompt and "Add a concern when another" in prompt and "another" not in review.prompt_for("{}", "", [sized("a.ts", 3)], [])
assert "other-pull-requests" not in prompts.others_for([], folders)[0] and "could not be loaded" in prompts.others_for([], ())[0]

others.listed = lambda _repo: localgit.run("false")
others.LISTED["o/r"] = 1, others.LISTED["o/r"][1]
assert len(others.gather({"name": "o/r"}, bare, 1, cache)[0]) == 1, "without a connection the last list is used"
others.LISTED.clear()
assert others.gather({"name": "o/r"}, bare, 1, cache) == ([], ())
others.listed = real
