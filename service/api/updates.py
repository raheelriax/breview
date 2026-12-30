"""Checking for a new version of BReview, and installing it."""
import subprocess
from datetime import datetime

from config import settings, updates


class Updates:
    def update(self, args, emit):
        """Says which version there is. Installs it when asked to, or on its own when the setting is on."""
        action = args["action"]
        if action == "notes":
            version = ".".join(map(str, updates.number(args["version"])))
            subprocess.run(["open", f"{updates.RELEASES}/tag/v{version}"], check=True, timeout=5)
            return
        with self.updating:
            emit(self.update_event(action == "install", emit))

    def update_event(self, asked: bool, emit) -> dict:
        now = updates.running()

        def event(state, latest="", text=""):
            return {"type": "update", "state": state, "version": now, "latest": latest or now, "text": text, "checked": f"{datetime.now():%H:%M}"}

        try:
            latest = updates.latest()
        except (OSError, ValueError):
            waiting = updates.installed()
            return event("ready", waiting) if newer(waiting, now) else event("offline")
        if newer(waiting := updates.installed(), now) and not newer(latest, waiting):
            return event("ready", waiting)
        if not newer(latest, now):
            return event("current")
        if not updates.prefix():
            return event("source", latest)
        if not asked and not settings.resolve(settings.read(self.config), {"name": "all repositories"})["auto_update"]:
            return event("available", latest)
        emit(event("installing", latest))
        try:
            updates.install(self.cache / "update.log")
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            return event("failed", latest, str(error))
        waiting = updates.installed()
        return event("ready", waiting) if newer(waiting, now) else event("failed", latest, "Homebrew does not have this version yet. Try again in a few minutes.")


def newer(one: str, other: str) -> bool:
    return updates.number(one) > updates.number(other)
