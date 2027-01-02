"""What the service does on the desktop where the window cannot: choosing files, showing folders and notifications."""
import threading
from pathlib import Path

import platforms
from api.repos import ASKED


def target(name: str) -> str:
    """The pull request that a notification is about, as run.sh takes it."""
    _, _, place = name.partition("|")
    asked = place.replace("|", "#")
    return asked if ASKED.fullmatch(asked) and not asked.endswith("#0") else ""


class Desk:
    def __init__(self):
        self.picking = threading.Lock()

    def desk(self, args, emit):
        {"pick": self.pick, "reveal": self.reveal, "notify": self.notify, "dismiss": self.dismiss}[args["action"]](args, emit)

    def pick(self, args, emit):
        """One dialog at a time. A second click while it is open does nothing."""
        platforms.here().require("pick", "choose files")
        if not self.picking.acquire(blocking=False):
            return
        try:
            paths = platforms.here().pick(bool(args["image"]), bool(args["many"]))
        finally:
            self.picking.release()
        emit({"type": "picked", "why": args["id"], "image": bool(args["image"]), "paths": paths})

    def reveal(self, args, emit):
        platforms.here().require("reveal", "show folders")
        folder = Path(args["path"])
        if not folder.is_absolute() or not folder.is_dir():
            raise ValueError("The folder is not there any more")
        platforms.here().reveal(folder)

    def notify(self, args, emit):
        """Stays open for as long as the notification does, to tell when it is clicked."""
        platforms.here().require("notify", "show notifications")
        if platforms.here().notify(args["id"], args["title"], args["body"], target(args["id"])):
            emit({"type": "clicked", "id": args["id"]})

    def dismiss(self, args, emit):
        if platforms.here().features.notify:
            platforms.here().dismiss(args["id"])
