"""Checking for a new version and installing it, with a made-up Homebrew."""
import plistlib, subprocess, tarfile, tempfile, urllib.error
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from api.updates import Updates
from config import settings, updates
from notes.store import Store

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
def copy(latest, does="true", auto=None, brewed=True, linked="1.0.0", latest_error=OSError("offline")):
    """An app that runs version 1.0.0, while the newest release is another."""
    real = updates.latest, updates.HERE, updates.running, updates.prefix, updates.installed, updates.install, updates.installable, updates.unfinished, updates.reason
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
        app = Updates(Store(home / "s.sqlite"), home, home / "config.json")
        if auto is not None:
            settings.save({"defaults": {"auto_update": auto}}, app.config)

        def release():
            if latest is None:
                raise latest_error
            return latest

        updates.latest = release
        updates.running = lambda at=here: real[2](at)
        updates.prefix = lambda at=here: real[3](at)
        updates.installed = lambda at=here: real[4](at)
        updates.install = lambda log, version, at=here: real[5](log, version, at)
        updates.installable = lambda at=here: real[6](at)
        updates.unfinished = lambda at=here: real[7](at)
        updates.reason = lambda error, at=here: real[8](error, at)

        def ask(action="check"):
            seen = []
            app.update({"action": action, "version": ""}, seen.append)
            asked = home / "asked"
            told, *seen = seen
            assert told == {"type": "version", "version": "1.0.0", "source": not brewed, "hidden": ""}, told
            return [e["state"] for e in seen], seen[-1], asked.read_text().split("\n")[:-1] if asked.exists() else []

        try:
            yield ask
        finally:
            updates.latest, updates.HERE, updates.running, updates.prefix, updates.installed, updates.install, updates.installable, updates.unfinished, updates.reason = real


LINK = 'ln -sfn ../Cellar/breview/2.0.0 "{home}/opt/breview"'
BOTH = ["update cleanup=1", "upgrade cleanup=1"]

with copy("1.0.0") as ask:
    states, last, asked = ask()
    assert states == ["current"] and last["latest"] == "1.0.0" and not asked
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
    assert states == ["installing", "failed"] and last["text"] == "There is not enough disk space."
with copy("2.0.0") as ask:
    states, last, _ = ask()
    assert states[-1] == "failed" and last["text"] == "Homebrew could not finish.", "released, but not in the tap yet"
with copy("2.0.0", brewed=False) as ask:
    for action in ("check", "install"):
        states, _, asked = ask(action)
        assert states == ["available"] and not asked, "a copy built from source is left alone"
with copy(None) as ask:
    assert ask()[0] == ["offline"]
with copy(None, latest_error=updates.Unanswered()) as ask:
    assert ask()[0] == ["unanswered"]
with copy(None, linked="2.0.0") as ask:
    assert ask()[0] == ["ready"]
with copy("3.0.0", linked="2.0.0", auto=False) as ask:
    states, last, asked = ask()
    assert states == ["ready"] and last["latest"] == "2.0.0" and not asked, "when off, the waiting version stays on offer"
with copy("3.0.0", "exit 1", linked="2.0.0") as ask:
    assert ask()[0] == ["installing", "ready"], "a failed newer version does not hide the one that waits"

with tempfile.TemporaryDirectory() as folder:
    origin, mine, log = Path(folder) / "origin", Path(folder) / "mine", Path(folder) / "log"

    def git(place, *args):
        return subprocess.run(["git", "-C", place, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True, text=True).stdout.strip()

    def release(version):
        (origin / "assets/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version}))
        git(origin, "add", "-A")
        git(origin, "commit", "-qm", version)
        git(origin, "tag", f"v{version}")

    (origin / "assets").mkdir(parents=True)
    git(origin, "init", "-q", "-b", "main")
    release("1.0.0")
    git(Path(folder), "clone", "-q", origin, mine)
    release("1.10.0")
    git(mine, "fetch", "-q", "--tags")
    git(mine, "update-ref", f"refs/tags/{updates.FETCHED}", "v1.10.0")
    assert updates.installed(mine) == "1.0.0", "a tag can come from a fork, so it is not an update"
    with patch.object(updates, "CLONE", str(origin)):
        assert updates.installable(mine) and updates.installed(mine) == "1.0.0"
        updates.install(log, "1.10.0", mine)
        assert updates.installed(mine) == "1.10.0" and updates.running(mine) == "1.0.0", "the running version keeps its files"
        try:
            updates.install(log, "9.9.9", mine)
            raise AssertionError("there is no such release")
        except RuntimeError as error:
            assert updates.reason(error, mine) == "Git could not finish."
    (mine / "assets/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": "1.0.0", "mine": True}))
    assert not updates.installable(mine) and updates.installed(mine) == "1.0.0", "changed files are left alone"
    git(mine, "checkout", "-q", ".")
    git(mine, "checkout", "-qb", "work")
    assert not updates.installable(mine), "another branch is left alone"

with tempfile.TemporaryDirectory() as folder:
    app, seen = Updates(Store(Path(folder) / "s.sqlite"), Path(folder), Path(folder) / "config.json"), []
    app.update({"action": "hide", "version": "2.0.0"}, seen.append)
    assert app.store.pref("hidden_version", "") == "2.0.0" and not seen
    app.keep({"action": "keep", "text": "{}"}, seen.append)
    app.keep({"action": "take", "text": ""}, seen.append)
    app.keep({"action": "take", "text": ""}, seen.append)
    assert seen == [{"type": "stored"}, {"type": "kept", "text": "{}"}], "what was open comes back once"

with tempfile.TemporaryDirectory() as folder:
    site, here = Path(folder) / "site", Path(folder) / "mine"

    def packed(version, inside, kind="linux-x86_64"):
        """Publishes an archive for a version, which may hold another one."""
        fresh = Path(folder) / f"breview-{version}"
        (fresh / "assets").mkdir(parents=True)
        (fresh / "assets/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": inside}))
        (fresh / "package").write_text(f"{kind}\n")
        place = site / f"download/v{version}"
        place.mkdir(parents=True)
        with tarfile.open(place / f"breview-{version}-{kind}.tar.gz", "w:gz") as tar:
            tar.add(fresh, fresh.name)
        return fresh

    packed("1.0.0", "1.0.0").rename(here)
    packed("2.0.0", "2.0.0")
    packed("3.0.0", "2.5.0")
    (site / "download/v4.0.0").mkdir()
    (site / "download/v4.0.0/breview-4.0.0-linux-x86_64.tar.gz").write_bytes(b"cut off")
    with patch.object(updates, "RELEASES", site.as_uri()):
        assert updates.installable(here) and updates.installed(here) == "1.0.0"
        updates.install(Path(folder) / "log", "2.0.0", here)
        assert updates.installed(here) == "2.0.0" and updates.running(here) == "1.0.0", "the running version keeps its files"
        for wrong in ("3.0.0", "4.0.0"):
            try:
                updates.install(Path(folder) / "log", wrong, here)
                raise AssertionError(f"{wrong} is not a good archive")
            except (RuntimeError, tarfile.TarError) as error:
                assert updates.reason(error, here) == "The download could not finish."
    assert updates.installed(here) == "2.0.0" and sorted(p.name for p in here.iterdir()) == ["assets", "next", "package"], "a bad archive leaves nothing behind"
    assert "no package" in updates.reason(urllib.error.HTTPError("", 404, "Not Found", {}, None), here)

assert updates.number("v0.10.0") > updates.number("0.9.1") and updates.number("1.0.0_1") == updates.number("1.0.0")
for wrong in ("releases", "1", "1.0/../x", ""):
    try:
        updates.number(wrong)
        raise SystemExit(f"accepted {wrong!r}")
    except ValueError:
        pass
for said, cause in (("Error: No space left on device", "disk space"), ("Error: A `brew upgrade` process has already locked /x", "busy"), ("Permission denied @ dir", "permission"),
                    ("curl: (6) Could not resolve host", "connection"), ("Error: something new", "could not finish"), ("", "could not finish")):
    assert cause in updates.reason(RuntimeError(said)), (said, cause)
assert "not found" in updates.reason(FileNotFoundError("brew"))
assert updates.running(), "this copy knows its own version"
assert "auto_update" not in [i["key"] for i in settings.listing({"repos": []}, {"name": "o/r"})], "only for the whole app"
