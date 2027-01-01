"""The origins BReview is connected to. A new service is an adapter in this folder and one line in SERVICES."""
import threading, time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from hosts import remotes
from hosts.bitbucket import Bitbucket
from hosts.contract import Connection, Origin, Silent, mismatches
from hosts.github import GitHub
from hosts.gitlab import GitLab

FIRST = "github.com"
SERVICES: dict[str, type[Origin]] = {"github": GitHub, "gitlab": GitLab, "bitbucket": Bitbucket}
KNOWN = {FIRST: "github", "gitlab.com": "gitlab", "bitbucket.org": "bitbucket"}
TITLES = {"github": "GitHub Enterprise", "gitlab": "GitLab", "bitbucket": "Bitbucket", "datacenter": "Bitbucket Data Center", "other": "Something else"}
CONNECTIONS: dict[str, Origin] = {FIRST: GitHub()}
REMEMBERED = 20
SIGNED_IN: dict[tuple[type[Origin], str], tuple[float, list[str]]] = {}
ASKING = threading.Lock()
RUNS: dict[str, str] = {}

for _origin in CONNECTIONS.values():
    if _wrong := mismatches(_origin):
        raise TypeError("; ".join(_wrong))


class Missing(Origin):
    """Stands in for a connection that is not there, so that only its own repositories stop working."""

    def __init__(self, server: str):
        self.name, self.connection = server, Connection("", server)

    def lookup(self, path: str) -> tuple[str, bool]:
        raise RuntimeError(f"BReview has no connection to {self.name}")

    def clone_url(self, repo: dict) -> str:
        raise RuntimeError(f"BReview has no connection to {self.name}")


@dataclass(frozen=True)
class Found:
    """A repository that a connection could read."""
    name: str
    public: bool
    origin: Origin


def connect(config: dict):
    """Adds the connections of the config file to the first one, which is there without any setup."""
    for given in config.get("connections", []):
        try:
            connection = Connection(**given)
        except TypeError:
            raise ValueError("A connection in the config file needs a service and a server, and may have an account and ssh") from None
        if connection.service not in SERVICES or not remotes.SERVER.fullmatch(connection.server):
            raise ValueError(f"The connection to {connection.server or 'a server'} in the config file is not one that BReview knows")
        if connection.id not in CONNECTIONS or CONNECTIONS[connection.id].connection != connection:
            CONNECTIONS[connection.id] = SERVICES[connection.service](connection)


def get(repo: dict) -> Origin:
    """A repository without a connection uses the first one of its server."""
    if key := repo.get("connection"):
        return CONNECTIONS.get(key) or Missing(key)
    server = server_of(repo.get("name", ""))
    return next((o for o in CONNECTIONS.values() if o.connection.server == server), None) or Missing(server)


def server_of(name: str) -> str:
    """Only a server has a dot or a port in the first part of a repository's name."""
    first = name.split("/")[0]
    return first if remotes.SERVER.fullmatch(first) else FIRST


def full_name(server: str, path: str) -> str:
    return path if server == FIRST else f"{server}/{path}"


def short_name(name: str) -> str:
    """A repository's path on its own server."""
    return name.removeprefix(f"{server_of(name)}/")


def accounts(adapter: type[Origin], server: str) -> list[str]:
    """Remembered for a short time, because one action asks often and every answer takes a second."""
    with ASKING:
        when, names = SIGNED_IN.get((adapter, server), (0, []))
        if not when or time.monotonic() - when > REMEMBERED:
            names = adapter.accounts(server)
            SIGNED_IN[adapter, server] = time.monotonic(), names
        return names


def ask_accounts_again():
    SIGNED_IN.clear()
    for server in [server for server, service in RUNS.items() if not service]:
        RUNS.pop(server, None)


def service_of(server: str) -> str:
    """What runs on a server. Empty when BReview cannot tell."""
    if server in KNOWN:
        return KNOWN[server]
    mine = next((o.connection.service for o in CONNECTIONS.values() if server in (o.connection.server, o.connection.ssh)), "")
    return mine or next((service for service, adapter in SERVICES.items() if accounts(adapter, server)), "") or asked(server)


def asked(server: str) -> str:
    """Asks the server itself once, without a token."""
    if server not in RUNS:
        RUNS[server] = next((service for service, adapter in SERVICES.items() if adapter.runs_on(server)), "")
    return RUNS[server]


def title(service: str, server: str) -> str:
    return "GitHub" if service == "github" and server in KNOWN else TITLES[service]


def choices() -> list[dict]:
    """What can run on a server that BReview does not know. Bitbucket itself is only on its own address."""
    return [{"value": key, "label": label} for key, label in TITLES.items() if key != "bitbucket"]


def chosen(service: str) -> str:
    """What the reviewer chose for an unknown server. Older config files say bitbucket for Bitbucket Data Center."""
    return "datacenter" if service == "bitbucket" else service


def offered() -> list[dict]:
    """The services that a reviewer can connect without a repository. The others are found through a remote."""
    return [{"value": server, "label": title(service, server), "service": service} for server, service in KNOWN.items() if service in SERVICES]


def candidates(server: str):
    """The connections to a server, then the accounts that are signed in there without one. The later ones are only asked for when needed."""
    known = [o for o in CONNECTIONS.values() if server in (o.connection.server, o.connection.ssh)]
    yield from known
    for service, adapter in SERVICES.items():
        names = accounts(adapter, server)
        taken = {o.connection.account or names[0] for o in known if names}
        yield from (adapter(Connection(service, server, account)) for account in names if account not in taken)


def find(server: str, path: str) -> Found:
    """The repository through the first connection that can read it. A new account becomes a connection, but nothing is saved here."""
    failed = None
    for origin in candidates(server):
        try:
            real, public = origin.lookup(path)
        except RuntimeError as error:
            failed = failed or error
            continue
        CONNECTIONS.setdefault(origin.connection.id, origin)
        return Found(full_name(origin.connection.server, real), public, origin)
    raise failed or RuntimeError(f"BReview has no connection to {server}")


@dataclass(frozen=True)
class Reach:
    """What every account on a server said about one repository."""
    found: list[Found]
    asked: list[str]
    silent: bool


def signed_in(server: str) -> bool:
    return any(accounts(adapter, server) for adapter in SERVICES.values())


def account_of(origin: Origin) -> str:
    """An origin without an account of its own uses the active one, which comes first."""
    return origin.connection.account or next(iter(accounts(type(origin), origin.connection.server)), "")


def signed_accounts(server: str) -> list[tuple[Origin, str]]:
    signed = {account for adapter in SERVICES.values() for account in accounts(adapter, server)}
    return [(o, account) for o in candidates(server) if (account := account_of(o)) in signed]


def reach(server: str, path: str, connection: str = "") -> Reach:
    """Asks all accounts that are signed in on a server, or only the given connection. Nothing is saved."""
    origins = [(o, account) for o, account in signed_accounts(server) if connection in ("", o.connection.id)]

    def ask(origin):
        try:
            real, public = origin.lookup(path)
        except Silent:
            return Silent
        except RuntimeError:
            return None
        return Found(full_name(origin.connection.server, real), public, origin)

    with ThreadPoolExecutor(8) as pool:
        said = list(pool.map(lambda one: ask(one[0]), origins))
    return Reach([one for one in said if isinstance(one, Found)], [account for _, account in origins], Silent in said)


def identify(folder: Path) -> Found:
    """The repository in a folder, from the first of its remotes that can be read."""
    failed = RuntimeError("This folder has no remote on a server")
    for number, remote in enumerate(remotes.of(folder)):
        try:
            return find(remote.server, remote.path)
        except RuntimeError as error:
            failed = failed if number else error
    raise failed


def keep(config: dict, entry: dict, origin: Origin):
    """Saves which connection a repository uses. The first one is never written, so older config files stay as they are."""
    connection = origin.connection
    if connection.id == FIRST or "connection" in entry:
        return
    entry["connection"] = connection.id
    save_connection(config, connection)


def save_connection(config: dict, connection: Connection):
    saved = config.setdefault("connections", [])
    if connection.id != FIRST and connection.id not in [Connection(**one).id for one in saved]:
        saved.append({key: value for key, value in asdict(connection).items() if value})


def having(feature: str) -> list[Origin]:
    return [origin for origin in CONNECTIONS.values() if getattr(origin.features, feature)]


def grouped(repos: list[dict]) -> list[tuple[Origin, list[dict]]]:
    """The repositories of each connection, because one call can only ask one of them."""
    return [(origin, group) for origin in CONNECTIONS.values() if (group := [r for r in repos if get(r) is origin])]


def described(repos: list[dict]) -> dict:
    """What the app needs to show only what each repository's origin supports."""
    return {"type": "origins", "origins": [{"id": key, "name": origin.name, "server": origin.connection.server, "features": asdict(origin.features),
                                            "repos": [r["name"] for r in repos if get(r) is origin]} for key, origin in CONNECTIONS.items()]}


def signed_out(failed: dict[str, Exception], repos: dict) -> list[str]:
    """The connections that have to sign in again, from the repositories that could not be read."""
    return [key for key, origin in CONNECTIONS.items() if any(origin.signed_out(error) for name, error in failed.items() if get(repos[name]) is origin)]


def parse_link(link: str) -> tuple[str, int] | None:
    return next((found for origin in CONNECTIONS.values() if (found := origin.parse_link(link))), None)
