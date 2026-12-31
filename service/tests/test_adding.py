"""Folders, SSH addresses and the rows of a repository: what is told, what is saved, and what a failed clone leaves behind."""
import json, os, tempfile
from pathlib import Path

import hosts, localgit
from api.adding import alias, checked, cloned, without_password
from api.service import Service
from config import settings
from hosts import remotes
from notes.store import Store
from tests.helpers import refused

READS = {"": {"acme/orders", "rr-home/orders"}, "rr-home": {"acme/orders", "rr-home/notes"}}
SIGNED = {"github.com": ["rr-acme", "rr-home"]}
real = localgit.run


def run(*command, env=None, **more):
    command = [str(part) for part in command]
    if command[:2] == ["ssh", "-G"]:
        return f"hostname {'github.com' if command[-1] == 'github-work' else command[-1]}\n"
    if command[:3] == ["gh", "auth", "token"]:
        return f"secret-{command[command.index('--user') + 1]}\n"
    if command[:3] == ["gh", "auth", "status"]:
        server = command[command.index("--hostname") + 1]
        logins = SIGNED.get(server, [])
        return json.dumps({"hosts": {server: [{"login": login, "active": login == logins[0], "state": "success"} for login in logins]} if logins else {}})
    if command[:3] == ["gh", "repo", "view"]:
        token = env.get("GH_TOKEN", "") + env.get("GH_ENTERPRISE_TOKEN", "")
        if not SIGNED.get(env["GH_HOST"]) or command[3] not in READS.get(token.removeprefix("secret-"), ()):
            raise RuntimeError("Could not resolve to a Repository")
        return json.dumps({"nameWithOwner": command[3], "visibility": "PRIVATE"})
    if command[0] == "gh":
        return "[]"
    return real(*command, env=env, **more)


localgit.run = run
place = Path(tempfile.mkdtemp()).resolve()


def folder(name, **urls):
    path = place / name
    real("git", "init", "-q", path)
    for remote, url in urls.items():
        real("git", "-C", path, "remote", "add", remote, url)
    return str(path)


one = folder("orders", origin="git@github-work:acme/orders.git")
fork = folder("fork", origin="git@github.com:rr-home/orders.git", upstream="https://me:pw@github.com/acme/orders.git")
notes = folder("notes", origin="git@github.com:rr-home/notes.git")
lab = folder("payments", origin="git@gitlab.com:acme/payments.git")
own = folder("billing", origin="git@git.acme.example:billing.git")
lone, plain = folder("lone"), str(place / "plain")
Path(plain).mkdir()

settings.save({}, place / "config.json")
app = Service(Store(place / "s.sqlite"), place, place / "config.json")
asks = lambda path, remote="", service="": {"path": path, "remote": remote, "service": service}


def send(action, **more):
    said = []
    app.add({"action": action, "folders": [], "address": "", "into": "", "repo": "", "value": "", "open_repo": "", "open_number": 0, **more}, said.append)
    return said


def look(path, **more):
    return send("look", folders=[asks(path, **more)])[0]


row = look(one)
assert (row["state"], row["text"], row["counted"], row["remotes"]) == ("done", "GitHub · github-work is github.com in your SSH settings", True, ["origin"])
row = look(fork)
assert (row["state"], row["remote"], row["counted"]) == ("attention", "upstream", True) and "2 remotes" in row["text"] and "pw" not in json.dumps(row)
assert look(fork, remote="origin")["text"] == "GitHub · github.com"
assert look(lab)["state"] == "off" and look(lab)["counted"] and "Not supported yet" in look(lab)["text"]
row = look(own)
assert (row["ask"], row["text"], row["counted"]) == ("service", "What runs on git.acme.example?", False)
assert look(own, service="github")["text"] == "GitHub Enterprise · git.acme.example. Pull requests show after you connect it." and not look(own, service="github")["connect"], "the setup guide only knows the first server"
assert "Not supported yet" in look(own, service="other")["text"]
assert "no remote" in look(lone)["text"] and look(plain)["text"] == "This is not a Git repository." and not look(lone)["counted"] and not look(plain)["counted"]
nas = folder("nas", origin="git@nas:build.git", second="git@github.com:acme/orders.git")
assert "full name" in look(nas)["text"] and not look(nas)["counted"], "a short server name is never mistaken for an owner on github.com"
refused(lambda: send("keep", folders=[asks(nas)]), "None of these")

said = send("keep", folders=[asks(one), asks(fork, "origin"), asks(notes), asks(lab), asks(own, service="gitlab"), asks(lone), asks(plain)])
kept = settings.read(app.config)
assert [r["name"] for r in kept["repos"]] == ["acme/orders", "rr-home/orders", "rr-home/notes", "gitlab.com/acme/payments", "git.acme.example/billing"]
assert kept["repos"][0] == {"name": "acme/orders", "path": one} and kept["repos"][2]["connection"] == "rr-home@github.com" and kept["repos"][4]["service"] == "gitlab" and "secret" not in json.dumps(kept)
assert [e for e in said if e["type"] == "settings"][0]["repo"] == "acme/orders"
assert look(one)["text"] == "Already in BReview." and not look(one)["counted"]
refused(lambda: send("keep", folders=[asks(lone)]), "None of these")
app.list_prs({}, lambda _: None)


def shown(name):
    return send("place", repo=name)[-1]


first = shown("acme/orders")
assert (first["remote"], first["alias"], first["connection"], first["state"]) == ("origin", "github-work", "github.com", "done")
assert first["connections"] == [{"value": "github.com", "label": "GitHub · rr-acme"}, {"value": "rr-home@github.com", "label": "GitHub · rr-home"}]
assert shown("rr-home/orders")["remotes"] == ["upstream", "origin"] and shown("gitlab.com/acme/payments")["state"] == "off" and shown("git.acme.example/billing")["state"] == "off"
send("connection", repo="acme/orders", value="rr-home@github.com")
assert settings.entry(settings.read(app.config), "acme/orders")["connection"] == "rr-home@github.com" and shown("acme/orders")["connection"] == "rr-home@github.com"
send("connection", repo="acme/orders", value="github.com")
assert "connection" not in settings.entry(settings.read(app.config), "acme/orders")
refused(lambda: send("connection", repo="acme/orders", value="x@github.com"), "no connection")
refused(lambda: send("remote", repo="rr-home/orders", value="upstream"), "already in BReview")
refused(lambda: send("path", repo="acme/orders", value=notes), "No remote of this folder is acme/orders")
send("path", repo="acme/orders", value=nas)
refused(lambda: send("remote", repo="acme/orders", value="origin"), "full name")
send("path", repo="acme/orders", value=fork)
assert settings.entry(settings.read(app.config), "acme/orders")["path"] == fork
app.settings({"action": "remove", "repo": "rr-home/orders", "key": "", "value": "", "open_repo": "", "open_number": 0}, lambda _: None)
app.settings({"action": "set", "repo": "acme/orders", "key": "show_notes", "value": "off", "open_repo": "", "open_number": 0}, lambda _: None)
config = settings.read(app.config)
settings.entry(config, "acme/orders").update(share=True, after_review="post")
settings.save(config, app.config); app.load()
send("remote", repo="acme/orders", value="origin")
moved = settings.entry(settings.read(app.config), "rr-home/orders")
assert moved["path"] == fork and moved["show_notes"] is False and "share" not in moved and "after_review" not in moved and not settings.entry(settings.read(app.config), "acme/orders")

config = settings.read(app.config)
config["defaults"] = {"after_review": "post"}
settings.entry(config, "rr-home/orders")["after_review"] = "notes"
settings.save(config, app.config); app.load()
send("remote", repo="rr-home/orders", value="upstream"); send("remote", repo="acme/orders", value="origin")
assert app.repos["rr-home/orders"]["after_review"] == "notes", "a stricter choice is never loosened"
settings.save({k: v for k, v in settings.read(app.config).items() if k != "defaults"}, app.config); app.load()

late = folder("build", origin="git@ghe.acme.example:tools/build.git")
send("keep", folders=[asks(late, service="github")])
assert shown("ghe.acme.example/tools/build")["state"] == "todo" and not hosts.get(app.repos["ghe.acme.example/tools/build"]).features.pulls
SIGNED["ghe.acme.example"], READS["rr-work"] = ["rr-work"], {"tools/build"}
assert shown("ghe.acme.example/tools/build")["state"] == "done" and hosts.get(app.repos["ghe.acme.example/tools/build"]).features.pulls, "it connects itself after the sign-in"
SIGNED.clear()
assert shown("rr-home/orders")["connect"], "signed out"

assert alias(remotes.read("ssh://git@ssh.github.com:443/a/b")) == "" and without_password("https://me:p@w@h.example/a") == "https://h.example/a"
source = place / "source.git"
real("git", "init", "-q", "--bare", source)
fake = place / "ssh"
fake.write_text(f'#!/bin/sh\ncase "$*" in *refuse*) echo "git@h: Permission denied (publickey)." >&2; exit 255;; esac\nexec git-upload-pack {source}\n')
fake.chmod(0o755)
os.environ["GIT_SSH_COMMAND"] = str(fake)
assert checked("git@git.acme.example:acme/catalog.git") == {"state": "done", "text": "git.acme.example. Your SSH key can read it."}
assert "did not accept" in checked("git@git.acme.example:acme/refuse.git")["text"] and "SSH address" in checked("https://github.com/a/b")["text"] and "SSH address" in checked("--upload-pack=x")["text"]
into = place / "new" / "Code"
done = cloned("git@git.acme.example:acme/catalog.git", str(into))
assert done == {"type": "cloned", "path": str(into / "catalog"), "text": ""} and look(done["path"])["address"] == "git@git.acme.example:acme/catalog.git"
assert "already there" in cloned("git@git.acme.example:acme/catalog.git", str(into))["text"]
assert "did not accept your key" in cloned("git@git.acme.example:acme/refuse.git", str(into))["text"] and "whole path" in cloned("git@h.example:a/b.git", "Code")["text"]
assert "cannot have the name" in cloned("git@git.acme.example:acme/.GIT.git", str(into))["text"]
assert os.listdir(into) == ["catalog"], "a failed clone leaves nothing behind"
del os.environ["GIT_SSH_COMMAND"]
localgit.run = real
