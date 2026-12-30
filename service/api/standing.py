"""Shows the status of pull requests, and opens their checks in the browser."""
import json, subprocess
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from github import status

NOTHING = {"checks": "", "checks_text": "", "conflict": False}


class Standing:
    def standing(self, repo: str, number: int) -> dict:
        return self.standings.get((repo, number), NOTHING)

    def refresh_standings(self):
        """Keeps what was known of a repository that cannot be asked now."""
        def load(name, repo):
            try:
                self.standings.update({(name, number): seen for number, seen in status.many(repo).items()})
            except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                pass
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda item: load(*item), self.repos.items()))

    def status(self, args, emit):
        name, number = args["repo"], int(args["number"])
        if args["action"] == "open":
            if urlparse(args["url"]).scheme != "https":
                raise ValueError("Only https links can be opened")
            subprocess.run(["open", args["url"]], check=True, timeout=10)
            return
        try:
            found, seen = status.one(self.repos[name], number)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            emit({"type": "status_failed", "repo": name, "number": number, "text": reason(error)})
            return
        self.standings[name, number] = seen
        emit({"type": "standing", "repo": name, "number": number, **found, "seen": seen})


def reason(error: Exception) -> str:
    if isinstance(error, (subprocess.TimeoutExpired, KeyError, TypeError, json.JSONDecodeError)):
        return "GitHub did not answer, so the result is not known."
    return f"GitHub said: {str(error)[:200]}"
