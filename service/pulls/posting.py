"""Turns a draft into one review."""
import html, re

from hosts.answers import OwnComment, ReviewResult

VERDICTS = {"comment": "commenting", "approve": "approving", "request_changes": "requesting changes"}
CODE = ("add", "del", "ctx")
BELOW = "Comments are on the lines below."
NOTHING_SENT = ReviewResult(url="", comments={}, body="posted", verdict="posted")


class Unfinished(RuntimeError):
    """A review that did not arrive, or not all of it. What is missing is still in the draft."""


def anchor(rows: list[dict], draft: dict) -> tuple[int, int] | None:
    """Where the draft's code is in the current diff, or None. A range never crosses a gap in the diff, because hosts reject that."""
    key = "o" if draft["side"] == "old" else "n"
    wanted = [line for line in draft["code"].split("\n") if line.strip()]
    spots = [i for i, r in enumerate(rows) if r["k"] in CODE and r[key]]
    start = next((i for i in spots if rows[i][key] == draft["first"] and (not wanted or rows[i]["t"] in wanted)), None)
    for line in wanted if start is None else ():
        found = [i for i in spots if rows[i]["t"] == line]
        if found:
            start = min(found, key=lambda i: abs(rows[i][key] - draft["first"]))
            break
    if start is None:
        return None
    first = last = rows[start][key]
    for row in rows[start:]:
        if row["k"] == "hunk" or row[key] > first + draft["last"] - draft["first"]:
            break
        last = row[key] or last
    return first, last


def places(rows: list[dict]) -> list[tuple[int, int]]:
    """Where every row is in the old and in the new file. An added line has the old number that comes next, and a removed one the new number."""
    out, old, new = [], 0, 0
    for i, row in enumerate(rows):
        if not i or row["k"] == "hunk":
            hunk = rows[i:next((j for j in range(i + 1, len(rows)) if rows[j]["k"] == "hunk"), len(rows))]
            old, new = (next((r[key] for r in hunk if r[key]), 0) for key in ("o", "n"))
        out.append((old, new))
        old, new = old + (row["k"] in ("del", "ctx")), new + (row["k"] in ("add", "ctx"))
    return out


def spot(rows: list[dict], side: str, line: int) -> dict:
    key = "o" if side == "old" else "n"
    at = next(i for i, r in enumerate(rows) if r["k"] in CODE and r[key] == line)
    old, new = places(rows)[at]
    return {"kind": rows[at]["k"], "old": old, "new": new}


def build(files: list[dict], drafts: list[dict], summary: str, verdict: str, head: str) -> dict:
    """A host-neutral review: anchored comments carry their draft_id and a plain old/new side; a draft whose
    code moved out of the diff is folded into the body text instead, its draft_id listed separately so it is
    still accounted for once the host reports whether the body posted. start and end tell where the first and last line are on both sides."""
    by_path, comments, loose, folded = {f["path"]: f for f in files}, [], [], []
    replies = [{"draft_id": d["id"], "thread": d["thread"], "body": d["body"]} for d in drafts if d.get("thread")]
    for draft in drafts:
        if draft.get("thread"):
            continue
        file = by_path.get(draft["path"])
        lines = anchor(file["rows"], draft) if file and draft["side"] != "file" else None
        if lines is None:
            name = re.sub(r"[`\s]+", " ", draft["path"])
            loose.append(f"- `{name}`: {draft['body']}")
            folded.append(draft["id"])
            continue
        comments.append({"draft_id": draft["id"], "path": draft["path"], "from": file["from"] or draft["path"], "side": draft["side"], "first": lines[0], "last": lines[1],
                         "start": spot(file["rows"], draft["side"], lines[0]), "end": spot(file["rows"], draft["side"], lines[1]), "body": draft["body"]})
    body = "\n\n".join(part for part in (summary.strip(), "\n".join(loose)) if part)
    if not body and not comments and not replies and verdict != "approve":
        raise ValueError("Add a comment or a summary first")
    if not body and (comments and verdict == "comment" or verdict == "request_changes"):
        body = BELOW
    return {"head": head, "verdict": verdict, "body": body, "comments": comments, "folded": folded, "replies": replies}


def content(comment: dict) -> list[tuple]:
    return sorted((k, v) for k, v in comment.items() if k != "draft_id")


def unposted(comments: list[dict], posted: list[OwnComment]) -> list[dict]:
    """The comments that are not on the pull request yet, each once."""
    text, out = lambda body: body.replace("\r\n", "\n").strip(), []
    for comment in comments:
        there = any(p.path == comment["path"] and p.side == comment["side"] and comment["last"] in p.lines and text(p.body) == text(comment["body"]) for p in posted)
        if not there and content(comment) not in map(content, out):
            out.append(comment)
    return out


def unsaid(replies: list[dict], threads: list, me: str) -> list[dict]:
    """The replies that are not in their thread yet."""
    text = lambda body: body.replace("\r\n", "\n").strip()
    there = {(t.id, text(c.body)) for t in threads for c in t.comments if c.author == me}
    return [r for r in replies if (r["thread"], text(r["body"])) not in there]


def arrived(review: dict, sent: list[dict], outcomes: dict) -> list[int]:
    """The drafts that are on the pull request now. A copy shares the outcome of the one that was sent."""
    told = [(content(c), outcomes.get(c["draft_id"])) for c in sent]
    found = [c["draft_id"] for c in review["comments"] if next((state for same, state in told if same == content(c)), "posted") == "posted"]
    found += [r["draft_id"] for r in review["replies"] if outcomes.get(r["draft_id"], "posted") == "posted"]
    return found + [i for i in review["folded"] if outcomes.get(i) == "posted"]


def missing(total: int, posted: int, result: ReviewResult) -> str:
    """Why a review is not finished, or nothing when all of it arrived."""
    pending, error = total - posted, result.error
    if pending and posted:
        return f"{posted} of {total} comments posted. {pending} {'is' if pending == 1 else 'are'} still pending. {error}".strip()
    if pending or {result.body, result.verdict} & {"failed", "unknown"}:
        return error or "The review was not posted"
    return ""


def unread(text: str) -> str:
    """Agent text that nobody has read yet is shown as plain text: no links, images, mentions or HTML."""
    plain = re.sub(r"([\\`*_\[\]()!#|~])", r"\\\1", html.escape(text, quote=False))
    return re.sub(r"(?i)(@|:(?=//)|www(?=\.))", "\\1\u200b", plain)


def overview(notes: list[dict]) -> str:
    bugs, concerns = (sum(n["kind"] == kind for n in notes) for kind in ("bug", "concern"))
    parts = [f"{n} {one if n == 1 else many}" for n, one, many in
             ((bugs, "possible bug", "possible bugs"), (concerns, "thing worth checking", "things worth checking")) if n]
    return f"Found {' and '.join(parts)}." if parts else ""
