"""Every connection with the state of its steps, one event each, because some take seconds."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import hosts
from hosts import remotes, steps


class Connections:
    def connections(self, _args, emit):
        repos = list(self.repos.values())

        def look(origin):
            mine = [r for r in repos if hosts.get(r) is origin]
            repo = next((r for r in mine if r.get("path")), mine[0] if mine else None)
            found = remote_of(repo, origin)
            listed = steps.listing(origin, repo, found)
            left = next((s for s in listed if s["state"] != "done"), None)
            return {"type": "connection", "id": origin.connection.id, "name": origin.name, **asdict(origin.connection), "repos": [r["name"] for r in mine],
                    "state": left["state"] if left else "done", "steps": listed}

        with ThreadPoolExecutor(8) as pool:
            for event in pool.map(look, list(hosts.CONNECTIONS.values())):
                emit(event)


def remote_of(repo, origin):
    """The remote through which the folder of a repository reaches this connection."""
    try:
        there = remotes.of(Path(repo["path"]).expanduser()) if repo and repo.get("path") else []
    except (RuntimeError, OSError):
        return None
    return next((r for r in there if r.server in (origin.connection.server, origin.connection.ssh) and r.path.lower() == origin.path(repo).lower()), None)
