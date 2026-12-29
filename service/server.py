"""Local service. Every request is a POST that streams NDJSON events. Run: python server.py PORT_FILE [FOLDER [OWNER/REPO#NUMBER]]"""
import asyncio, hmac, json, os, re, secrets, select, socket, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent, cli, diff, github, guide, posting, review, settings, share
from store import Store, same_place, same_question

BATCH = 400
ASKED = re.compile(rf"({settings.REPO.pattern})#\d+")
CACHE = Path("~/.cache/breview").expanduser()


def indexable(repo: dict) -> bool:
    return repo["use_index"] and repo["agent"] not in cli.NAMES


class Service:
    def __init__(self, store: Store, cache: Path, config: Path = settings.CONFIG, folder: str = "", asked: str = ""):
        self.store, self.cache, self.config, self.folder = store, cache, config, folder
        self.workspaces, self.posting = agent.Workspaces(cache), threading.Lock()
        self.changing, self.visiting = threading.Lock(), []
        if named := ASKED.fullmatch(asked):
            self.visiting.append({"name": named[1]})
        self.load()

    def load(self):
        """Repositories from the config file, and those opened only for this session."""
        config = settings.read(self.config)
        listed = config.get("repos", [])
        extra = [v for v in self.visiting if not settings.entry(config, v["name"])]
        self.repos = {r["name"]: settings.resolve(config, r) for r in [*listed, *extra]}

    def visit_folder(self):
        """The repository the app was started in is shown without any setup."""
        folder, self.folder = self.folder, ""
        try:
            root = folder and github.run("git", "-C", folder, "rev-parse", "--show-toplevel").strip()
            name = root and github.identify(Path(root))[0]
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return
        if name and name.lower() not in (r.lower() for r in self.repos):
            self.visiting.append({"name": name, "path": root})
            self.load()

    def guide(self, args, emit):
        """The setup steps for one agent. It opens by itself until it has been closed once."""
        action, name = args["action"], args["agent"]
        with self.changing:
            config = settings.read(self.config)
            if action in ("close", "choose"):
                if action == "close":
                    config["guided"] = True
                else:
                    settings.change(config, "", "agent", name)
                settings.save(config, self.config)
                self.load()
        everywhere = settings.resolve(config, {"name": "all repositories"})
        if action in ("copy", "open"):
            step = guide.steps(*settings.brain(everywhere))[int(args["step"])]
            if action == "copy":
                subprocess.run(["pbcopy"], input=step["command"].encode(), check=True, timeout=5)
            else:
                subprocess.run(["open", step["link"]], check=True, timeout=5)
            return
        if action == "close" or action == "start" and config.get("guided"):
            return
        emit({"type": "guide", "agent": everywhere["agent"], "agents": [{"value": v, "label": label} for v, label in settings.BY_KEY["agent"]["options"]],
              "steps": guide.listing(*settings.brain(everywhere))})

    def settings(self, args, emit):
        """Shows the settings of one repository, or of all with an empty name, after making the change asked for."""
        action, name, key = args["action"], args["repo"], args["key"]
        if action != "show":
            with self.changing:
                config = settings.read(self.config)
                if action == "add":
                    name = self.add_repo(config, args["value"].strip())
                elif action == "remove":
                    config["repos"] = [r for r in config.get("repos", []) if r["name"] != name]
                    self.visiting = [v for v in self.visiting if v["name"] != name]
                    name = ""
                elif action in ("set", "reset"):
                    settings.change(config, name, key, args["value"] if action == "set" else None)
                    self.keep_path(config, name)
                    if key == "share" and settings.entry(config, name).get("share"):
                        self.start_sharing(config, name)
                for repo in config.get("repos", []):
                    settings.resolve(config, repo)
                settings.save(config, self.config)
                self.load()
        config = settings.read(self.config)
        repo = settings.entry(config, name) or {"name": name} if name else None
        emit({"type": "settings", "repo": name, "repos": list(self.repos), "items": settings.listing(config, repo)})
        if action == "show":
            return
        self.emit_prs(emit)
        if action == "add":
            self.refresh(self.repos[name])
            self.emit_prs(emit)
        if args["open_repo"] in self.repos and args["open_number"]:
            repo = self.repos[args["open_repo"]]
            self.emit_answers(github.bare_clone(repo, self.cache), repo["name"], int(args["open_number"]), emit)

    def keep_path(self, config, name):
        visited, mine = next((v for v in self.visiting if v["name"] == name), {}), settings.entry(config, name) if name else None
        if mine is not None and "path" in visited:
            mine.setdefault("path", visited["path"])

    def add_repo(self, config, name) -> str:
        if not settings.REPO.fullmatch(name):
            raise ValueError("Type it as OWNER/NAME")
        found, _ = github.lookup(name)
        if not settings.entry(config, found):
            config.setdefault("repos", []).append({"name": found})
            self.keep_path(config, found)
        return found

    def start_sharing(self, config, name):
        if github.lookup(name)[1] == "PUBLIC":
            raise ValueError(f"{name} is public, so anyone could read the notes. To share them anyway, run: breview init --public")
        repo = settings.resolve(config, settings.entry(config, name))
        if not repo["save_notes"]:
            raise ValueError("Turn on Save notes and answers first")
        share.start(repo, github.bare_clone(repo, self.cache))

    def notes(self, repo, number, tree, head, paths) -> list[dict]:
        """Everything known about these files that this repository's settings allow."""
        def wanted(a):
            if a["author"] and not repo["share"]:
                return False
            if not a["source"] or repo["other_prs"] == "all":
                return True
            return repo["other_prs"] == "current" and not (a["kind"] == "about" and a["outdated"])
        return [a for a in self.store.annotations(repo["name"], number, tree, head, paths) if wanted(a)]

    def list_prs(self, _args, emit):
        emit({"type": "prefs", "group": self.store.pref("group", "repo"), "then": self.store.pref("then", "none")})
        self.emit_prs(emit)
        self.visit_folder()
        with ThreadPoolExecutor(8) as pool:
            jobs = {name: pool.submit(self.refresh, repo) for name, repo in self.repos.items()}
        self.emit_prs(emit)
        for name, job in jobs.items():
            if job.exception():
                emit({"type": "error", "text": f"{name}: {job.exception()}"})

    def refresh(self, repo: dict):
        current = github.open_prs(repo)
        self.store.replace_open(repo["name"], current)
        live = {p["number"] for p in current}
        for pr in self.store.prs():
            if pr["repo"] == repo["name"] and pr["state"] == "open" and pr["number"] not in live:
                now = github.one_pr(repo, pr["number"])
                self.store.save(now)
                if now["state"] != "open":
                    self.workspaces.remove(github.bare_clone(repo, self.cache), repo["name"], pr["number"])

    def emit_prs(self, emit):
        repos = self.repos
        emit({"type": "prs", "prs": [{**p, "mode": r["after_review"], "notes": r["show_notes"], "confirm": r["confirm_submit"], "fold": r["fold_viewed"]}
                                     for p in self.store.prs() if (r := repos.get(p["repo"]))]})

    def open_pr(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        emit({"type": "status", "text": "Fetching changes"})
        with ThreadPoolExecutor(3) as pool:
            fresh, talk = pool.submit(github.one_pr, repo, number), pool.submit(github.threads, repo, number)
            clone = pool.submit(github.bare_clone, repo, self.cache)
            pr, (threads, total), clone = fresh.result(), talk.result(), clone.result()
        files, viewed = diff.parse_patch(*github.patch(clone, pr)), self.store.viewed(repo["name"], number)
        files += diff.outside(files, threads)
        self.store.save(pr)
        self.store.open_session(pr)
        start, rows, listed = 0, [], []
        for file in files:
            mine = [t for t in threads if t["path"] in (file["path"], file["from"])]
            body = [diff.row("file", file["path"]), *diff.with_threads(file, mine)]
            listed.append({"path": file["path"], "old": file["from"], "added": file["added"], "deleted": file["deleted"],
                           "row": start, "digest": file["digest"], "viewed": viewed.get(file["path"]) == file["digest"],
                           "comments": len(mine)})
            rows += body
            start += len(body)
        emit({"type": "files", "head": pr["head"], "files": listed, "total": len(rows)})
        for at in range(0, len(rows), BATCH):
            emit({"type": "rows", "rows": rows[at:at + BATCH]})
        self.emit_answers(clone, repo["name"], number, emit)
        if repo["share"] and repo["save_notes"]:
            try:
                if share.sync(self.store, repo, clone, number):
                    self.emit_answers(clone, repo["name"], number, emit)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                emit({"type": "status", "text": f"Team notes not updated: {error}"})
        if total > len(threads):
            emit({"type": "error", "text": f"Showing {len(threads)} of {total} comment threads"})

    def emit_answers(self, clone, name, number, emit):
        head, tree = github.tree(clone, number)
        found = self.notes(self.repos[name], number, tree, head, github.changed(clone, number))
        found += [{**d, "id": f"d{d['id']}", "source": 0, "kind": "draft", "question": "", "answer": d["body"], "outdated": False, "author": ""}
                  for d in self.store.drafts(name, number)]
        summary, verdict = self.store.summary(name, number)
        emit({"type": "answers", "repo": name, "number": number, "answers": [for_app(a) for a in found], "summary": summary, "verdict": verdict})

    def draft(self, args, emit):
        repo, number, action = self.repos[args["repo"]], int(args["number"]), args["action"]
        name, body = repo["name"], str(args["body"]).strip()
        if action in ("add", "edit") and not body:
            raise ValueError("Type a comment first")
        if action == "add":
            self.store.add_draft(name, number, args)
        elif action == "edit":
            self.store.edit_draft(name, number, int(args["id"][1:]), body)
        elif action == "remove":
            self.store.close_drafts(name, number, [int(args["id"][1:])], "removed")
        elif action == "summary":
            self.store.set_summary(name, number, body, args["verdict"] if args["verdict"] in posting.EVENTS else "comment")
        self.emit_answers(github.bare_clone(repo, self.cache), name, number, emit)

    def submit(self, args, emit):
        repo, number, name = self.repos[args["repo"]], int(args["number"]), args["repo"]
        if args["verdict"] not in posting.EVENTS:
            raise ValueError("Choose comment, approve or request changes")
        self.store.set_summary(name, number, args["summary"], args["verdict"])
        drafts = [d for d in self.store.drafts(name, number) if f"d{d['id']}" in args["ids"]]
        if len(drafts) != len(args["ids"]):
            raise ValueError("Your draft changed. Check it, then submit again")
        text = self.post(repo, number, args["summary"], args["verdict"], drafts, args["head"])
        self.emit_answers(github.bare_clone(repo, self.cache), name, number, emit)
        emit({"type": "posted", "text": text})

    def post(self, repo, number, summary, verdict, drafts, head) -> str:
        with self.posting:
            name, clone = repo["name"], github.bare_clone(repo, self.cache)
            waiting = {d["id"] for d in self.store.drafts(name, number)}
            if not all(d["id"] in waiting for d in drafts):
                raise ValueError("These comments were already posted")
            now = github.one_pr(repo, number)
            if not head or {now["head"], github.tree(clone, number)[0]} != {head}:
                raise ValueError("New commits were pushed. Open the pull request again, check your draft, then submit")
            if verdict != "comment" and now["author"] == github.viewer():
                raise ValueError("GitHub only allows comments on your own pull request")
            files = diff.parse_patch(*github.stored_patch(clone, number), limit=None)
            github.submit(repo, number, posting.build(files, drafts, summary, verdict, head))
            self.store.close_drafts(name, number, [d["id"] for d in drafts], "posted")
            self.store.set_summary(name, number, "", "comment")
        count = len(drafts)
        return f"Posted {count} comment{'' if count == 1 else 's'} to GitHub" if count else "Posted your review to GitHub"

    def after_review(self, repo, number, tree, head, complete, since) -> str:
        """Drafts the findings. Posts them only when the repository asks for it and nothing of the reviewer's own is in the draft."""
        name, mode = repo["name"], repo["after_review"]
        if mode == "notes":
            return ""
        findings = [a for a in self.store.annotations(name, number, tree, head, set()) if a["kind"] in ("bug", "concern") and not a["outdated"] and not a["author"]]
        for a in findings:
            label = "Possible bug: " if a["kind"] == "bug" else "Worth checking: "
            self.store.add_draft(name, number, {**{k: a[k] for k in ("path", "side", "first", "last", "code")}, "body": label + a["answer"], "origin": a["id"]})
        drafts, (summary, verdict) = self.store.drafts(name, number), self.store.summary(name, number)
        if drafts and not summary:
            summary = posting.overview(findings)
            self.store.set_summary(name, number, summary, verdict)
        own_work = any(not d["origin"] for d in drafts) or verdict != "comment" or summary != posting.overview(findings)
        if not drafts:
            return ""
        new = {a["id"] for a in findings if a["created"] >= since}
        older = any(d["origin"] not in new or d["created"] < since for d in drafts)
        if mode == "post" and complete and not own_work and not older:
            unread = [{**d, "body": posting.unread(d["body"])} for d in drafts]
            return " · " + self.post(repo, number, f"Automated review, not checked by a person before posting. {summary}", "comment", unread, head)
        kept = ", kept as a draft because it holds your own work" if mode == "post" and own_work else ", kept as a draft because some of it is from an earlier review" if mode == "post" and older else ""
        return f" · {len(drafts)} in your draft{kept}"

    def review(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        name, clone = repo["name"], github.bare_clone(repo, self.cache)
        head, tree = github.tree(clone, number)
        files = [f for f in diff.parse_patch(*github.stored_patch(clone, number), limit=None) if f["rows"]]
        seen = self.store.reviewed(name, number)
        skipped = [f for f in files if review.SKIPPED.search(f["path"])]
        todo = [f for f in files if f not in skipped and seen.get(f["path"]) != f["digest"]]
        if not todo:
            drafted = self.after_review(repo, number, tree, head, True, time.time())
            self.emit_answers(clone, name, number, emit)
            emit({"type": "status", "text": review.outcome(0, 0, len(skipped)) + drafted})
            return
        root, indexed = self.workspaces.prepare(clone, name, number, emit, indexable(repo))
        emit({"type": "status", "text": f"Reviewing {len(todo)} files"})
        known = [a for a in self.notes(repo, number, tree, head, {f["path"] for f in todo}) if not (a["source"] and a["outdated"])]
        title = next((p["title"] for p in self.store.prs() if (p["repo"], p["number"]) == (name, number)), "")
        names, _ = github.changes(clone, number, [])
        shown, began = 0.0, time.time()

        def save(note):
            nonlocal shown
            self.store.add_note(name, number, {**note, "oid": tree.get(note["path"], "missing")}, repo["save_notes"])
            if time.time() - shown > 1:
                shown = time.time()
                self.emit_answers(clone, name, number, emit)

        work = review.review(root, indexed, title, names, todo, known, seen,
                             lambda paths: self.store.start_review(name, number, paths), save,
                             lambda key, digest: self.store.finish_review(name, number, {key: digest}, repo["save_notes"]), emit,
                             *review.guides(repo["skills"], browse=repo["after_review"] != "post"), settings.brain(repo))
        try:
            done = asyncio.run(agent.until_stopped(work, emit.closed))
            drafted = self.after_review(repo, number, tree, head, len(done) == len(todo), began)
            drafted += self.share_notes(repo, clone, number)
        finally:
            self.emit_answers(clone, name, number, emit)
        emit({"type": "status", "text": review.outcome(len(done), len(todo) - len(done), len(skipped)) + drafted})

    def share_notes(self, repo, clone, number) -> str:
        if not (repo["share"] and repo["save_notes"]):
            return ""
        try:
            share.sync(self.store, repo, clone, number)
            return " · shared with your team"
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            return f" · not shared yet: {error}"

    def prepare(self, args, _emit):
        repo = self.repos[args["repo"]]
        work = lambda: self.workspaces.prepare(github.bare_clone(repo, self.cache), repo["name"], int(args["number"]), index=indexable(repo))
        threading.Thread(target=work, daemon=True).start()

    def ask(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        question = same_question(args["question"])
        if not question:
            raise ValueError("Type a question first")
        clone = github.bare_clone(repo, self.cache)
        head, tree = github.tree(clone, number)
        here = [a for a in self.store.answers(repo["name"], number, tree, head) if same_place(a, args)]
        thread = [a for a in self.notes(repo, number, tree, head, {args["path"]}) if a["id"] in args["thread"]]
        label = ":".join(settings.brain(repo)).removeprefix("claude:")
        same = [a for a in here if (a["asked"], a["code"], a["model"]) == (question, args["code"], label)]
        saved = same[-1] if same else None
        if saved and not saved["outdated"] and not args["fresh"] and repo["reuse_answers"]:
            emit({"type": "text", "text": saved["answer"]})
        else:
            root, indexed = self.workspaces.prepare(clone, repo["name"], number, emit, indexable(repo))
            emit({"type": "status", "text": "Thinking" if indexed else "Thinking, without the code index"})
            earlier = [a for a in thread if same_question(a["question"]) != question]
            names, patch = github.changes(clone, number, [args["path"]])
            prompt = agent.prompt_for(args, earlier, saved["answer"] if saved and saved["outdated"] else None, names, patch)
            answer, files, searched = asyncio.run(agent.until_stopped(agent.ask(root, indexed, prompt, emit, settings.brain(repo)), emit.closed))
            basis = {name: tree.get(name, "missing") for name in {args["path"], *files}}
            self.store.save_answer(args, label, answer, basis, head if searched else None, repo["save_notes"])
        self.emit_answers(clone, repo["name"], number, emit)

    def set_custom(self, args, _emit):
        self.store.set_custom(args["repo"], int(args["number"]), str(args["name"])[:60])

    def set_viewed(self, args, _emit):
        self.store.set_viewed(args["repo"], int(args["number"]), args["path"], args["digest"], args["on"])

    def set_prefs(self, args, _emit):
        for key in ("group", "then"):
            self.store.set_pref(key, str(args[key]))


def for_app(item: dict) -> dict:
    shown = ("id", "source", "path", "side", "first", "last", "code", "kind", "question", "answer", "outdated", "author")
    return {**{k: item[k] for k in shown}, "when": diff.ago(item["created"])}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        service, token = self.server.service, self.server.token
        routes = {"/prs": service.list_prs, "/open": service.open_pr, "/viewed": service.set_viewed,
                  "/prefs": service.set_prefs, "/custom": service.set_custom, "/prepare": service.prepare,
                  "/ask": service.ask, "/review": service.review,
                  "/draft": service.draft, "/settings": service.settings, "/guide": service.guide, "/submit": service.submit}
        if not hmac.compare_digest(self.headers.get("Authorization", ""), f"Bearer {token}") or self.path not in routes:
            self.send_error(403)
            return
        args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()

        def emit(event):
            if not emit.closed():
                self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")

        emit.closed = lambda: bool(select.select([self.connection], [], [], 0)[0]) and not self.connection.recv(1, socket.MSG_PEEK)
        try:
            routes[self.path](args, emit)
            emit({"type": "done"})
        except (agent.Stopped, BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:
            emit({"type": "error", "text": str(error) or type(error).__name__})

    def log_message(self, *_):
        pass


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.token = secrets.token_hex(32)
    store = Store(CACHE / "sessions.sqlite")
    store.forget_unsaved()
    server.service = Service(store, CACHE, settings.CONFIG, *sys.argv[2:4])
    with os.fdopen(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        out.write(f"{server.server_port}\n{server.token}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
