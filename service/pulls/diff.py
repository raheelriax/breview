"""Turns a git patch and its review threads into fixed-height rows for the UI."""
import hashlib, math, re, time

MAX_FILE_ROWS = 3000
HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)")
KINDS = {"+": "add", "-": "del", " ": "ctx"}


HIDDEN = {c: f"⟨U+{c:04X}⟩" for c in (*range(0x09), *range(0x0B, 0x20), *range(0x7F, 0xA0), 0xAD, 0x061C, 0x180E, 0x200B, 0x200C, 0x200E, 0x200F, *range(0x2028, 0x202F),
                                      *range(0x2060, 0x2070), 0xFEFF, *range(0xE0000, 0xE0080))}
SPECIAL = {"120000": "symlink", "160000": "submodule"}


def row(kind, text, old=0, new=0):
    return {"k": kind, "o": old, "n": new, "t": text.translate(HIDDEN)}


def shown(text: str) -> str:
    """Makes hidden and direction-changing characters visible."""
    return text.translate(HIDDEN)


def parse_raw(raw: str) -> list[dict]:
    parts, out = iter(raw.split("\0")), []
    for meta in parts:
        if not meta:
            continue
        old_mode, new_mode, _, _, status = meta[1:].split(" ")
        before = next(parts)
        path = next(parts) if status[0] in "RC" else before
        out.append({"path": path, "from": before if path != before else "", "status": status[0],
                    "modes": (old_mode, new_mode), "digest": hashlib.sha256(f"{meta}\0{before}\0{path}".encode()).hexdigest()})
    return out


def notes(file: dict) -> list[str]:
    (old, new), status = file["modes"], file["status"]
    out = [f"Renamed from {file['from']}"] if status == "R" else [f"Copied from {file['from']}"] if status == "C" else []
    if status == "A":
        out.append("New " + SPECIAL.get(new, "executable file" if new == "100755" else "file"))
    elif status == "D":
        out.append("Deleted " + SPECIAL.get(old, "file"))
    elif old != new:
        out.append(f"Mode changed {old} → {new}" + (f" (now a {SPECIAL[new]})" if new in SPECIAL else ""))
    return out


def parse_patch(raw: str, patch: str, limit: int | None = MAX_FILE_ROWS) -> list[dict]:
    files, chunks = parse_raw(raw), re.split(r"^diff --git ", patch, flags=re.M)[1:]
    if len(chunks) != sum(2 if f["status"] == "T" else 1 for f in files):
        raise RuntimeError("The file list and the patch from git do not match")
    for file in files:
        rows, added, deleted = [row("note", n) for n in notes(file)], 0, 0
        for chunk in [chunks.pop(0) for _ in range(2 if file["status"] == "T" else 1)]:
            header, old, new = True, 0, 0
            for line in chunk.split("\n")[1:]:
                hunk = HUNK.match(line)
                if hunk:
                    header, old, new = False, int(hunk[1]), int(hunk[2])
                    rows.append(row("hunk", hunk[3] or "…"))
                elif header:
                    if line.startswith("Binary files"):
                        rows.append(row("note", "Binary file changed, contents not shown"))
                elif line[:1] in KINDS:
                    kind = KINDS[line[0]]
                    rows.append(row(kind, line[1:].expandtabs(4), old if kind != "add" else 0, new if kind != "del" else 0))
                    added, deleted = added + (kind == "add"), deleted + (kind == "del")
                    old, new = old + (kind != "add"), new + (kind != "del")
        if limit and len(rows) > limit:
            rows = [*rows[:limit], row("note", f"{len(rows) - limit} more lines not shown")]
        file.update(added=added, deleted=deleted, rows=rows)
    return files


def outside(files: list[dict], threads: list[dict]) -> list[dict]:
    known = {name for f in files for name in (f["path"], f["from"])}
    lost = [t for t in threads if t.path not in known]
    if not lost:
        return []
    rows = [r for t in lost for r in (row("note", t.path or "General comment"), *comment_rows(t))]
    return [{"path": "Comments outside this diff", "from": "", "added": 0, "deleted": 0, "rows": rows,
             "digest": hashlib.sha256(repr(rows).encode()).hexdigest()}]


def plain(body: str) -> str:
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r"</?[a-zA-Z][^>]*>", "", body)
    return re.sub(r"\n\s*\n", "\n\n", body).strip()


def ago(when: float) -> str:
    if not math.isfinite(when):
        return ""
    seconds = max(time.time() - when, 0)
    for size, unit in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return f"{int(seconds // size)}{unit} ago"
    return "just now"


def hunk_to(patch: str, path: str, side: str, line: int) -> str:
    """The part of a patch that ends at a line, for a service that does not send it with a thread."""
    mark, place = (f"--- a/{path}", 0) if side == "old" else (f"+++ b/{path}", 1)
    for chunk in re.split(r"^diff --git ", patch, flags=re.M)[1:]:
        kept, at = [], [0, 0]
        lines = chunk.split("\n")
        header = next((i for i, text in enumerate(lines) if HUNK.match(text)), len(lines))
        if mark not in (text.rstrip("\t") for text in lines[:header]):
            continue
        for text in lines[header:]:
            if hunk := HUNK.match(text):
                kept, at = [text], [int(hunk[1]), int(hunk[2])]
            elif text[:1] in KINDS:
                kept.append(text)
                counts = KINDS[text[0]] != "add", KINDS[text[0]] != "del"
                if counts[place] and at[place] == line:
                    return "\n".join(kept)
                at = [at[0] + counts[0], at[1] + counts[1]]
    return ""


def thread_code(thread) -> list[dict]:
    """The lines a thread is about, numbered as they are now."""
    lines, old, new = thread.hunk.split("\n"), 0, 0
    if not thread.lines or not (hunk := HUNK.match(lines[0])):
        return []
    old, new, rows, side = int(hunk[1]), int(hunk[2]), [], "o" if thread.side == "old" else "n"
    for line in lines[1:]:
        if line[:1] in KINDS:
            kind = KINDS[line[0]]
            rows.append(row(kind, line[1:].expandtabs(4), old if kind != "add" else 0, new if kind != "del" else 0))
            old, new = old + (kind != "add"), new + (kind != "del")
    first, last = thread.lines
    end = max((r[side] for r in rows), default=0)
    start = next((i for i, r in enumerate(rows) if r[side] and r[side] >= end - (last - first)), len(rows))
    return [{"k": r["k"], "n": (r[side] or r["o"] or r["n"]) + last - end, "t": r["t"]} for r in rows[start:]]


def comment_rows(thread: dict) -> list[dict]:
    state = "Resolved" if thread.resolved else "Outdated" if thread.outdated else ""
    rows = []
    for index, comment in enumerate(thread.comments):
        rows.append(row("author", "\t".join((comment.author, state if index == 0 else "", ago(comment.created), *([thread.id] if index == 0 else [])))))
        rows += [row("comment", line.expandtabs(4)) for line in plain(comment.body).split("\n")]
    return rows


def with_threads(file: dict, threads: list[dict]) -> list[dict]:
    at, top = {}, []
    for thread in threads:
        side = "o" if thread.side == "old" else "n"
        index = next((i for i, r in enumerate(file["rows"]) if thread.line and r[side] == thread.line), None)
        (top if index is None else at.setdefault(index, [])).extend(comment_rows(thread))
    out = list(top)
    for index, item in enumerate(file["rows"]):
        out += [item, *at.get(index, [])]
    return out
