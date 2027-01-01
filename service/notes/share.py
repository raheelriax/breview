"""Shares agent notes with everyone who can read the repository, on a git ref that is not a branch.
Each person writes only notes/PR/LOGIN.json, so two people sharing at once never change the same file."""
import hashlib, json, os, re, subprocess, tempfile, threading, time
from pathlib import Path

import localgit
from pulls import diff
from hosts import get
from localgit import run as _run
from notes.store import Store


REF = "refs/blood-review/notes"
NAME = re.compile(r"notes/(\d{1,9})/([A-Za-z0-9][A-Za-z0-9-]{0,38})\.json")
KINDS, SIDES = ("about", "explain", "concern", "bug"), ("new", "old", "file")
LIMIT, TRIES = 2_000_000, 4
README = "Agent review notes shared by BReview. The app writes these files; each person has one per pull request.\n"
LOCK = threading.Lock()


def git(clone: Path, *args, send: bytes | None = None, env: dict | None = None) -> str:
    return _run("git", "-C", clone, *args, send=send, env=env)


def on(repo: dict) -> bool:
    return bool(repo["share"] and repo["save_notes"] and get(repo).features.shared_notes)


def auth(repo: dict) -> list[str]:
    return get(repo).git_options(repo)


def fetch(repo: dict, clone: Path) -> str:
    """The latest shared commit, or an empty string when nobody has shared yet."""
    found = git(clone, *auth(repo), "ls-remote", "origin", REF, env=get(repo).env()).split()
    if not found:
        return ""
    if subprocess.run(["git", "-C", str(clone), "cat-file", "-e", found[0]], capture_output=True).returncode:
        git(clone, *auth(repo), "fetch", "-q", "--no-tags", "origin", f"+{REF}:{REF}", env=get(repo).env())
    return found[0]


def files(clone: Path, commit: str) -> dict[tuple[int, str], bytes]:
    if not commit:
        return {}
    listed = [line.split("\t", 1) for line in git(clone, "ls-tree", "-r", "-l", "-z", commit).split("\0") if line]
    wanted = [(match, meta.split()) for meta, path in listed if (match := NAME.fullmatch(path))]
    wanted = [(match, meta[2]) for match, meta in wanted if meta[1] == "blob" and int(meta[3]) <= LIMIT]
    done = subprocess.run(["git", "-C", str(clone), "cat-file", "--batch"], input="".join(f"{oid}\n" for _, oid in wanted).encode(),
                          capture_output=True, check=True).stdout
    out, at = {}, 0
    for match, _ in wanted:
        end = done.index(b"\n", at)
        size = int(done[at:end].split()[2])
        out[int(match[1]), match[2]] = done[end + 1:end + 1 + size]
        at = end + size + 2
    return out


def pack(notes: list[dict]) -> bytes:
    return (json.dumps({"version": 1, "notes": notes}, indent=1, sort_keys=True) + "\n").encode()


def valid(note) -> bool:
    if not isinstance(note, dict):
        return False
    texts, numbers = [note.get(k) for k in ("path", "code", "text", "oid")], [note.get(k) for k in ("first", "last")]
    return (all(isinstance(t, str) and len(t) <= 50_000 for t in texts) and all(type(n) is int and 0 <= n < 10**8 for n in numbers)
            and numbers[0] <= numbers[1] and note.get("kind") in KINDS and note.get("side") in SIDES
            and type(note.get("created")) in (int, float) and 0 <= note["created"] < 10**11 and bool(note["text"].strip()))


def unpack(number: int, author: str, raw: bytes) -> list[dict]:
    """Another person's file. Anything malformed is dropped."""
    try:
        notes = json.loads(raw)["notes"]
        notes = [n for n in notes[:2000] if valid(n)]
    except (ValueError, KeyError, TypeError, RecursionError):
        return []
    out = []
    for n in notes:
        key = json.dumps([number, author, *(n[k] for k in ("path", "side", "first", "last", "kind", "text"))])
        out.append({**{k: n[k] for k in ("path", "side", "first", "last", "code", "kind", "oid")}, "text": diff.shown(n["text"][:4000]),
                    "id": "s" + hashlib.sha256(key.encode()).hexdigest()[:16], "number": number, "author": author, "created": min(n["created"], time.time())})
    return out


def identity(repo: dict, clone: Path) -> dict:
    """Commits carry the name and email this person uses in their own checkout."""
    where = localgit.clone_dir(repo, clone)
    where = where if where.is_dir() else clone
    name, email = (git(where, "config", key).strip() for key in ("user.name", "user.email"))
    return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}


def commit(clone: Path, who: dict, parent: str, path: str, content: bytes, message: str) -> str:
    blob = git(clone, "hash-object", "-w", "--stdin", send=content).strip()
    with tempfile.TemporaryDirectory() as folder:
        env = {**who, "GIT_INDEX_FILE": f"{folder}/index"}
        if parent:
            git(clone, "read-tree", parent, env=env)
        git(clone, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = git(clone, "write-tree", env=env).strip()
    return git(clone, "commit-tree", tree, *(("-p", parent) if parent else ()), "-m", message, env=who).strip()


def push(repo: dict, clone: Path, new: str) -> bool:
    """Never forced. False when someone else shared first."""
    done = subprocess.run(["git", "-C", str(clone), *auth(repo), "push", "-q", "origin", f"{new}:{REF}"], capture_output=True, timeout=120, env=get(repo).env())
    if done.returncode == 0:
        return True
    reason = done.stderr.decode(errors="replace")
    if any(words in reason for words in ("fetch first", "non-fast-forward", "cannot lock ref", "failed to update ref", "reference already exists")):
        return False
    raise RuntimeError(reason.strip().split("\n")[0] or "git push failed")


def publish(repo: dict, clone: Path, who: dict, path: str, content: bytes, message: str, wanted) -> str:
    """Adds one file on top of whatever is shared now. `wanted` says if it is still needed."""
    for _ in range(TRIES):
        parent = fetch(repo, clone)
        if not wanted(parent):
            return parent
        new = commit(clone, who, parent, path, content, message)
        if push(repo, clone, new):
            return new
    raise RuntimeError("Others are sharing at the same time. It will be tried again")


def start(repo: dict, clone: Path) -> bool:
    """Creates the shared notes, or joins the ones a teammate created. True when created."""
    existed = bool(fetch(repo, clone))
    if not existed:
        publish(repo, clone, identity(repo, clone), "README", README.encode(), "Start shared review notes", lambda parent: not parent)
    return not existed


def sync(store: Store, repo: dict, clone: Path, number: int) -> bool:
    """Brings in other people's notes and shares this person's for one pull request. True when new notes arrived."""
    with LOCK:
        name, me = repo["name"], get(repo).viewer()
        seen, latest = store.pref(f"shared:{name}", ""), fetch(repo, clone)
        there, arrived = files(clone, latest), latest != seen
        if arrived:
            store.replace_shared(name, [n for (pr, author), raw in there.items() if author != me for n in unpack(pr, author, raw)])
            store.set_pref(f"shared:{name}", latest)
        notes = store.own_notes(name, number)
        mine = pack(notes)
        if there.get((number, me)) != mine and (notes or (number, me) in there):
            publish(repo, clone, identity(repo, clone), f"notes/{number}/{me}.json", mine, f"Review notes for #{number}", lambda _parent: True)
        return arrived
