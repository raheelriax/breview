"""The connections with the state of their steps, one event each, because some take seconds."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path

import hosts, platforms
from api.repos import Repos
from config import settings
from hosts import Connection, Origin, remotes, steps

ALONE = "BReview can fetch this code, but SSH alone has no pull requests or comments."


class Connections:
    def __init__(self, repos: Repos):
        self.repos, self.steps_told = repos, {}

    def show(self, args, emit):
        action, key = args.get("action", "show"), args.get("id", "")
        if action in ("copy", "open", "public"):
            return use_step(self.steps_told[key][int(args["step"])], action)
        if action == "remove":
            return self.drop_connection(key, emit)
        if action == "sign_in":
            try:
                signed = self.take_token(args)
            except (RuntimeError, ValueError, OSError) as error:
                return emit({"type": "connection_signed", "id": "", "text": str(error)})
            key = ""
            emit({"type": "connection_signed", "id": signed, "text": ""})
            emit(hosts.described(list(self.repos.values())))
        if action == "use":
            self.take_account(args["server"], args["account"])
            key = ""
            emit(hosts.described(list(self.repos.values())))
        hosts.ask_accounts_again()
        looked = [self.connection_at(key, args)] if key else self.every_connection()
        if not key:
            emit({"type": "connections", "ids": [origin.connection.id for origin, _ in looked], "services": hosts.offered(), "ssh_home": ssh_home()})
        for origin, mine in looked:
            emit({**outline(origin, mine), "state": "checking", "text": "Checking…"})
        with ThreadPoolExecutor(8) as pool:
            for server in {o.connection.server for o, _ in looked if o.connection.service}:
                pool.submit(hosts.signed_in, server)
            for ended in as_completed([pool.submit(self.checked_connection, *one) for one in looked]):
                event = ended.result()
                self.steps_told[event["id"]] = event["steps"]
                emit(event)

    def every_connection(self) -> list[tuple[Origin, list[dict]]]:
        """The ones BReview has, then one for each server that it has no connection to."""
        repos, strangers = list(self.repos.values()), {}
        for repo in repos:
            if isinstance(origin := hosts.get(repo), hosts.Missing):
                strangers.setdefault(origin.connection.server, (repo, []))[1].append(repo)
        there = [(origin, [r for r in repos if hosts.get(r) is origin]) for origin in list(hosts.CONNECTIONS.values())]
        return [*there, *((stand_in(server, repo.get("service", "")), mine) for server, (repo, mine) in strangers.items())]

    def connection_at(self, key: str, args: dict) -> tuple[Origin, list[dict]]:
        found = next((one for one in self.every_connection() if one[0].connection.id == key), None)
        return found or (hosts.CONNECTIONS.get(key) or stand_in(key, args.get("service", "")), [])

    def checked_connection(self, origin: Origin, mine: list[dict]) -> dict:
        event = {**outline(origin, mine), "aliases": aliases(origin, mine)}
        repo = next((r for r in mine if r.get("path")), mine[0] if mine else None)
        found = remote_of(repo, origin)
        if not event["supported"]:
            return {**event, "state": "off", "text": "Not supported yet. BReview can fetch the code but not review it.",
                    "steps": [steps.ssh(found, folder_of(repo)), steps.step("Reviews are not possible yet", "off", ALONE)] if found else [steps.step("Reviews are not possible yet", "off", ALONE)]}
        listed, account = steps.listing(origin, repo, found), hosts.account_of(origin)
        told = summed_up(listed, account, bool(repo), origin.requests)
        if told["state"] == "done" and origin.connection.id not in hosts.CONNECTIONS:
            told, account = {"state": "todo", "text": f"Signed in as {account}. Use this account to see its {origin.requests}s."}, ""
        return {**event, "steps": listed, "account": account, "spare": spare(origin), "works": works(origin), **told}

    def take_account(self, server: str, account: str):
        """Makes a connection of an account that is already signed in. The service's own tool keeps its active account."""
        origin = next((o for o, name in hosts.signed_accounts(server) if name == account), None)
        if not origin:
            raise RuntimeError(f"{account} is not signed in to {server}")
        with self.repos.changing:
            config = settings.read(self.repos.config)
            hosts.CONNECTIONS.setdefault(origin.connection.id, origin)
            hosts.save_connection(config, origin.connection)
            settings.save(config, self.repos.config)
            self.repos.load()

    def take_token(self, args: dict) -> str:
        """For a service without a tool of its own. The connection starts with the first token, and a later one replaces it."""
        adapter = hosts.SERVICES.get(hosts.service_of(args["server"]))
        if not adapter:
            raise ValueError(f"BReview cannot sign in to {args['server']}")
        account = adapter.sign_in(args["server"], args)
        hosts.ask_accounts_again()
        self.take_account(args["server"], account)
        return f"{account}@{args['server']}"

    def drop_connection(self, key: str, emit):
        """The repositories stay, and so do their notes and pending comments. The service's own tool stays signed in."""
        with self.repos.changing:
            config = settings.read(self.repos.config)
            saved = config.get("connections", [])
            left = [one for one in saved if Connection(**one).id != key]
            if len(left) == len(saved):
                raise RuntimeError(f"There is no saved connection {key}")
            config["connections"] = left
            settings.save(config, self.repos.config)
            if gone := hosts.CONNECTIONS.pop(key, None):
                gone.sign_out()
            self.repos.load()
        emit(hosts.described(list(self.repos.values())))
        self.show({}, emit)


def stand_in(server: str, service: str) -> Origin:
    """A connection that is not there yet, or a server that BReview cannot review on."""
    host = server.rpartition("@")[2]
    known = hosts.KNOWN.get(host) or hosts.chosen(service) or hosts.service_of(host)
    if known in hosts.SERVICES:
        return hosts.SERVICES[known](Connection(known, host, server.rpartition("@")[0]))
    return hosts.Missing(server)


def outline(origin: Origin, mine: list[dict]) -> dict:
    connection = origin.connection
    service = connection.service or hosts.service_of(connection.server)
    supported = connection.service in hosts.SERVICES
    name = origin.name if supported else hosts.title(service, connection.server) if service else "Other server"
    return {"type": "connection", **asdict(connection), "service": service, "id": connection.id, "name": name, "supported": supported, "aliases": "",
            "repos": [{"name": r["name"], "path": steps.home_as_tilde(str(Path(r["path"]).expanduser())) if r.get("path") else ""} for r in mine],
            "removable": supported and connection.id != hosts.FIRST and connection.id in hosts.CONNECTIONS, "steps": [], "works": [], "spare": [], "kept": origin.kept}


def summed_up(listed: list[dict], account: str, tested: bool, requests: str) -> dict:
    """The one line under the name. A connection without repositories has nothing to test, which is not a step left."""
    left = next((s for s in listed if s["state"] != "done" and (tested or s is not listed[-1])), None)
    if not left:
        return {"state": "done", "text": f"Connected as {account}" if account else "Connected"}
    if left["state"] != "todo":
        return {"state": left["state"], "text": left["text"]}
    works = "SSH works. " if tested and listed[0]["state"] == "done" else ""
    return {"state": "todo", "text": f"{works}Sign in to see {requests}s and post reviews."}


def spare(origin: Origin) -> list[str]:
    """Accounts that are signed in on this server and have no connection yet."""
    taken = {hosts.account_of(o) for o in hosts.CONNECTIONS.values() if o.connection.server == origin.connection.server}
    return [name for name in hosts.accounts(type(origin), origin.connection.server) if name not in taken]


def works(origin: Origin) -> list[dict]:
    has = origin.features
    verdicts = " and ".join(name for name, there in (("Approve", has.approve), ("request changes", has.request_changes)) if there)
    rows = [("Comment on lines", has.pulls and "Yes"), ("Post a review", has.pulls and origin.posting), (verdicts[:1].upper() + verdicts[1:], verdicts and "Yes"), ("Checks", has.checks and "Checks")]
    return [{"label": label, "value": value} for label, value in rows if value]


def use_step(given: dict, action: str):
    """The app sends only the number of a step it was shown, so it cannot copy or open anything else."""
    if action in ("copy", "public"):
        text = given["command"] if action == "copy" else Path(given["key"]).read_text()
        platforms.here().require("copy", "copy")
        platforms.here().copy(text)
    elif given["link"]:
        platforms.here().require("links", "open links")
        platforms.here().open(given["link"])


def ssh_home() -> str:
    folder = Path.home() / ".ssh"
    return str(folder) if folder.is_dir() else ""


def folder_of(repo) -> Path | None:
    return Path(repo["path"]).expanduser() if repo and repo.get("path") else None


def aliases(origin: Origin, mine: list[dict]) -> str:
    """Which names from the reviewer's SSH settings lead here. Empty when only the server's own name does."""
    names = sorted({found.host for r in mine if (found := remote_of(r, origin)) and found.ssh})
    if set(names) <= {origin.connection.server}:
        return ""
    return f"{names[0]} leads here." if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]} {'both' if len(names) == 2 else 'all'} lead here."


def remote_of(repo, origin):
    """The remote through which the folder of a repository reaches this connection."""
    try:
        there = remotes.of(folder_of(repo)) if repo and repo.get("path") else []
    except (RuntimeError, OSError):
        return None
    return next((r for r in there if r.server in (origin.connection.server, origin.connection.ssh) and r.path.lower() == origin.path(repo).lower()), None)
