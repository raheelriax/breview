"""What BReview needs from the computer it runs on, and what an adapter supplies for it. A feature is off until the adapter turns it on."""
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Features:
    copy: bool = False
    links: bool = False
    pictures: bool = False
    secrets: bool = False
    pick: bool = False
    reveal: bool = False
    notify: bool = False


NEEDS = {"copy": ("copy",), "links": ("open",), "pictures": ("square",), "secrets": ("secret", "keep_secret", "forget_secret"),
         "pick": ("pick",), "reveal": ("reveal",), "notify": ("notify", "dismiss")}


class Platform(ABC):
    """One operating system. The window asks an adapter for pick, reveal and notify only where it cannot do them itself.
    An adapter translates and never decides: what may be copied or opened is checked before it is asked."""
    name: str
    features = Features()
    hints: dict[str, str] = {}
    vault = ""
    files = ""
    images = "PNG or JPEG"
    installs: dict[str, str] = {}
    unlock = "ssh-add"
    how_to_install = "Run this in a terminal."

    @abstractmethod
    @contextmanager
    def alone(self, file):
        """Keeps other copies of BReview out while an open file is held."""

    def copy(self, text: str):
        raise NotImplementedError

    def open(self, link: str):
        """Opens an https link, or a page that an adapter's own setup step names."""
        raise NotImplementedError

    def square(self, data: bytes, side: int) -> bytes:
        """The centre square of an image as a BMP of side x side. Raises ValueError, OSError or SubprocessError when it cannot be read."""
        raise NotImplementedError

    def secret(self, name: str) -> str:
        """What was kept under a name, or nothing. Raises RuntimeError when the vault is locked."""
        raise NotImplementedError

    def keep_secret(self, name: str, text: str):
        """Never puts the text on a command line, where other programs can see it."""
        raise NotImplementedError

    def forget_secret(self, name: str):
        raise NotImplementedError

    def pick(self, image: bool, many: bool) -> list[str]:
        """Has the person choose a picture, or folders. Waits for it, and gives nothing when they cancel."""
        raise NotImplementedError

    def reveal(self, folder: Path):
        raise NotImplementedError

    def notify(self, name: str, title: str, body: str, target: str) -> bool:
        """Shows a notification in place of the one with the same name. Waits until it is gone, and says whether it was clicked.
        The target is the pull request to start with when BReview has quit by then."""
        raise NotImplementedError

    def dismiss(self, name: str):
        raise NotImplementedError

    def still(self) -> bool:
        """Whether the person asked for less motion."""
        return False

    def first_weekday(self) -> int:
        """The day a week starts on, with Monday as 0."""
        return 0

    def require(self, feature: str, doing: str):
        if not getattr(self.features, feature):
            hint = self.hints.get(feature)
            raise ValueError(f"BReview cannot {doing} on {self.name}{f'. {hint}' if hint else ' yet'}")


def mismatches(one: Platform) -> list[str]:
    """Features that are on without their methods. A method may be there while its feature is off, when this computer lacks the tool for it."""
    return [f"{one.name}: {feature} is on, but {method} is missing" for feature, methods in NEEDS.items() for method in methods
            if getattr(one.features, feature) and getattr(type(one), method) is getattr(Platform, method)]
