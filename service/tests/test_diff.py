"""Patches, comment threads and ticket numbers."""
import time

from pulls import diff
from hosts import github
from hosts.answers import Comment, Thread
from tests.helpers import git, parsed, work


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

talk = lambda **k: Thread(**{"side": "new", "line": 3, "path": "gone.ts", "resolved": False, "outdated": False, "comments": [Comment(author="x", body="<b>hi</b><!-- no -->", created=time.time() - 7300)], **k})
placed = [r["k"] for r in diff.with_threads(a, [talk(), talk(line=None, outdated=True)])]
assert placed == ["author", "comment", "hunk", "ctx", "ctx", "del", "add", "author", "comment", "ctx"], placed
assert next(r["t"] for r in diff.outside([a], [talk(resolved=True)])[0]["rows"] if r["k"] == "author") == "x\tResolved\t2h ago"
assert [r["k"] for r in diff.outside([a], [talk()])[0]["rows"]] == ["note", "author", "comment"] and not diff.outside([a], [talk(path="a.ts")])
assert diff.outside([a], [talk(path=None)])[0]["rows"][0]["t"] == "General comment"
assert diff.plain("one\r\n\r\n\r\ntwo".replace("\r", "")) == "one\n\ntwo"
assert diff.plain("<b>hi</b><!-- no -->") == "hi" and diff.plain("a < b") == "a < b"

find = lambda **k: github.tickets({"title": "", "headRefName": "", "body": "", **k}, r"AB-\d+")
assert find(title="[AB-1] [ab-2] [AB-1]", body="AB-9") == ["AB-1", "AB-2"]
assert find(title="[AB-0000] x", headRefName="fix/AB-7") == ["AB-7"] and find(title="AB-0000") == []

hidden = "\x00\x08\x1b\r\x7f\x9b\xad\u061c\u200b\u200c\u2028\u202e\u2066\ufeff\U000e0041"
assert diff.shown(hidden) == "".join(f"⟨U+{ord(c):04X}⟩" for c in hidden) and diff.shown("a\tb\né 👩\u200d💻") == "a\tb\né 👩\u200d💻"
