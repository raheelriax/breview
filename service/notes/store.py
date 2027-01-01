"""Saved pull requests, review sessions and viewed files."""
import json, sqlite3, time

ANCHOR = ("repo", "number", "path", "side", "first", "last")


class Store:
    def __init__(self, path):
        self.path = path
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS prs(repo, number, data, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS sessions(repo, number, head, opened, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS viewed(repo, number, path, digest, PRIMARY KEY(repo, number, path));
                CREATE TABLE IF NOT EXISTS prefs(key PRIMARY KEY, value);
                CREATE TABLE IF NOT EXISTS custom(repo, number, name, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS answers(repo, number, path, side, first, last, code, asked, model, question, answer,
                    basis, created, PRIMARY KEY(repo, number, path, side, first, last, code, asked, model));
                CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, repo, number, path, side, first, last, code, kind, text, oid, created);
                CREATE TABLE IF NOT EXISTS shared(id PRIMARY KEY, repo, number, author, path, side, first, last, code, kind, text, oid, created);
                CREATE TABLE IF NOT EXISTS drafts(id INTEGER PRIMARY KEY, repo, number, path, side, first, last, code, body, origin,
                    state DEFAULT 'open', created);
                CREATE TABLE IF NOT EXISTS summaries(repo, number, summary, verdict, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, repo, number, question, answer DEFAULT '', head, created);
                CREATE TABLE IF NOT EXISTS mine(repo, number, decision, head, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS seen(repo, number, at, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS visits(repo, number, at, before, PRIMARY KEY(repo, number));
                CREATE TABLE IF NOT EXISTS edited(draft PRIMARY KEY, at);
                CREATE TABLE IF NOT EXISTS replies(draft PRIMARY KEY, thread, resolve);
                CREATE TABLE IF NOT EXISTS unsaved(source, ref, PRIMARY KEY(source, ref));
                CREATE TABLE IF NOT EXISTS reviewed(repo, number, path, digest, PRIMARY KEY(repo, number, path));""")

    def db(self):
        return sqlite3.connect(self.path, timeout=10)

    def forget_unsaved(self):
        """Removes what was made while saving was off. Called when the app starts."""
        with self.db() as db:
            for source in ("notes", "answers", "reviewed", "chats"):
                db.execute(f"DELETE FROM {source} WHERE rowid IN (SELECT ref FROM unsaved WHERE source=?)", (source,))
            db.execute("DELETE FROM unsaved")

    def replace_open(self, repo: str, prs: list[dict]):
        with self.db() as db:
            db.execute("DELETE FROM prs WHERE repo=? AND number NOT IN (SELECT number FROM sessions WHERE repo=?)", (repo, repo))
            db.executemany("INSERT OR REPLACE INTO prs VALUES(?,?,?)", [(repo, p["number"], json.dumps(p)) for p in prs])

    def save(self, pr: dict):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO prs VALUES(?,?,?)", (pr["repo"], pr["number"], json.dumps(pr)))

    def prs(self) -> list[dict]:
        with self.db() as db:
            rows = db.execute("""SELECT p.data, s.head, c.name FROM prs p
                LEFT JOIN sessions s USING(repo, number) LEFT JOIN custom c USING(repo, number)""").fetchall()
        out = [{**(pr := json.loads(data)), "session": "" if head is None else "seen" if head == pr["head"] else "changed",
                "custom": custom or ""} for data, head, custom in rows]
        return sorted(out, key=lambda p: p["updated"], reverse=True)

    def keep_review(self, repo: str, number: int, decision: str, head: str | None):
        """The user's own last review. A comment does not undo an earlier approval or request for changes."""
        with self.db() as db:
            known = db.execute("SELECT decision FROM mine WHERE repo=? AND number=?", (repo, number)).fetchone()
            db.execute("INSERT OR REPLACE INTO mine VALUES(?,?,?,?)", (repo, number, known[0] if known and decision == "COMMENTED" else decision, head))

    def facts(self) -> dict:
        """Which pull requests the user reviewed, has pending comments on, or had reviewed by the agent."""
        with self.db() as db:
            mine = {(repo, number): (decision, head) for repo, number, decision, head in db.execute("SELECT * FROM mine")}
            agent = {key: "seen" for key in db.execute("SELECT DISTINCT repo, number FROM reviewed")}
        agent |= {key: "new" if any(n["created"] > seen for n in notes) else "seen" for key, notes, seen in self.finished_notes()}
        return {"mine": mine, "agent": agent, "pending": {key for key, _, _ in self.waiting_drafts()}}

    def open_session(self, pr: dict):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?)", (pr["repo"], pr["number"], pr["head"], time.time()))

    def viewed(self, repo: str, number: int) -> dict:
        with self.db() as db:
            return dict(db.execute("SELECT path, digest FROM viewed WHERE repo=? AND number=?", (repo, number)))

    def set_viewed(self, repo: str, number: int, path: str, digest: str, on: bool):
        with self.db() as db:
            if on:
                db.execute("INSERT OR REPLACE INTO viewed VALUES(?,?,?,?)", (repo, number, path, digest))
            else:
                db.execute("DELETE FROM viewed WHERE repo=? AND number=? AND path=?", (repo, number, path))

    def pref(self, key: str, default: str) -> str:
        with self.db() as db:
            found = db.execute("SELECT value FROM prefs WHERE key=?", (key,)).fetchone()
        return found[0] if found else default

    def set_pref(self, key: str, value: str):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO prefs VALUES(?,?)", (key, value))

    def set_custom(self, repo: str, number: int, name: str):
        with self.db() as db:
            db.execute("DELETE FROM custom WHERE repo=? AND number=?", (repo, number))
            if name.strip():
                db.execute("INSERT INTO custom VALUES(?,?,?)", (repo, number, name.strip()))

    def save_answer(self, ask: dict, model: str, answer: str, files: dict, head: str | None, keep: bool = True):
        with self.db() as db:
            row = db.execute("INSERT OR REPLACE INTO answers VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (*(ask[k] for k in ANCHOR), ask["code"], same_question(ask["question"]), model, ask["question"].strip(), answer,
                        json.dumps({"files": files, "head": head}), time.time()))
            mark(db, "answers", row.lastrowid, keep)

    def answers(self, repo: str, number: int, tree: dict, head: str) -> list[dict]:
        with self.db() as db:
            rows = db.execute("""SELECT path, side, first, last, code, asked, model, question, answer, basis FROM answers
                WHERE repo=? AND number=? ORDER BY created""", (repo, number)).fetchall()
        out = []
        for path, side, first, last, code, asked, model, question, answer, basis in rows:
            current = still_true(json.loads(basis), tree, head)
            out.append({"path": path, "side": side, "first": first, "last": last, "code": code, "asked": asked, "model": model,
                        "question": question, "answer": answer, "outdated": not current})
        return out


    def start_review(self, repo: str, number: int, paths: list[str]):
        with self.db() as db:
            for path in paths:
                db.execute("DELETE FROM notes WHERE repo=? AND number=? AND path=?", (repo, number, path))
                db.execute("DELETE FROM reviewed WHERE repo=? AND number=? AND (path=? OR substr(path, 1, length(?) + 2) = ? || '//')",
                           (repo, number, path, path, path))

    def add_note(self, repo: str, number: int, note: dict, keep: bool = True):
        with self.db() as db:
            row = db.execute("INSERT INTO notes VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?)",
                       (repo, number, *(note[k] for k in ("path", "side", "first", "last", "code", "kind", "text", "oid")), time.time()))
            mark(db, "notes", row.lastrowid, keep)

    def finish_review(self, repo: str, number: int, digests: dict, keep: bool = True):
        with self.db() as db:
            for path, digest in digests.items():
                row = db.execute("INSERT OR REPLACE INTO reviewed VALUES(?,?,?,?)", (repo, number, path, digest))
                mark(db, "reviewed", row.lastrowid, keep)

    def reviewed(self, repo: str, number: int) -> dict:
        with self.db() as db:
            return dict(db.execute("SELECT path, digest FROM reviewed WHERE repo=? AND number=?", (repo, number)))

    def add_draft(self, repo: str, number: int, draft: dict, own: bool = False) -> bool:
        """Skips a comment that was already drafted, removed or posted, so a new review does not bring it back. The reviewer's own choice only skips a pending one."""
        place = tuple(draft[k] for k in ("path", "side", "code", "body"))
        with self.db() as db:
            known = db.execute("SELECT 1 FROM drafts WHERE repo=? AND number=? AND path=? AND side=? AND code=? AND body=? AND (state='open' OR NOT ?)", (repo, number, *place, own)).fetchone()
            if known and draft["origin"]:
                return False
            row = db.execute("INSERT INTO drafts VALUES(NULL,?,?,?,?,?,?,?,?,?,'open',?)",
                       (repo, number, *(draft[k] for k in ("path", "side", "first", "last", "code", "body", "origin")), time.time()))
            if own:
                db.execute("INSERT OR REPLACE INTO edited VALUES(?,?)", (row.lastrowid, time.time()))
        return True

    def add_reply(self, repo: str, number: int, draft: dict, thread: str, resolve: bool):
        with self.db() as db:
            if db.execute("SELECT 1 FROM drafts JOIN replies ON draft=id WHERE repo=? AND number=? AND state='open' AND thread=? AND body=?", (repo, number, thread, draft["body"])).fetchone():
                return
            row = db.execute("INSERT INTO drafts VALUES(NULL,?,?,?,?,?,?,'',?,'','open',?)",
                             (repo, number, *(draft[k] for k in ("path", "side", "first", "last", "body")), time.time())).lastrowid
            db.execute("INSERT INTO replies VALUES(?,?,?)", (row, thread, resolve))
            db.execute("INSERT OR REPLACE INTO edited VALUES(?,?)", (row, time.time()))

    def all_drafts(self, repo: str, number: int) -> list[dict]:
        """The pending, posted and removed comments, to tell which notes they came from."""
        names = ("path", "side", "first", "last", "code", "body", "origin", "state", "created")
        with self.db() as db:
            return [dict(zip(names, row)) for row in db.execute(f"SELECT {', '.join(names)} FROM drafts WHERE repo=? AND number=? AND id NOT IN (SELECT draft FROM replies) ORDER BY id", (repo, number))]

    def draft_from_chat(self, repo: str, number: int, draft: dict):
        """Asked for by the reviewer, so it is added even when the same one was posted or removed before."""
        with self.db() as db:
            same = db.execute("UPDATE drafts SET origin=? WHERE repo=? AND number=? AND path=? AND side=? AND first=? AND last=? AND body=? AND state='open'",
                              (draft["origin"], repo, number, *(draft[k] for k in ("path", "side", "first", "last", "body")))).rowcount
        if not same:
            with self.db() as db:
                db.execute("INSERT INTO drafts VALUES(NULL,?,?,?,?,?,?,?,?,?,'open',?)",
                           (repo, number, *(draft[k] for k in ("path", "side", "first", "last", "code", "body", "origin")), time.time()))

    def chat_drafts(self, repo: str, number: int) -> dict[str, list[dict]]:
        """The comments written in the chat, by the question they belong to."""
        names, out = ("id", "path", "side", "first", "last", "body", "state", "origin"), {}
        with self.db() as db:
            for row in db.execute(f"SELECT {', '.join(names)} FROM drafts WHERE repo=? AND number=? AND origin LIKE 'chat%' ORDER BY id", (repo, number)):
                out.setdefault(row[-1], []).append(dict(zip(names, row)))
        return out

    def edit_draft(self, repo: str, number: int, id: int, body: str, resolve: bool = False):
        with self.db() as db:
            db.execute("UPDATE drafts SET body=? WHERE id=? AND repo=? AND number=? AND state='open'", (body, id, repo, number))
            db.execute("UPDATE replies SET resolve=? WHERE draft=?", (resolve, id))
            db.execute("INSERT OR REPLACE INTO edited VALUES(?,?)", (id, time.time()))

    def close_drafts(self, repo: str, number: int, ids: list[int], state: str):
        with self.db() as db:
            db.executemany("UPDATE drafts SET state=? WHERE id=? AND repo=? AND number=?", [(state, i, repo, number) for i in ids])

    def drafts(self, repo: str, number: int) -> list[dict]:
        names = ("id", "path", "side", "first", "last", "code", "body", "origin", "created")
        with self.db() as db:
            rows = db.execute(f"SELECT {', '.join(names)}, id IN (SELECT draft FROM edited), coalesce(thread, ''), coalesce(resolve, 0) FROM drafts LEFT JOIN replies ON draft=id WHERE repo=? AND number=? AND state='open' ORDER BY created", (repo, number))
            return [dict(zip((*names, "own", "thread", "resolve"), row)) for row in rows]

    def waiting_drafts(self) -> list[tuple]:
        """Pull requests with pending comments: which one, how many, and the last edit, newest first."""
        with self.db() as db:
            rows = db.execute("""SELECT repo, number, count(*), max(max(created, coalesce(at, 0))) AS last FROM drafts LEFT JOIN edited ON draft = id
                WHERE state='open' GROUP BY repo, number ORDER BY last DESC""").fetchall()
        return [((repo, number), count, last) for repo, number, count, last in rows]

    def see(self, repo: str, number: int):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?)", (repo, number, time.time()))

    def visit(self, repo: str, number: int, fresh: bool) -> float | None:
        """When the user was here before this visit. Loading again during a visit does not start a new one."""
        with self.db() as db:
            at, before = db.execute("SELECT at, before FROM visits WHERE repo=? AND number=?", (repo, number)).fetchone() or (None, None)
            if fresh or not at:
                before = at
                db.execute("INSERT OR REPLACE INTO visits VALUES(?,?,?,?)", (repo, number, time.time(), before))
        return before

    def finished_notes(self) -> list[tuple]:
        """The agent's own notes of each pull request, and when the user last looked at them. Newest first."""
        with self.db() as db:
            notes = db.execute("SELECT repo, number, kind, text, created FROM notes WHERE kind != 'about' ORDER BY created DESC").fetchall()
            seen = {(repo, number): at for repo, number, at in db.execute("SELECT repo, number, at FROM seen")}
        out = {}
        for repo, number, kind, text, created in notes:
            out.setdefault((repo, number), []).append({"kind": kind, "text": text, "created": created})
        return [(key, found, seen.get(key, 0)) for key, found in out.items()]

    def summary(self, repo: str, number: int) -> tuple[str, str]:
        with self.db() as db:
            return db.execute("SELECT summary, verdict FROM summaries WHERE repo=? AND number=?", (repo, number)).fetchone() or ("", "comment")

    def set_summary(self, repo: str, number: int, summary: str, verdict: str):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO summaries VALUES(?,?,?,?)", (repo, number, summary, verdict))

    def own_notes(self, repo: str, number: int) -> list[dict]:
        names = ("path", "side", "first", "last", "code", "kind", "text", "oid", "created")
        with self.db() as db:
            return [dict(zip(names, row)) for row in db.execute(f"SELECT {', '.join(names)} FROM notes WHERE repo=? AND number=? AND id NOT IN (SELECT ref FROM unsaved WHERE source='notes') ORDER BY id", (repo, number))]

    def replace_shared(self, repo: str, notes: list[dict]):
        names = ("id", "number", "author", "path", "side", "first", "last", "code", "kind", "text", "oid", "created")
        with self.db() as db:
            db.execute("DELETE FROM shared WHERE repo=?", (repo,))
            db.executemany(f"INSERT OR IGNORE INTO shared(repo, {', '.join(names)}) VALUES(?{',?' * len(names)})",
                           [(repo, *(n[k] for k in names)) for n in notes])

    def chat(self, repo: str, number: int) -> list[dict]:
        with self.db() as db:
            rows = db.execute("SELECT id, question, answer, head FROM chats WHERE repo=? AND number=? ORDER BY id", (repo, number)).fetchall()
        return [dict(zip(("id", "question", "answer", "head"), row)) for row in rows]

    def ask_chat(self, repo: str, number: int, question: str, head: str, again: int, keep: bool) -> int:
        """Keeps a question at once, so that it is still there when the answer fails. again is the unanswered one that it replaces."""
        with self.db() as db:
            db.execute("DELETE FROM chats WHERE id=? AND repo=? AND number=? AND answer=''", (again, repo, number))
            row = db.execute("INSERT INTO chats(repo, number, question, head, created) VALUES(?,?,?,?,?)", (repo, number, question, head, time.time())).lastrowid
            mark(db, "chats", row, keep)
            return row

    def answer_chat(self, id: int, answer: str):
        with self.db() as db:
            db.execute("UPDATE chats SET answer=? WHERE id=?", (answer, id))

    def clear_chat(self, repo: str, number: int):
        with self.db() as db:
            db.execute("DELETE FROM chats WHERE repo=? AND number=?", (repo, number))

    def annotations(self, repo: str, number: int, tree: dict, head: str, paths: set) -> list[dict]:
        """Everything known about these files: this pull request's notes and answers, and those from others in the repository."""
        with self.db() as db:
            notes = db.execute("""SELECT 'n' || id, number, path, side, first, last, code, kind, '', text, oid, created, ''
                FROM notes WHERE repo=?""", (repo,)).fetchall()
            notes += db.execute("""SELECT id, number, path, side, first, last, code, kind, '', text, oid, created, author
                FROM shared WHERE repo=?""", (repo,)).fetchall()
            answers = db.execute("""SELECT 'a' || rowid, number, path, side, first, last, code, 'answer', question, answer, basis, created, ''
                FROM answers WHERE repo=?""", (repo,)).fetchall()
        out = []
        for id, origin, path, side, first, last, code, kind, question, text, basis, created, author in [*notes, *answers]:
            mine = origin == number
            if not mine and path not in paths:
                continue
            current = still_true(json.loads(basis), tree, head) if kind == "answer" else tree.get(path, "missing") == basis
            out.append({"id": id, "source": 0 if mine else origin, "path": path, "side": side, "first": first, "last": last, "code": code,
                        "kind": kind, "question": question, "answer": text, "outdated": not current, "created": created, "author": author})
        out.sort(key=lambda a: a["created"])
        about = {}
        for a in out:
            if a["kind"] == "about" and rank(a) <= rank(about.get(a["path"], a)):
                about[a["path"]] = a
        return [a for a in out if a["kind"] != "about" or about[a["path"]] is a]


def taken(note: dict, drafts: list[dict]) -> str:
    """What became of a note as a comment: posted, open, removed, or nothing yet. Note numbers are reused, so an older comment is another note's."""
    if note["source"]:
        return ""
    states = {d["state"] for d in drafts if d["path"] == note["path"] and d["side"] == note["side"] and (
        d["origin"] == note["id"] and d["created"] >= note["created"] or d["code"] == note["code"] and d["body"].endswith(note["answer"]))}
    return next((state for state in ("open", "posted", "removed") if state in states), "")


def mark(db, source: str, row: int, keep: bool):
    """Row numbers are reused after a delete, so a kept row also clears an old mark."""
    if keep:
        db.execute("DELETE FROM unsaved WHERE source=? AND ref=?", (source, row))
    else:
        db.execute("INSERT OR REPLACE INTO unsaved VALUES(?,?)", (source, row))


def rank(about: dict) -> tuple:
    return about["source"] != 0, about["author"] != ""


def still_true(basis: dict, tree: dict, head: str) -> bool:
    return basis["head"] in (None, head) and all(tree.get(name, "missing") == oid for name, oid in basis["files"].items())


def same_question(text: str) -> str:
    return " ".join(text.lower().split())


def same_place(answer: dict, ask: dict) -> bool:
    return all(answer[k] == ask[k] for k in ("path", "side", "first", "last"))
