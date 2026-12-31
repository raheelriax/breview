"""Adding repositories from folders and SSH addresses, and the folder, remote and connection of one that is already there."""
import shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import hosts, localgit
from api.connections import remote_of
from config import settings
from hosts import remotes, steps

UNSUPPORTED = "Not supported yet. It is added, but shows no pull requests."


class Adding:
    def add(self, args, emit):
        action = args["action"]
        if action == "look":
            with ThreadPoolExecutor(8) as pool:
                for _, row in pool.map(self.look, args["folders"]):
                    emit(row)
        elif action == "keep":
            self.keep_folders(args["folders"], args, emit)
        elif action == "check":
            emit({"type": "address", "address": args["address"], **checked(args["address"])})
        elif action == "clone":
            emit(cloned(args["address"], args["into"]))
        elif action == "place":
            place = self.place(args["repo"])
            emit(hosts.described(list(self.repos.values())))
            emit(place)
        elif action in ("path", "remote", "connection"):
            self.move(action, args["repo"], args["value"], args, emit)

    def look(self, folder: dict) -> tuple[dict | None, dict]:
        """What to write in the config, or None when it cannot be added, and the row that the app shows."""
        path, chosen, service = folder["path"], folder["remote"], folder["service"]
        row = {"type": "folder", "path": path, "name": Path(path).name, "remote": "", "address": "", "remotes": [], "service": service, "services": [], "state": "failed", "text": "", "ask": "",
               "counted": False, "connect": False}
        try:
            root = localgit.run("git", "-C", path, "rev-parse", "--show-toplevel").strip()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return None, {**row, "text": "This is not a Git repository."}
        there = different(remotes.of(Path(root)))
        if not there:
            return None, {**row, "address": "no remote", "text": "This repository has no remote, so it has no pull requests."}
        remote = next((r for r in there if r.name == chosen), there[0])
        row |= {"remote": remote.name, "address": without_password(remote.url), "remotes": [r.name for r in there]}
        found, told = connected(remote, service)
        if told["state"] == "failed":
            return None, {**row, "text": told["text"]}
        name = found.name if found else hosts.full_name(remote.server, remote.path)
        if name.lower() in (r["name"].lower() for r in settings.read(self.config).get("repos", [])):
            return None, {**row, "state": "off", "text": "Already in BReview."}
        entry = {"name": name, "path": root, **({"service": service} if service and not found else {})}
        if len(there) > 1 and not chosen and not told["ask"]:
            told |= {"state": "attention", "text": f"This folder has {len(there)} remotes. Choose where its pull requests are.", "connect": False}
        return (None if told["ask"] else (entry, found)), {**row, **told, "counted": not told["ask"],
                                                                  "services": [{"value": key, "label": title} for key, title in hosts.TITLES.items()] if told["ask"] or service else []}

    def keep_folders(self, folders, args, emit):
        with ThreadPoolExecutor(8) as pool:
            looked = [kept for kept, _ in pool.map(self.look, folders) if kept]
        if not looked:
            raise ValueError("None of these folders can be added")
        with self.changing:
            config = settings.read(self.config)
            for entry, found in looked:
                if settings.entry(config, entry["name"]):
                    continue
                config.setdefault("repos", []).append(entry)
                if found:
                    hosts.keep(config, entry, found.origin)
            settings.save(config, self.config)
            self.load()
        self.show_settings(looked[0][0]["name"], [entry["name"] for entry, _ in looked], args, emit)

    def place(self, name: str) -> dict:
        """The first rows on a repository's page. A repository that waited for its connection gets it here."""
        repo = self.repos[name]
        folder = Path(repo["path"]).expanduser() if repo.get("path") else None
        there = remotes_in(folder)
        origin, server = hosts.get(repo), hosts.server_of(name)
        remote = remote_of(repo, origin)
        found, told = connected(remote or remotes.Remote(server, hosts.short_name(name)), repo.get("service", ""), origin)
        if found and isinstance(origin, hosts.Missing):
            with self.changing:
                config = settings.read(self.config)
                if entry := settings.entry(config, name):
                    entry.pop("connection", None)
                    hosts.keep(config, entry, found.origin)
                    settings.save(config, self.config)
                    self.load()
        choices = [{"value": o.connection.id, "label": label(o)} for o in hosts.candidates(server)] if found else []
        return {"type": "place", "repo": name, "folder": steps.home_as_tilde(str(folder)) if folder else "", "path": str(folder or ""), "missing": bool(folder) and not folder.is_dir(),
                "remote": remote.name if remote else "", "address": without_password(remote.url) if remote else "", "alias": alias(remote), "server": server, "remotes": [r.name for r in different(there)],
                "connection": found.origin.connection.id if found else "", "connections": choices, "state": told["state"],
                "text": "Can read pull requests and post reviews." if found else told["text"], "connect": told["connect"]}

    def move(self, action, name, value, args, emit):
        repo, fresh = self.repos[name], None
        if action == "path":
            try:
                root = localgit.run("git", "-C", value, "rev-parse", "--show-toplevel").strip()
            except (RuntimeError, OSError, subprocess.SubprocessError):
                raise ValueError("This is not a Git repository.") from None
            if name.lower() not in (hosts.full_name(r.server, r.path).lower() for r in remotes.of(Path(root))):
                raise ValueError(f"No remote of this folder is {name}")
        elif action == "remote":
            remote = next((r for r in remotes_in(Path(repo["path"]).expanduser()) if r.name == value), None)
            if not remote:
                raise ValueError(f"The folder has no remote {value}")
            fresh, told = connected(remote, "")
            if told["state"] == "failed":
                raise ValueError(told["text"])
        else:
            origin = next((o for o in hosts.candidates(hosts.server_of(name)) if o.connection.id == value), None)
            if not origin:
                raise ValueError(f"BReview has no connection {value}")
            origin.lookup(hosts.short_name(name))
        with self.changing:
            config = settings.read(self.config)
            entry = settings.entry(config, name)
            if not entry:
                config.setdefault("repos", []).append(entry := {"name": name})
            self.keep_path(config, name)
            if action == "path":
                entry["path"] = root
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
                    hosts.keep(config, entry, fresh.origin)
            else:
                entry.pop("connection", None)
                hosts.CONNECTIONS.setdefault(value, origin)
                hosts.keep(config, entry, origin)
            settings.save(config, self.config)
            self.visiting = [v for v in self.visiting if v["name"] != name]
            self.load()
        self.show_settings(entry["name"], [entry["name"]] if action != "path" else [], args, emit)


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


def connected(remote: remotes.Remote, chosen: str, origin=None) -> tuple[hosts.Found | None, dict]:
    """The connection that can read this repository, or what is missing."""
    told = {"state": "todo", "text": "", "ask": "", "connect": False}
    server = remote.server
    if not remotes.SERVER.fullmatch(server):
        return None, {**told, "state": "failed", "text": f"BReview needs the full name of the server {server}."}
    service = hosts.service_of(server) or chosen
    if not service:
        return None, {**told, "ask": "service", "text": f"What runs on {server}?"}
    if service not in hosts.SERVICES:
        return None, {**told, "state": "off", "text": UNSUPPORTED}
    try:
        if origin and not isinstance(origin, hosts.Missing):
            real, public = origin.lookup(remote.path)
            found = hosts.Found(hosts.full_name(server, real), public, origin)
        else:
            found = hosts.find(server, remote.path)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        title = hosts.title(service, server)
        if not hosts.SERVICES[service].accounts(server):
            return None, {**told, "text": f"{title} · {server}. Pull requests show after you connect it.", "connect": server == hosts.FIRST}
        return None, {**told, "state": "attention", "text": f"Your account cannot read {remote.path} on {server}. {error}"}
    where = f"{remote.host} is {server} in your SSH settings" if alias(remote) else server
    return found, {**told, "state": "done", "text": f"{found.origin.name} · {where}"}


def alias(remote: remotes.Remote | None) -> str:
    """The name from the SSH settings, when the address does not name the server itself."""
    return remote.host if remote and remote.ssh and remotes.SAME.get(remote.host.lower(), remote.host.lower()) != remote.server else ""


def label(origin) -> str:
    accounts = [] if origin.connection.account else type(origin).accounts(origin.connection.server)
    account = origin.connection.account or (accounts[0] if accounts else "")
    return f"{origin.name} · {account}" if account else origin.name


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
