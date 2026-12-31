"""breview init: optional. Adds the repository in the current folder and shares its notes. The settings screen can do the same."""
import sys
from pathlib import Path

import localgit
from config import settings
from hosts import get, identify, keep
from notes import share


def add(config: dict, name: str, path: str) -> dict:
    """The repository's entry, switched to sharing. Other settings are left alone."""
    entry = settings.entry(config, name)
    if entry is None:
        entry = {"name": name, "path": path}
        config.setdefault("repos", []).append(entry)
    entry["share"] = True
    return entry


def init(here: Path, public: bool, config_path: Path = settings.CONFIG, cache: Path = settings.CACHE) -> str:
    try:
        root = localgit.run("git", "-C", here, "rev-parse", "--show-toplevel").strip()
    except RuntimeError:
        raise ValueError("Run this inside a git repository") from None
    found = identify(Path(root))
    name = found.name
    if found.public and not public:
        raise ValueError(f"{name} is public, so anyone could read the shared notes. To share them anyway: breview init --public")
    config = settings.read(config_path)
    entry = add(config, name, root)
    keep(config, entry, found.origin)
    get(entry).require("shared_notes", "team notes")
    print(f"Setting up {name}. The first time can take a few minutes", flush=True)
    created = share.start(entry, get(entry).bare_clone(entry, cache))
    settings.save(config, config_path)
    return (f"{'Started' if created else 'Joined'} shared notes for {name}. From now on they are fetched when you open a pull request "
            "and shared after each review.\nIf the app is open, restart it.")


def main(folder: str, *options: str):
    if set(options) - {"--public"}:
        sys.exit("Usage: breview init [--public]")
    try:
        print(init(Path(folder), "--public" in options))
    except (ValueError, RuntimeError, OSError) as error:
        sys.exit(f"Not set up: {error}")
