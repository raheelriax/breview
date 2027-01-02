"""The computer BReview runs on. A new system is an adapter in this folder and one branch in find()."""
import os, sys
from dataclasses import asdict
from functools import cache

from platforms.contract import Platform, mismatches


def find(system: str) -> Platform:
    """Imports only the adapter it needs, because the others use modules that are not on every system."""
    if system == "darwin":
        from platforms.macos import MacOS
        return MacOS()
    if system == "win32":
        from platforms.windows import Windows
        return Windows()
    if system.startswith("linux"):
        from platforms.linux import Linux
        return Linux(os.environ)
    raise ValueError(f"BReview does not run on {system}")


@cache
def here() -> Platform:
    found = find(sys.platform)
    if wrong := mismatches(found):
        raise TypeError("; ".join(wrong))
    return found


def described() -> dict:
    """What the app needs to show only what this computer can do."""
    return {"type": "platform", "name": here().name, "vault": here().vault, "files": here().files, "features": asdict(here().features)}
