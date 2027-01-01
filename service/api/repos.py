"""The repositories in the app and the config file they come from. Every part shares this one object."""
import re, subprocess, threading
from collections.abc import Mapping
from pathlib import Path

import localgit
from config import settings
from hosts import connect, get, identify, keep

ASKED = re.compile(rf"({settings.REPO.pattern})#\d+")


class Repos(Mapping):
    """Read it like a dict of name and settings. A change replaces the whole dict, so a loop that is running keeps the old one."""
    def __init__(self, config: Path, folder: str = "", asked: str = ""):
        self.config, self.folder, self.changing, self.visiting = config, folder, threading.Lock(), []
        if named := ASKED.fullmatch(asked):
            self.visiting.append({"name": named[1]})
        self.load()

    def __getitem__(self, name):
        return self.known[name]

    def __iter__(self):
        return iter(self.known)

    def __len__(self):
        return len(self.known)

    def items(self):
        return self.known.items()

    def values(self):
        return self.known.values()

    def load(self):
        """Repositories from the config file, and those opened only for this session."""
        config = settings.read(self.config)
        connect(config)
        listed = config.get("repos", [])
        extra = [v for v in self.visiting if not settings.entry(config, v["name"])]
        self.known = {r["name"]: settings.resolve(config, r) for r in [*listed, *extra]}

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
        if asked or found.name.lower() not in (r.lower() for r in self.known):
            if not asked:
                self.visiting.append(asked := {"name": found.name, "path": root})
            asked["connection"] = found.origin.connection.id
            self.load()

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

    def forget_visit(self, name):
        self.visiting = [v for v in self.visiting if v["name"] != name]
