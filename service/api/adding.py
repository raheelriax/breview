"""Adding repositories from folders, SSH addresses and names, and the folder, remote and connection of one that is already there."""
import re, shutil, subprocess, tempfile, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import hosts, localgit
from api.connections import remote_of
from api.options import Options
from api.repos import Repos
from config import settings
from hosts import remotes, steps

UNSUPPORTED = "Not supported yet. It is added, but shows no pull requests."
BLOCKED = "BReview may not read this folder. On a Mac, allow it in System Settings, under Files and Folders."
COPY = "BReview keeps its own copy of the code."
PATH = re.compile(r"[\w.-]+(/[\w.-]+)+")


class Adding:
    def __init__(self, cache: Path, repos: Repos, options: Options):
        self.cache, self.repos, self.options, self.stopping = cache, repos, options, threading.Event()

    def add(self, args, emit):
        action, lock = args["action"], threading.Lock()
        hosts.ask_accounts_again()

        def said(event):
            with lock:
                emit(event)

        if action == "look":
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda ask: said(self.look(ask, said)[1]), args["folders"]))
        elif action == "find":
            said({"type": "found", "value": args["value"], **self.search(args["value"].strip())})
        elif action == "keep":
            self.keep_rows(args["folders"], args, said)
        elif action == "stop":
            self.stopping.set()
        elif action == "check":
            said({"type": "address", "address": args["address"], **checked(args["address"])})
        elif action == "clone":
            said(cloned(args["address"], args["into"]))
        elif action == "place":
            place = self.place(args["repo"])
            said(hosts.described(list(self.repos.values())))
            said(place)
        elif action in ("path", "remote", "service", "connection"):
            self.move(action, args["repo"], args["value"], args, said)

    def added(self, name: str) -> bool:
        return name.lower() in (r["name"].lower() for r in settings.read(self.repos.config).get("repos", []))

    def look(self, ask: dict, emit=lambda _: None) -> tuple[dict | None, dict]:
        """What to write in the config, or None when it cannot be added now, and the row that the app shows."""
        return self.look_at_folder(ask, emit) if ask["path"] else self.look_for_name(ask)

    def look_at_folder(self, ask, emit):
        path, chosen = ask["path"], ask["remote"]
        row = row_of(ask, Path(path).name)
        try:
            next(Path(path).iterdir(), None)
            root = localgit.run("git", "-C", path, "rev-parse", "--show-toplevel").strip()
        except PermissionError:
            return None, {**row, "lines": [line("failed", BLOCKED)]}
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return None, {**row, "lines": [line("failed", "This is not a Git repository.")]}
        there = different(remotes.of(Path(root)))
        if not there:
            return None, {**row, "address": "no remote", "lines": [line("failed", "This repository has no remote, so it has no pull requests.")]}
        remote = next((r for r in there if r.name == chosen), there[0])
        row |= {"remote": remote.name, "address": without_password(remote.url), "remotes": [{"value": r.name, "label": r.name} for r in there]}
        emit({**row, "lines": [line("checking", f"Checking access on {remote.server}…")], "server": remote.server})
        found, told = connected(remote.server, remote.path, ask["service"], ask["connection"])
        if told["state"] == "failed" and not told["counted"]:
            return None, {**row, "lines": [line("failed", told["text"])]}
        name = found.name if found else hosts.full_name(remote.server, remote.path)
        if self.added(name):
            return None, {**row, "lines": [line("off", "Already in BReview.")]}
        lines = [line(told["state"], told["text"], told["menu"])]
        if len(there) > 1:
            many = f"This folder has {len(there)} remotes."
            if not chosen or told["menu"]:
                question = line("done", many, "remote") if chosen else line("attention", f"{many} Choose where its pull requests are.", "remote")
                lines = [question] if told["state"] == "done" and not told["menu"] else [question, *lines]
            else:
                lines = [line(told["state"], f"{told['text'].rstrip('.')}. {many}", "remote")]
        entry = {"name": name, "path": root, "remote": f"{remote.name} · {row['address']}", **({"service": ask["service"]} if ask["service"] and not found else {})}
        return ((entry, found) if told["counted"] else None), {**row, "lines": lines, **{key: told[key] for key in ("action", "counted", "accounts", "connection", "services")}}

    def look_for_name(self, ask, asked=None):
        """A name is looked up everywhere until its server is known, which the row keeps where a folder has its remote."""
        name, server = ask["key"], ask["remote"]
        row = {**row_of(ask, name), "copy": True}
        asked = asked or {one: hosts.reach(one, path_on(one, name)) for one in ([server] if server else self.servers(name))}
        there = [one for one, said in asked.items() if said.found]
        if not there:
            return None, {**row, "lines": [line("failed", "The repository was not found.")]}
        if len(there) > 1:
            return None, {**row, "remotes": [{"value": one, "label": place_of(one)} for one in there], "lines": [line("attention", f"This name exists on {len(there)} services. Choose one.", "remote")]}
        found, told = connected(there[0], path_on(there[0], name), "", ask["connection"], asked[there[0]])
        real = asked[there[0]].found[0].name
        row |= {"name": hosts.short_name(real), "remote": there[0], "address": real if real.startswith(f"{there[0]}/") else f"{there[0]}/{real}"}
        if self.added(real):
            return None, {**row, "lines": [line("off", "Already in BReview.")]}
        text = told["text"] if not found else f"{hosts.title(hosts.service_of(there[0]), there[0])} · {hosts.account_of(found.origin)}. {COPY}"
        entry = {"name": real}
        return ((entry, found) if told["counted"] else None), {**row, "lines": [line(told["state"], text, told["menu"])], **{key: told[key] for key in ("counted", "accounts", "connection")}}

    def servers(self, name: str) -> list[str]:
        """Where a name can be. Only a name with a server in front is looked for in one place."""
        first = name.split("/")[0]
        if name.count("/") > 1 and remotes.SERVER.fullmatch(first):
            return [first]
        known = dict.fromkeys(origin.connection.server for origin in hosts.CONNECTIONS.values())
        return [server for server in known if hosts.signed_in(server)]

    def search(self, value: str) -> dict:
        """The answer under the field, or the row of what was found."""
        def answer(state, text, action="", server=hosts.FIRST):
            return {"rows": [], "state": state, "text": text, "action": action, "server": server}

        link = hosts.parse_link(value)
        if link:
            name = link[0]
        elif re.match(r"https?://", value):
            remote = remotes.read(value)
            name = f"{remote.server}/{remote.path}" if remote and remotes.SERVER.fullmatch(remote.server) else ""
        else:
            name = value.removesuffix(".git")
        if not PATH.fullmatch(name):
            return answer("failed", "Type it as owner/name, or paste a web address.")
        if self.added(name) or self.added(name.removeprefix(f"{hosts.FIRST}/")):
            return answer("off", f"{name.removeprefix(f'{hosts.FIRST}/')} is already in BReview.")
        servers = self.servers(name)
        if not servers:
            return answer("todo", "Finding a repository by name needs a connection.", "connect")
        if not hosts.signed_in(servers[0]):
            return answer("todo", f"Connect {servers[0]} first. Then BReview can look for it.", "connect", servers[0])
        asked = {server: hosts.reach(server, path_on(server, name)) for server in servers}
        if not any(said.found for said in asked.values()):
            quiet = [place_of(server) for server, said in asked.items() if said.silent]
            rest = [place_of(server) for server, said in asked.items() if not said.silent]
            if quiet:
                return answer("failed", f"{joined(quiet, 'and')} did not answer." + (f" It was not found on {joined(rest, 'or')}." if rest else ""), "again")
            return answer("failed", f"No connected account can see {path_on(servers[0], name)}. Check the spelling, or add the account that can.", "add", servers[0])
        _, row = self.look_for_name({"key": name, "path": "", "remote": "", "service": "", "connection": ""}, asked)
        if not row["counted"] and row["lines"][0]["state"] == "off":
            return answer("off", f"{row['name']} is already in BReview.")
        return {**answer("", ""), "rows": [row]}

    def keep_rows(self, asks, args, emit):
        """Adds one row after the other, so that a failure or a stop leaves the finished ones alone."""
        self.stopping.clear()
        done = []
        for ask in asks:
            if self.stopping.is_set():
                break
            kept, row = self.look(ask)
            told = lambda state, text: emit({"type": "adding", "key": ask["key"], "state": state, "text": text})
            if not kept:
                told("failed", row["lines"][-1]["text"])
                continue
            entry, found = kept
            if not ask["path"]:
                told("copying", "")
                try:
                    found.origin.bare_clone(entry, self.cache, self.stopping.is_set)
                except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                    if self.stopping.is_set():
                        break
                    told("failed", f"The code could not be copied. {copy_error(error, row['remote'])}")
                    continue
            with self.repos.changing:
                config = settings.read(self.repos.config)
                if not settings.entry(config, entry["name"]):
                    config.setdefault("repos", []).append(entry)
                    if found:
                        hosts.CONNECTIONS.setdefault(found.origin.connection.id, found.origin)
                        hosts.keep(config, entry, found.origin)
                    settings.save(config, self.repos.config)
                    self.repos.load()
            done.append(entry["name"])
            told("done", "Added")
        self.options.show_settings(done[0] if len(done) == 1 else "", done, args, emit, bool(done))

    def place(self, name: str) -> dict:
        """The first rows on a repository's page. A repository that waited for its connection gets it here."""
        repo = self.repos[name]
        folder = Path(repo["path"]).expanduser() if repo.get("path") else None
        there = remotes_in(folder)
        origin, server = hosts.get(repo), hosts.server_of(name)
        remote = remote_of(repo, origin) or next((r for r in there if hosts.full_name(r.server, r.path).lower() == name.lower()), None)
        path = hosts.short_name(name)
        waiting = isinstance(origin, hosts.Missing)
        found, told = connected(server, path, repo.get("service", ""), "", None if waiting else hosts.reach(server, path, origin.connection.id))
        removed = bool(found and waiting and repo.get("connection"))
        if removed:
            found, told = None, {**told, "state": "attention", "why": "removed", "action": "", "text": "This connection was removed. Choose an account to see its pull requests."}
        if found and waiting:
            with self.repos.changing:
                config = settings.read(self.repos.config)
                if entry := settings.entry(config, name):
                    entry.pop("connection", None)
                    hosts.CONNECTIONS.setdefault(found.origin.connection.id, found.origin)
                    hosts.keep(config, entry, found.origin)
                    settings.save(config, self.repos.config)
                    self.repos.load()
        choices = [{"value": o.connection.id, "label": f"{o.name} · {account}"} for o, account in hosts.signed_accounts(server)]
        current = found.origin if found else origin
        last_name, _, last = repo.get("remote", "").partition(" · ")
        text = told["text"]
        if found:
            text = "Can read pull requests and post reviews."
        elif told["why"] == "unseen":
            who = hosts.account_of(origin) or "Your account"
            text = f"{who} cannot see {path}. Choose another account." if len(choices) > 1 else f"{who} cannot see {path}, and it is your only account on {current.name}."
        elif told["why"] == "signed out":
            text = f"No connection for {server} yet." if waiting else f"You are signed out of {current.name}."
        elif told["why"] == "silent":
            text = f"{server} did not answer. BReview tries again by itself."
        elif told["state"] == "off":
            text = f"{server} is not supported yet. BReview can fetch the code, but there are no pull requests to show."
        action = {"connect": "connect" if waiting else "sign in", "add": "add" if len(choices) < 2 else ""}.get(told["action"], told["action"])
        return {"type": "place", "repo": name, "folder": steps.home_as_tilde(str(folder)) if folder else "", "path": str(folder or ""), "problem": folder_problem(folder), "server": server,
                "remote": remote.name if remote else last_name, "address": without_password(remote.url) if remote else last, "alias": alias(remote), "last": bool(last) and not remote,
                "remotes": [{"value": r.name, "label": r.name} for r in different(there)], "connection": current.connection.id, "connections": choices, "services": [] if repo.get("service") else told["services"],
                "state": "done" if found else "failed" if told["why"] == "signed out" and not waiting else told["state"], "text": text, "action": action, "service": repo.get("service", ""), "more": hosts.service_of(server) in hosts.SERVICES}

    def move(self, action, name, value, args, emit):
        repo, fresh = self.repos[name], None
        if action == "path":
            try:
                root = localgit.run("git", "-C", value, "rev-parse", "--show-toplevel").strip()
            except (RuntimeError, OSError, subprocess.SubprocessError):
                return emit({**self.place(name), "problem": f"{steps.home_as_tilde(value)} is not a Git repository. Nothing was changed."})
            there = remotes.of(Path(root))
            remote = next((r for r in there if hosts.full_name(r.server, r.path).lower() == name.lower()), None)
            if not remote:
                holds = f"holds {hosts.short_name(hosts.full_name(there[0].server, there[0].path))}, not {hosts.short_name(name)}" if there else "has no remote"
                return emit({**self.place(name), "problem": f"{steps.home_as_tilde(root)} {holds}. Nothing was changed."})
        elif action == "remote":
            remote = next((r for r in remotes_in(Path(repo["path"]).expanduser()) if r.name == value), None)
            if not remote:
                raise ValueError(f"The folder has no remote {value}")
            fresh, told = connected(remote.server, remote.path)
            if told["state"] == "failed" and not told["counted"]:
                raise ValueError(told["text"])
        elif action == "service":
            if value not in [one["value"] for one in hosts.choices()]:
                raise ValueError(f"BReview does not know the service {value}")
        else:
            origin = next((o for o in hosts.candidates(hosts.server_of(name)) if o.connection.id == value), None)
            if not origin:
                raise ValueError(f"BReview has no connection {value}")
            origin.lookup(hosts.short_name(name))
        with self.repos.changing:
            config = settings.read(self.repos.config)
            entry = settings.entry(config, name)
            if not entry:
                config.setdefault("repos", []).append(entry := {"name": name})
            self.repos.keep_path(config, name)
            if action == "path":
                entry["path"] = root
            elif action == "service":
                entry["service"] = value
            elif action == "remote":
                renamed = fresh.name if fresh else hosts.full_name(remote.server, remote.path)
                if (other := settings.entry(config, renamed)) and other is not entry:
                    raise ValueError(f"{renamed} is already in BReview")
                if renamed.lower() != name.lower():
                    entry.pop("share", None)
                    if entry.get("after_review") == "post":
                        del entry["after_review"]
                entry["name"] = renamed
                entry.pop("connection", None); entry.pop("service", None)
                if fresh:
                    hosts.CONNECTIONS.setdefault(fresh.origin.connection.id, fresh.origin)
                    hosts.keep(config, entry, fresh.origin)
            else:
                entry.pop("connection", None)
                hosts.CONNECTIONS.setdefault(value, origin)
                hosts.keep(config, entry, origin)
            if action in ("path", "remote"):
                entry["remote"] = f"{remote.name} · {without_password(remote.url)}"
            settings.save(config, self.repos.config)
            self.repos.forget_visit(name)
            self.repos.load()
        self.options.show_settings(entry["name"], [entry["name"]] if action != "path" else [], args, emit)


def line(state: str, text: str, menu: str = "") -> dict:
    return {"state": state, "text": text, "menu": menu}


def row_of(ask: dict, name: str) -> dict:
    return {"type": "folder", **ask, "name": name, "copy": False, "server": "", "address": "", "remotes": [], "services": [], "accounts": [], "lines": [], "action": "", "counted": False}


def joined(names: list[str], word: str) -> str:
    return f" {word} ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def path_on(server: str, name: str) -> str:
    return name.removeprefix(f"{server}/")


def place_of(server: str) -> str:
    title = hosts.title(hosts.service_of(server), server)
    return title if server in hosts.KNOWN else f"{title} · {server}"


def folder_problem(folder: Path | None) -> str:
    if not folder or folder.is_dir():
        return ""
    shown = steps.home_as_tilde(str(folder))
    if folder.parts[1:2] == ("Volumes",) and not Path(*folder.parts[:3]).is_dir():
        return f"BReview cannot find {shown}. Connect the drive, or choose the folder again."
    return f"BReview cannot find {shown}. It was moved or deleted."


def copy_error(error: Exception, server: str) -> str:
    said = str(error)
    if "No space left" in said:
        return "There is not enough space on this computer."
    if isinstance(error, subprocess.TimeoutExpired) or any(words.lower() in said.lower() for words in (*steps.SILENT, "Could not resolve host", "Failed to connect")):
        return f"{server} did not answer."
    return said


def different(there: list[remotes.Remote]) -> list[remotes.Remote]:
    """One remote for each repository, because two addresses of the same one are no choice."""
    seen = {}
    for remote in there:
        seen.setdefault(hosts.full_name(remote.server, remote.path).lower(), remote)
    return list(seen.values())


def remotes_in(folder: Path | None) -> list[remotes.Remote]:
    try:
        return remotes.of(folder) if folder else []
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return []


def connected(server: str, path: str, chosen: str = "", connection: str = "", said=None) -> tuple[hosts.Found | None, dict]:
    """The connection that reads this repository, or what is missing. With several accounts the reviewer chooses."""
    told = {"state": "todo", "text": "", "menu": "", "action": "", "counted": True, "why": "", "accounts": [], "connection": "", "services": []}
    if not remotes.SERVER.fullmatch(server):
        return None, {**told, "state": "failed", "counted": False, "text": f"BReview needs the full name of the server {server}."}
    known = hosts.service_of(server)
    service = known or hosts.chosen(chosen)
    services = [] if known else hosts.choices()
    if not service:
        return None, {**told, "menu": "service", "counted": False, "services": services, "text": f"What runs on {server}?"}
    if service not in hosts.SERVICES:
        return None, {**told, "state": "off", "menu": "service" if services else "", "services": services, "text": UNSUPPORTED}
    title = hosts.title(service, server)
    if not hosts.signed_in(server):
        return None, {**told, "why": "signed out", "menu": "service" if services else "", "services": services, "action": "connect", "text": f"{title} · {server}. Pull requests show after you connect it."}
    said = said or hosts.reach(server, path)
    if not said.found:
        if said.silent:
            return None, {**told, "state": "attention", "why": "silent", "action": "again", "text": f"{server} did not answer. You can add it and check later."}
        who = said.asked
        text = f"{who[0]} cannot see this repository." if len(who) == 1 else f"Neither {who[0]} nor {who[1]} can see this repository." if len(who) == 2 else f"None of your {len(who)} {title} accounts can see this repository."
        return None, {**told, "state": "failed", "why": "unseen", "action": "add", "text": text}
    accounts = [{"value": one.origin.connection.id, "label": hosts.account_of(one.origin)} for one in said.found]
    many = f"{len(accounts)} accounts can read this repository."
    mine = next((one for one in said.found if one.origin.connection.id == connection), None)
    if len(accounts) > 1 and not mine:
        return None, {**told, "state": "attention", "menu": "account", "counted": False, "accounts": accounts, "text": f"{many} Choose the one for your reviews."}
    found, several = mine or said.found[0], len(accounts) > 1
    return found, {**told, "state": "done", "connection": found.origin.connection.id, "accounts": accounts, "menu": "account" if several else "", "text": f"{title} · {server}" + (f". {many}" if several else "")}


def alias(remote: remotes.Remote | None) -> str:
    """The name from the SSH settings, when the address does not name the server itself."""
    return remote.host if remote and remote.ssh and remotes.SAME.get(remote.host.lower(), remote.host.lower()) != remote.server else ""


def without_password(url: str) -> str:
    return remotes.PASSWORD.sub(r"\1", url)


def checked(address: str) -> dict:
    """Whether the key can read this address. Nothing is cloned and no server is trusted."""
    remote = remotes.read(address.strip())
    if not remote or not remote.ssh:
        return {"state": "attention", "text": "Type an SSH address, such as git@server:owner/name.git."}
    step = steps.ssh(remote, None)
    if step["state"] != "done":
        return {"state": step["state"], "text": step["text"]}
    service = hosts.service_of(remote.server)
    return {"state": "done", "text": f"{hosts.title(service, remote.server)} · {remote.server}. Your SSH key can read it." if service else f"{remote.server}. Your SSH key can read it."}


def cloned(address: str, into: str) -> dict:
    """Clones beside the final place first, so that a clone that stops halfway leaves nothing behind."""
    remote = remotes.read(address.strip())
    failed = lambda text: {"type": "cloned", "path": "", "text": f"Could not clone. {text}"}
    if not remote or not remote.ssh:
        return failed("This is not an SSH address.")
    parent = Path(into.strip() or "~").expanduser()
    if not parent.is_absolute():
        return failed("Type the whole path of the folder, such as ~/Code.")
    target = parent / remote.path.rsplit("/", 1)[-1]
    if target.name.lower() == ".git":
        return failed("A folder cannot have the name of this repository.")
    if target.exists():
        return failed(f"{steps.home_as_tilde(str(target))} is already there.")
    try:
        parent.mkdir(parents=True, exist_ok=True)
        partial = Path(tempfile.mkdtemp(prefix=".breview-", dir=parent))
    except OSError as error:
        return failed(f"{error.strerror}.")
    try:
        done = subprocess.run(["git", "clone", "-q", "--", remote.url, partial / "clone"], capture_output=True, timeout=3600, env=steps.careful(None), stdin=subprocess.DEVNULL)
        if done.returncode:
            return failed(steps.told(remote, False, done.stderr.decode(errors="replace"))["text"])
        (partial / "clone").rename(target)
    except subprocess.TimeoutExpired:
        return failed("It took more than an hour.")
    except OSError as error:
        return failed(f"{error.strerror}.")
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return {"type": "cloned", "path": str(target), "text": ""}
