"""Settings, the setup guide and the repositories shown."""
import subprocess
from pathlib import Path

from config import guide, settings
from github import client
from notes import share


class Options:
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
            root = folder and client.run("git", "-C", folder, "rev-parse", "--show-toplevel").strip()
            name = root and client.identify(Path(root))[0]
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
            self.emit_answers(client.bare_clone(repo, self.cache), repo["name"], int(args["open_number"]), emit)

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

    def add_repo(self, config, name) -> str:
        if not settings.REPO.fullmatch(name):
            raise ValueError("Type it as OWNER/NAME")
        found, _ = client.lookup(name)
        if not settings.entry(config, found):
            config.setdefault("repos", []).append({"name": found})
            self.keep_path(config, found)
        return found

    def start_sharing(self, config, name):
        if client.lookup(name)[1] == "PUBLIC":
            raise ValueError(f"{name} is public, so anyone could read the notes. To share them anyway, run: breview init --public")
        repo = settings.resolve(config, settings.entry(config, name))
        if not repo["save_notes"]:
            raise ValueError("Turn on Save notes and answers first")
        share.start(repo, client.bare_clone(repo, self.cache))
