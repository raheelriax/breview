"""Turning a draft into one GitHub review."""

from github import diff, posting


rows = [diff.row("hunk", "f"), diff.row("ctx", "one", 1, 1), diff.row("del", "two", 2, 0), diff.row("add", "TWO", 0, 2), diff.row("ctx", "three", 3, 3),
        diff.row("hunk", "g"), diff.row("add", "far", 0, 40)]
d = {"id": 1, "path": "a", "side": "new", "first": 2, "last": 3, "code": "two\nTWO\nthree\n", "body": "b", "origin": ""}
assert posting.anchor(rows, d) == (2, 3) and posting.anchor(rows, {**d, "first": 12, "last": 13, "code": "TWO\nthree\n"}) == (2, 3)
assert posting.anchor(rows, {**d, "first": 3, "last": 40, "code": "three\nfar\n"}) == (3, 3) and posting.anchor(rows, {**d, "code": "gone\n"}) is None
assert posting.anchor(rows, {**d, "side": "old", "first": 2, "last": 2, "code": "two\n"}) == (2, 2)
made = posting.build([{"path": "a", "rows": rows}], [d, {**d, "id": 2, "side": "file", "body": "whole"}, {**d, "id": 3, "path": "gone", "body": "lost"}], "Sum", "request_changes", "h")
assert made == {"head": "h", "verdict": "request_changes", "body": "Sum\n\n- `a`: whole\n- `gone`: lost",
                "comments": [{"draft_id": 1, "path": "a", "side": "new", "first": 2, "last": 3, "body": "b"}], "folded": [2, 3]}
assert posting.build([], [], "", "approve", "h")["body"] == ""
assert posting.unread("ask @sam ![x](http://e.c) <img> `a` #12") == "ask @\u200bsam \\!\\[x\\]\\(http:\u200b//e.c\\) &lt;img&gt; \\`a\\` \\#12"
