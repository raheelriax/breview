"""breview init: optional. Adds the repository in the current folder and shares its notes. The settings screen can do the same."""
import sys
from pathlib import Path

import github, settings, share

CACHE = Path("~/.cache/breview").expanduser()


def add(config: dict, name: str, path: str) -> dict:
    """The repository's entry, switched to sharing. Other settings are left alone."""
    entry = settings.entry(config, name)
    if entry is None:
        entry = {"name": name, "path": path}
        config.setdefault("repos", []).append(entry)
    entry["share"] = True
    return entry


def init(here: Path, public: bool, config_path: Path = settings.CONFIG, cache: Path = CACHE) -> str:
    try:
        root = github.run("git", "-C", here, "rev-parse", "--show-toplevel").strip()
    except RuntimeError:
        raise ValueError("Run this inside a git repository") from None
    name, visibility = github.identify(Path(root))
    if visibility == "PUBLIC" and not public:
        raise ValueError(f"{name} is public, so anyone could read the shared notes. To share them anyway: breview init --public")
    config = settings.read(config_path)
    entry = add(config, name, root)
    print(f"Setting up {name}. The first time can take a few minutes", flush=True)
    created = share.start(entry, github.bare_clone(entry, cache))
    settings.save(config, config_path)
    return (f"{'Started' if created else 'Joined'} shared notes for {name}. From now on they are fetched when you open a pull request "
            "and shared after each review.\nIf the app is open, restart it.")


if __name__ == "__main__":
    extra = [a for a in sys.argv[2:] if a != "--public"]
    if extra:
        sys.exit("Usage: breview init [--public]")
    try:
        print(init(Path(sys.argv[1]), "--public" in sys.argv[2:]))
    except (ValueError, RuntimeError, OSError) as error:
        sys.exit(f"Not set up: {error}")
