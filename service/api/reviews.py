"""Reviews by the agent."""
import asyncio, hashlib, json, subprocess, threading, time
from pathlib import Path

from agents import cli, review, sdk, setup, whole
from agents.workspace import Workspaces
from api.answers import Answers
from api.chats import Chats
from api.drafts import Drafts
from api.repos import Repos
from config import commands, settings
import localgit
from pulls import diff, lookups, material, others
from hosts import get
from notes import share
from notes.store import Store, taken


RULES = "Report each note as soon as you find it, with file, line and type. Do not post to {name}. Do not change files."


class Reviews:
    def __init__(self, store: Store, cache: Path, repos: Repos, workspaces: Workspaces, answers: Answers, chats: Chats, drafts: Drafts):
        self.store, self.cache, self.repos, self.workspaces = store, cache, repos, workspaces
        self.answers, self.chats, self.drafts = answers, chats, drafts

    def values(self, repo, number) -> dict:
        """What {link} and the others stand for. With no number, an example. The author of a pull request picks its title and
        branches, so the prompt only points to them and the agent gets the text itself as data."""
        pr = next((p for p in self.store.prs() if p["repo"] == repo["name"] and p["number"] == number), {})
        return {"link": pr.get("url") or get(repo).pull_url(repo, number or 123), "number": number or 123,
                **{key: f"({key} in the pull request data)" for key in ("title", "branch", "base")}}

    def about(self, repo, number) -> str:
        pr = next((p for p in self.store.prs() if p["repo"] == repo["name"] and p["number"] == number), {})
        return json.dumps({key: str(pr.get(key, ""))[:300] for key in ("title", "branch", "base")}, ensure_ascii=False)

    def default_prompt(self) -> str:
        return settings.read(self.repos.config).get("defaults", {}).get("prompt", "")

    def prompt(self, args, emit):
        """What the popup and the settings show about a prompt. Without a text it is the one of the last review, or the saved one."""
        repo, number = self.repos.get(args["repo"], {"name": args["repo"] or "acme/orders", "prompt": self.default_prompt()}), int(args["number"])
        entry = settings.entry(settings.read(self.repos.config), args["repo"]) or {}
        last = self.store.pref(f"prompt {repo['name']}#{number}", repo["prompt"]) if number else repo["prompt"]
        text = last if args["text"] is None else args["text"]
        used = text.strip() or self.default_prompt()
        name, where = commands.check(used, repo.get("path"))
        emit({"type": "prompt", "repo": args["repo"], "number": number, "fresh": args["text"] is None, "text": text, "saved": repo["prompt"], "own": bool(entry.get("prompt", "").strip()),
              "command": name, "place": where, "first": commands.fill(used, self.values(repo, number)) + (f"\n\nPull request data:\n{self.about(repo, number)}" if number else ""), "rules": RULES.format(name=get(repo).name)})

    def review(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        name, clone = repo["name"], get(repo).bare_clone(repo, self.cache)
        head, tree = localgit.tree(clone, number)
        files = [f for f in diff.parse_patch(*localgit.stored_patch(clone, number), limit=None) if f["rows"]]
        prompt = repo["prompt"] if args.get("prompt") is None else args["prompt"].strip() or self.default_prompt()
        if args.get("prompt") is not None:
            self.store.set_pref(f"prompt {name}#{number}", prompt)
        if args.get("save") and args.get("prompt"):
            self.repos.save_prompt(name, prompt)
        asked = commands.expand(prompt, repo.get("path"), self.values(repo, number))
        if prompt:
            mark = hashlib.sha256(commands.expand(prompt, repo.get("path")).encode()).hexdigest()[:8]
            files = [{**f, "digest": f"{f['digest']}-{mark}"} for f in files]
        seen = self.store.reviewed(name, number)
        skipped = [f for f in files if review.SKIPPED.search(f["path"])]
        todo = [f for f in files if f not in skipped and seen.get(f["path"]) != f["digest"]]
        if not todo:
            drafted = self.drafts.after_review(repo, number, tree, head, True, time.time(), emit)
            self.answers.emit(clone, name, number, emit)
            emit({"type": "status", "text": review.outcome(0, 0, len(skipped)) + drafted})
            return
        (root, indexed), rest, waited = setup.ready(lambda tell: self.workspaces.prepare(clone, name, number, tell, cli.indexable(repo)),
                                                    lambda: others.gather(repo, clone, number, self.cache), emit, len(todo))
        emit = setup.later(emit, waited)
        emit({"type": "started", "text": f"Reviewing {len(todo)} files"})
        emit({"type": "step", "kind": "start", "text": commands.check(prompt, repo.get("path"))[0], "words": "", "seconds": 0})
        browse = not settings.unattended(repo)
        lead, folders = review.guides(repo["skills"], browse, asked, whole.SYSTEM)
        known = [a for a in self.answers.notes(repo, number, tree, head, {f["path"] for f in (files if lead else todo)}) if not (a["source"] and a["outdated"])]
        drafts = self.store.all_drafts(name, number)
        known = [a for a in known if taken(a, drafts) != "posted"]
        posted = [d for d in drafts if d["state"] == "posted"]
        title = self.about(repo, number)
        names, _ = localgit.changes(clone, number, [])
        shown, began, kinds = 0.0, time.time(), []

        def save(note):
            nonlocal shown
            kinds.append(note["kind"])
            self.store.add_note(name, number, {**note, "oid": tree.get(note["path"], "missing")}, repo["save_notes"])
            if time.time() - shown > 1:
                shown = time.time()
                self.answers.emit(clone, name, number, emit)

        if lead:
            report = self.follow(repo, number, clone, root, indexed, prompt, files, todo, known, names, save, emit, lead, folders, rest, browse, posted)
            emit({"type": "progress", "done": len(todo), "total": len(todo), "notes": sum(k != "about" for k in kinds), "bugs": kinds.count("bug"), "seconds": int(time.time() - began)})
            drafted = self.drafts.after_review(repo, number, tree, head, True, began, emit, report) + self.share_notes(repo, clone, number)
            self.answers.emit(clone, name, number, emit)
            emit({"type": "status", "text": review.outcome(len(todo), 0, len(skipped)) + drafted})
            return
        work = review.review(root, indexed, title, names, todo, known, seen,
                             lambda paths: self.store.start_review(name, number, paths), save,
                             lambda key, digest: self.store.finish_review(name, number, {key: digest}, repo["save_notes"]), emit,
                             brain=settings.brain(repo), others=rest, posted=posted)
        try:
            done = asyncio.run(sdk.until_stopped(work, emit.closed))
            drafted = self.drafts.after_review(repo, number, tree, head, len(done) == len(todo), began, emit)
            drafted += self.share_notes(repo, clone, number)
        finally:
            self.answers.emit(clone, name, number, emit)
        emit({"type": "status", "text": review.outcome(len(done), len(todo) - len(done), len(skipped)) + drafted})

    def follow(self, repo, number, clone, root, indexed, prompt, files, todo, known, names, save, emit, lead, folders, rest, browse, posted) -> str:
        """The reviewer gave rules, so they lead: one agent follows them over the whole pull request. Its report goes to the chat."""
        name, fresh = repo["name"], {f["path"] for f in todo}
        try:
            about = get(repo).overview(repo, number)
        except (RuntimeError, subprocess.SubprocessError):
            about = json.loads(self.about(repo, number))
        try:
            live = lookups.state(repo, number)
            about = {"live": live, **about} if live else about
        except (RuntimeError, subprocess.SubprocessError):
            about = {"live": "not known", **about}
        brain = settings.brain(repo)
        shown, long = whole.fitting(files)
        kept = material.gather(repo, clone, number, [f["path"] for f in files], long, self.cache.resolve() / "material" / name / str(number),
                               lookups.blames(clone, number, files) if brain[0] in cli.NAMES else "")
        source = commands.source(prompt, repo.get("path"))
        if browse and source.endswith("/SKILL.md") and Path(source).is_absolute():
            folders = (*folders, Path(source).resolve().parent)
        asked = whole.prompt_for(about, names, shown, long, kept, source, [a for a in known if a["path"] in fresh], [a for a in known if a["path"] not in fresh],
                                 sorted(fresh) if len(fresh) < len(files) else [], rest, posted)
        self.store.start_review(name, number, sorted(fresh))
        report = asyncio.run(sdk.until_stopped(whole.run(root, indexed, asked, files, save, emit, lead, (*folders, kept, *rest[1]), brain, lookups.Lookups(clone, number)), emit.closed))
        self.store.finish_review(name, number, {f["path"]: f["digest"] for f in todo}, repo["save_notes"])
        if report:
            head = localgit.tree(clone, number)[0]
            self.store.answer_chat(self.store.ask_chat(name, number, prompt or "Review", head, 0, repo["save_notes"]), report)
            self.chats.emit_chat(clone, name, number, emit)
        return report

    def share_notes(self, repo, clone, number) -> str:
        if not share.on(repo):
            return ""
        try:
            share.sync(self.store, repo, clone, number)
            return " · shared with your team"
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            return f" · not shared yet: {error}"

    def prepare(self, args, _emit):
        repo = self.repos[args["repo"]]
        work = lambda: self.workspaces.prepare(get(repo).bare_clone(repo, self.cache), repo["name"], int(args["number"]), index=cli.indexable(repo))
        threading.Thread(target=work, daemon=True).start()
