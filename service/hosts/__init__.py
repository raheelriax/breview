"""Picks the right provider for a repository. Today there is only GitHub; a second host (such as Azure DevOps)
plugs in by adding a module here with the same functions and registering it in HOSTS."""
from hosts import github

HOSTS = {"github": github}


def get(repo: dict):
    return HOSTS[repo.get("host", "github")]
