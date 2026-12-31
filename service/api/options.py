"""Settings, the setup guide and the repositories shown."""
import json, subprocess
from pathlib import Path

import localgit
from config import guide, settings
from hosts import connect, described, find, get, identify, keep, remotes, server_of
from notes import share


class Options:
    def load(self):
        """Repositories from the config file, and those opened only for this session."""
        config = settings.read(self.config)
        connect(config)
        listed = config.get("repos", [])
        extra = [v for v in self.visiting if not settings.entry(config, v["name"])]
        self.repos = {r["name"]: settings.resolve(config, r) for r in [*listed, *extra]}

    def visit_folder(self):
        """The repository the app was started in is shown without any setup."""
        folder, self.folder = self.folder, ""
        try:
            root = folder and localgit.run("git", "-C", folder, "rev-parse", "--show-toplevel").strip()
            found = identify(Path(root)) if root else None
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return
        if not found:
            return
        asked = next((v for v in self.visiting if v["name"].lower() == found.name.lower()), None)
        if asked or found.name.lower() not in (r.lower() for r in self.repos):
            if not asked:
                self.visiting.append(asked := {"name": found.name, "path": root})
            asked["connection"] = found.origin.connection.id
            self.load()

    def guide(self, args, emit):
        """The setup steps for one agent, which is used once they are done. The guide opens by itself until it has been closed once."""
        action = args["action"]
        config = settings.read(self.config)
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
                subprocess.run(["pbcopy"], input=step["command"].encode(), check=True, timeout=5)
            else:
                subprocess.run(["open", step["link"]], check=True, timeout=5)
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
        with self.changing:
            config = settings.read(self.config)
            if guided:
                config["guided"] = True
            if agent:
                settings.change(config, "", "agent", agent)
            settings.save(config, self.config)
            self.load()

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
                elif action in ("set", "reset", "choose"):
                    if action == "choose" and key not in (settings.entry(config, name) or {}):
                        name = ""
                    settings.change(config, name, key, None if action == "reset" else args["value"])
                    self.keep_path(config, name)
                    if key == "share" and settings.entry(config, name).get("share"):
                        self.start_sharing(config, name)
                for repo in config.get("repos", []):
                    settings.resolve(config, repo)
                settings.save(config, self.config)
                self.load()
        self.show_settings(name, [name] if action == "add" else [], args, emit, action != "show")

    def show_settings(self, name, added, args, emit, changed=True):
        """The settings of one repository, and after a change everything else that may look different now."""
        config = settings.read(self.config)
        repo = settings.entry(config, name) or {"name": name} if name else None
        items = settings.listing(config, repo)
        if repo and not get(repo).features.shared_notes:
            items = [item for item in items if item["key"] != "share"]
        emit(described(list(self.repos.values())))
        emit({"type": "settings", "repo": name, "repos": list(self.repos), "items": items})
        if not changed:
            return
        self.emit_prs(emit)
        for one in added:
            try:
                self.refresh(self.repos[one])
            except (RuntimeError, OSError, subprocess.SubprocessError):
                continue
            self.emit_prs(emit)
        if args["open_repo"] in self.repos and args["open_number"]:
            repo = self.repos[args["open_repo"]]
            self.emit_answers(get(repo).bare_clone(repo, self.cache), repo["name"], int(args["open_number"]), emit)

    def save_prompt(self, name, text):
        with self.changing:
            config = settings.read(self.config)
            settings.change(config, name, "prompt", text)
            self.keep_path(config, name)
            settings.save(config, self.config)
            self.load()

    def keep_path(self, config, name):
        visited, mine = next((v for v in self.visiting if v["name"] == name), {}), settings.entry(config, name) if name else None
        if mine is not None and "path" in visited:
            mine.setdefault("path", visited["path"])
        if mine is not None and "connection" in visited:
            keep(config, mine, get(visited))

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
        self.keep_path(config, found.name)
        return found.name

    def start_sharing(self, config, name):
        repo = settings.resolve(config, settings.entry(config, name))
        get(repo).require("shared_notes", "team notes")
        if get(repo).lookup(get(repo).path(repo))[1]:
            raise ValueError(f"{name} is public, so anyone could read the notes. To share them anyway, run: breview init --public")
        if not repo["save_notes"]:
            raise ValueError("Turn on Save notes and answers first")
        share.start(repo, get(repo).bare_clone(repo, self.cache))
