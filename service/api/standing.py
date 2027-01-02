"""Shows the status of pull requests, and opens their checks in the browser."""
import json, subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from urllib.parse import urlparse

import platforms
from api.repos import Repos
from hosts import get

NOTHING = {"checks": "", "checks_text": "", "conflict": False}


class Standing:
    def __init__(self, repos: Repos):
        self.repos, self.known = repos, {}

    def of(self, repo: str, number: int) -> dict:
        return self.known.get((repo, number), NOTHING)

    def refresh(self):
        """Keeps what was known of a repository that cannot be asked now."""
        def load(name, repo):
            try:
                if get(repo).features.status:
                    self.known.update({(name, number): asdict(seen) for number, seen in get(repo).statuses(repo).items()})
            except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                pass
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda item: load(*item), self.repos.items()))

    def status(self, args, emit):
        name, number = args["repo"], int(args["number"])
        if args["action"] == "open":
            if urlparse(args["url"]).scheme != "https":
                raise ValueError("Only https links can be opened")
            platforms.here().require("links", "open links")
            platforms.here().open(args["url"])
            return
        host = get(self.repos[name])
        if not host.features.status:
            return
        try:
            found, seen = host.status(self.repos[name], number)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            emit({"type": "status_failed", "repo": name, "number": number, "text": reason(error, host.name)})
            return
        self.known[name, number] = asdict(seen)
        emit({"type": "standing", "repo": name, "number": number, **asdict(found), "seen": self.known[name, number]})


def reason(error: Exception, name: str) -> str:
    if isinstance(error, (subprocess.TimeoutExpired, KeyError, TypeError, json.JSONDecodeError)):
        return f"{name} did not answer, so the result is not known."
    return f"{name} said: {str(error)[:200]}"
