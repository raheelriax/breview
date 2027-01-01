"""Turning a draft into one GitHub review."""

from pulls import diff, posting


rows = [diff.row("hunk", "f"), diff.row("ctx", "one", 1, 1), diff.row("del", "two", 2, 0), diff.row("add", "TWO", 0, 2), diff.row("ctx", "three", 3, 3),
        diff.row("hunk", "g"), diff.row("add", "far", 0, 40)]
d = {"id": 1, "path": "a", "side": "new", "first": 2, "last": 3, "code": "two\nTWO\nthree\n", "body": "b", "origin": ""}
assert posting.anchor(rows, d) == (2, 3) and posting.anchor(rows, {**d, "first": 12, "last": 13, "code": "TWO\nthree\n"}) == (2, 3)
assert posting.anchor(rows, {**d, "first": 3, "last": 40, "code": "three\nfar\n"}) == (3, 3) and posting.anchor(rows, {**d, "code": "gone\n"}) is None
assert posting.anchor(rows, {**d, "side": "old", "first": 2, "last": 2, "code": "two\n"}) == (2, 2)
made = posting.build([{"path": "a", "from": "was", "rows": rows}], [d, {**d, "id": 2, "side": "file", "body": "whole"}, {**d, "id": 3, "path": "gone", "body": "lost"}], "Sum", "request_changes", "h")
assert made == {"head": "h", "verdict": "request_changes", "body": "Sum\n\n- `a`: whole\n- `gone`: lost",
                "comments": [{"draft_id": 1, "path": "a", "from": "was", "side": "new", "first": 2, "last": 3, "start": {"kind": "add", "old": 3, "new": 2},
                              "end": {"kind": "ctx", "old": 3, "new": 3}, "body": "b"}], "folded": [2, 3], "replies": []}
assert posting.places(rows)[1:5] == [(1, 1), (2, 2), (3, 2), (3, 3)] and posting.places([diff.row("add", "x", 0, 1), diff.row("add", "y", 0, 2)]) == [(0, 1), (0, 2)]
ends = [diff.row("hunk", "f"), diff.row("del", "x", 9, 0), diff.row("note", "no newline"), diff.row("add", "y", 0, 9)]
assert posting.places(ends)[3] == (10, 9), "a remark between the lines changes nothing"
assert posting.spot(rows, "old", 2) == {"kind": "del", "old": 2, "new": 2}
assert posting.build([], [], "", "approve", "h")["body"] == ""
assert posting.build([{"path": "a", "from": "was", "rows": rows}], [d], "", "comment", "h")["body"] == "", "only GitHub needs a text, and GitLab would make a thread of it"
assert posting.unread("ask @sam ![x](http://e.c) <img> `a` #12") == "ask @\u200bsam \\!\\[x\\]\\(http:\u200b//e.c\\) &lt;img&gt; \\`a\\` \\#12"
