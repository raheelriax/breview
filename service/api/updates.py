"""Checking for a new version of BReview, installing it, and what is open while the app restarts."""
import subprocess, tarfile, threading
from pathlib import Path

from config import settings, updates
from notes.store import Store

KEPT, HIDDEN = "kept", "hidden_version"


class Updates:
    def __init__(self, store: Store, cache: Path, config: Path):
        self.store, self.cache, self.config, self.updating = store, cache, config, threading.Lock()

    def update(self, args, emit):
        """Says which version there is. Installs it when asked to, or on its own when the setting is on."""
        if args["action"] == "hide":
            self.store.set_pref(HIDDEN, str(args["version"]))
            return
        emit({"type": "version", "version": updates.running(), "source": not updates.installable(), "hidden": self.store.pref(HIDDEN, "")})
        with self.updating:
            emit(self.update_event(args["action"] == "install", emit))

    def update_event(self, asked: bool, emit) -> dict:
        now, waiting = updates.running(), updates.installed()

        def event(state, latest="", text=""):
            return {"type": "update", "state": state, "latest": latest or now, "text": text}

        ready = event("ready", waiting) if newer(waiting, now) else None
        try:
            latest = updates.latest()
        except updates.Unanswered:
            return ready or event("unanswered")
        except OSError:
            return ready or event("offline")
        if not newer(latest, waiting):
            return ready or event("current")
        if not updates.installable():
            return event("available", latest)
        if not asked and not settings.resolve(settings.read(self.config), {"name": "all repositories"})["auto_update"]:
            return ready or event("available", latest)
        emit(event("installing", latest))
        try:
            updates.install(self.cache / "update.log", latest)
        except (RuntimeError, OSError, EOFError, subprocess.SubprocessError, tarfile.TarError) as error:
            return ready or event("failed", latest, updates.reason(error))
        waiting = updates.installed()
        return event("ready", waiting) if newer(waiting, now) else event("failed", latest, updates.unfinished())

    def keep(self, args, emit):
        """Holds what is open while the app restarts. It is handed out once, so a later start does not bring it back."""
        if args["action"] == "keep":
            self.store.set_pref(KEPT, str(args["text"]))
            emit({"type": "stored"})
            return
        if text := self.store.pref(KEPT, ""):
            self.store.set_pref(KEPT, "")
            emit({"type": "kept", "text": text})


def newer(one: str, other: str) -> bool:
    return updates.number(one) > updates.number(other)
