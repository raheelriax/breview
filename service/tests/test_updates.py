"""Checking for a new version and installing it, with a made-up Homebrew."""
import plistlib, tempfile, threading
from contextlib import contextmanager
from pathlib import Path

from api.updates import Updates
from config import settings, updates

BREW = """#!/bin/bash
echo "$1 cleanup=$HOMEBREW_NO_INSTALL_CLEANUP" >> "{home}/asked"
if [ "$1" = upgrade ]; then {does}; fi
"""


def keg(home: Path, version: str) -> Path:
    place = home / "Cellar/breview" / version / "libexec"
    (place / "assets").mkdir(parents=True)
    (place / "assets/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version.split("_")[0]}))
    return place


def link(home: Path, version: str):
    (home / "opt").mkdir(exist_ok=True)
    (home / "opt/breview").unlink(missing_ok=True)
    (home / "opt/breview").symlink_to(f"../Cellar/breview/{version}")


@contextmanager
def copy(latest, does="true", auto=None, brewed=True, linked="1.0.0"):
    """An app that runs version 1.0.0, while the newest release is another."""
    real = updates.latest, updates.HERE, updates.running, updates.prefix, updates.installed, updates.install
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder).resolve()
        here = keg(home, "1.0.0")
        keg(home, "2.0.0")
        link(home, linked)
        if not brewed:
            here = here.rename(home / "clone")
        (home / "bin").mkdir()
        (home / "bin/brew").write_text(BREW.format(home=home, does=does.format(home=home)))
        (home / "bin/brew").chmod(0o755)
        app = Updates()
        app.config, app.cache, app.updating = home / "config.json", home, threading.Lock()
        if auto is not None:
            settings.save({"defaults": {"auto_update": auto}}, app.config)

        def release():
            if latest is None:
                raise OSError("offline")
            return latest

        updates.latest = release
        updates.running = lambda at=here: real[2](at)
        updates.prefix = lambda at=here: real[3](at)
        updates.installed = lambda at=here: real[4](at)
        updates.install = lambda log, at=here: real[5](log, at)

        def ask(action="check"):
            seen = []
            app.update({"action": action, "version": ""}, seen.append)
            asked = home / "asked"
            return [e["state"] for e in seen], seen[-1], asked.read_text().split("\n")[:-1] if asked.exists() else []

        try:
            yield ask
        finally:
            updates.latest, updates.HERE, updates.running, updates.prefix, updates.installed, updates.install = real


LINK = 'ln -sfn ../Cellar/breview/2.0.0 "{home}/opt/breview"'
BOTH = ["update cleanup=1", "upgrade cleanup=1"]

with copy("1.0.0") as ask:
    states, last, asked = ask()
    assert states == ["current"] and last["version"] == "1.0.0" and not asked
with copy("2.0.0", LINK) as ask:
    states, last, asked = ask()
    assert states == ["installing", "ready"] and last["latest"] == "2.0.0" and asked == BOTH, "on by default"
    states, _, asked = ask()
    assert states == ["ready"] and asked == BOTH, "a version that waits for a restart is not installed twice"
with copy("2.0.0", LINK, auto=False) as ask:
    states, last, asked = ask()
    assert states == ["available"] and last["latest"] == "2.0.0" and not asked, "nothing is installed when off"
    assert ask("install")[0] == ["installing", "ready"]
with copy("3.0.0", "true", linked="2.0.0") as ask:
    assert ask()[0] == ["installing", "ready"], "a version newer than the waiting one is installed too"
with copy("2.0.0", 'echo "Error: no space left"; echo "see the log"; exit 1') as ask:
    states, last, _ = ask()
    assert states == ["installing", "failed"] and last["text"] == "no space left"
with copy("2.0.0") as ask:
    assert ask()[1]["state"] == "failed", "released, but not in the tap yet"
with copy("2.0.0", brewed=False) as ask:
    for action in ("check", "install"):
        states, _, asked = ask(action)
        assert states == ["source"] and not asked, "a copy built from source is left alone"
with copy(None) as ask:
    assert ask()[0] == ["offline"]
with copy(None, linked="2.0.0") as ask:
    assert ask()[0] == ["ready"]

assert updates.number("v0.10.0") > updates.number("0.9.1") and updates.number("1.0.0_1") == updates.number("1.0.0")
for wrong in ("releases", "1", "1.0/../x", ""):
    try:
        updates.number(wrong)
        raise SystemExit(f"accepted {wrong!r}")
    except ValueError:
        pass
assert updates.reason("") == "Homebrew failed" and updates.reason("a\nlast\n") == "last"
assert updates.running(), "this copy knows its own version"
assert "auto_update" not in [i["key"] for i in settings.listing({"repos": []}, {"name": "o/r"})], "only for the whole app"
