"""Settings, the setup guide and the repositories shown."""
import json, subprocess
from pathlib import Path

import platforms
from api.answers import Answers
from api.pulls import Pulls
from api.repos import Repos
from config import guide, settings
from hosts import described, find, get, keep, remotes, server_of
from notes import share


class Options:
    def __init__(self, cache: Path, repos: Repos, answers: Answers, pulls: Pulls):
        self.cache, self.repos, self.answers, self.pulls = cache, repos, answers, pulls

    def guide(self, args, emit):
        """The setup steps for one agent, which is used once they are done. The guide opens by itself until it has been closed once."""
        action = args["action"]
        config = settings.read(self.repos.config)
        current = settings.resolve(config, {"name": "all repositories"})["agent"]
        if action == "close":
            self.keep_guide(guided=True)
            return
        name = args["agent"] or current
        chosen = json.loads(json.dumps(config))
        settings.change(chosen, "", "agent", name)
        brain = settings.brain(settings.resolve(chosen, {"name": "all repositories"}))
        if action in ("copy", "open"):
            step = guide.steps(*brain)[int(args["step"])]
            if action == "copy":
                platforms.here().require("copy", "copy")
                platforms.here().copy(step["command"])
            else:
                platforms.here().require("links", "open links")
                platforms.here().open(step["link"])
            return
        listed = guide.listing(*brain)
        ready = all(step["state"] != "todo" for step in listed)
        if action == "start" and config.get("guided"):
            emit({"type": "ready", "ready": ready})
            return
        if ready and name != current:
            self.keep_guide(agent=name)
        emit({"type": "guide", "agent": name, "agents": [{"value": v, "label": label} for v, label in settings.BY_KEY["agent"]["options"]], "steps": listed})

    def keep_guide(self, guided: bool = False, agent: str = ""):
        with self.repos.changing:
            config = settings.read(self.repos.config)
            if guided:
                config["guided"] = True
            if agent:
                settings.change(config, "", "agent", agent)
            settings.save(config, self.repos.config)
            self.repos.load()

    def settings(self, args, emit):
        """Shows the settings of one repository, or of all with an empty name, after making the change asked for."""
        action, name, key = args["action"], args["repo"], args["key"]
        if action != "show":
            with self.repos.changing:
                config = settings.read(self.repos.config)
                if action == "add":
                    name = self.add_repo(config, args["value"].strip())
                elif action == "remove":
                    config["repos"] = [r for r in config.get("repos", []) if r["name"] != name]
                    self.repos.forget_visit(name)
                    name = ""
                elif action in ("set", "reset", "choose"):
                    if action == "choose" and key not in (settings.entry(config, name) or {}):
                        name = ""
                    settings.change(config, name, key, None if action == "reset" else args["value"])
                    self.repos.keep_path(config, name)
                    if key == "share" and settings.entry(config, name).get("share"):
                        self.start_sharing(config, name)
                for repo in config.get("repos", []):
                    settings.resolve(config, repo)
                settings.save(config, self.repos.config)
                self.repos.load()
        self.show_settings(name, [name] if action == "add" else [], args, emit, action != "show")

    def show_settings(self, name, added, args, emit, changed=True):
        """The settings of one repository, and after a change everything else that may look different now."""
        config = settings.read(self.repos.config)
        repo = settings.entry(config, name) or {"name": name} if name else None
        items = settings.listing(config, repo)
        if repo and not get(repo).features.shared_notes:
            items = [item for item in items if item["key"] != "share"]
        emit(described(list(self.repos.values())))
        emit({"type": "settings", "repo": name, "repos": list(self.repos), "items": items})
        if not changed:
            return
        self.pulls.emit_prs(emit)
        for one in added:
            try:
                self.pulls.refresh(self.repos[one])
            except (RuntimeError, OSError, subprocess.SubprocessError):
                continue
            self.pulls.emit_prs(emit)
        if args["open_repo"] in self.repos and args["open_number"]:
            repo = self.repos[args["open_repo"]]
            self.answers.emit(get(repo).bare_clone(repo, self.cache), repo["name"], int(args["open_number"]), emit)

    def add_repo(self, config, name) -> str:
        """Takes OWNER/NAME, SERVER/PATH or the address that git uses."""
        remote = remotes.read(name)
        if not remote and not settings.REPO.fullmatch(name):
            raise ValueError("Type it as OWNER/NAME")
        server = remote.server if remote else server_of(name)
        found = find(server, remote.path if remote else name.removeprefix(f"{server}/"))
        entry = settings.entry(config, found.name)
        if not entry:
            config.setdefault("repos", []).append(entry := {"name": found.name})
        keep(config, entry, found.origin)
        self.repos.keep_path(config, found.name)
        return found.name

    def start_sharing(self, config, name):
        repo = settings.resolve(config, settings.entry(config, name))
        get(repo).require("shared_notes", "team notes")
        if get(repo).lookup(get(repo).path(repo))[1]:
            raise ValueError(f"{name} is public, so anyone could read the notes. To share them anyway, run: breview init --public")
        if not repo["save_notes"]:
            raise ValueError("Turn on Save notes and answers first")
        share.start(repo, get(repo).bare_clone(repo, self.cache))
