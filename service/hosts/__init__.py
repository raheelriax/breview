"""Picks the right provider for a repository. Today there is only GitHub; a second host (such as Azure DevOps)
plugs in by adding a module here with the same functions and registering it in HOSTS."""
from enum import StrEnum

from hosts import github


class Host(StrEnum):
    GITHUB = "github"


HOSTS = {Host.GITHUB: github}


def get(repo: dict):
    return HOSTS[repo.get("host", Host.GITHUB)]


def grouped(repos: list[dict]) -> list[tuple]:
    """Repos split by host, each paired with its module - never assume one repo's host speaks for the rest."""
    groups: dict = {}
    for repo in repos:
        groups.setdefault(repo.get("host", Host.GITHUB), []).append(repo)
    return [(get(group[0]), group) for group in groups.values()]
