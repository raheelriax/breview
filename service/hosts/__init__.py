"""The origins BReview is connected to. A new one is an adapter in this folder and one line in CONNECTIONS."""
from dataclasses import asdict
from pathlib import Path

from hosts.contract import Origin, mismatches
from hosts.github import GitHub

FIRST = "github.com"
CONNECTIONS: dict[str, Origin] = {FIRST: GitHub()}

for _origin in CONNECTIONS.values():
    if _wrong := mismatches(_origin):
        raise TypeError("; ".join(_wrong))


def get(repo: dict) -> Origin:
    return CONNECTIONS[repo.get("connection", FIRST)]


def having(feature: str) -> list[Origin]:
    return [origin for origin in CONNECTIONS.values() if getattr(origin.features, feature)]


def grouped(repos: list[dict]) -> list[tuple[Origin, list[dict]]]:
    """The repositories of each connection, because one call can only ask one of them."""
    groups: dict[str, list[dict]] = {}
    for repo in repos:
        groups.setdefault(repo.get("connection", FIRST), []).append(repo)
    return [(CONNECTIONS[key], group) for key, group in groups.items()]


def described(repos: list[dict]) -> dict:
    """What the app needs to show only what each repository's origin supports."""
    return {"type": "origins", "origins": [{"id": key, "name": origin.name, "features": asdict(origin.features),
                                            "repos": [r["name"] for r in repos if r.get("connection", FIRST) == key]} for key, origin in CONNECTIONS.items()]}


def identify(folder: Path) -> tuple[str, bool]:
    """The repository in a folder, from the first connection that knows it."""
    failed = RuntimeError("No connection knows this repository")
    for origin in CONNECTIONS.values():
        try:
            return origin.identify(folder)
        except RuntimeError as error:
            failed = error
    raise failed


def parse_link(link: str) -> tuple[str, int] | None:
    return next((found for origin in CONNECTIONS.values() if (found := origin.parse_link(link))), None)
