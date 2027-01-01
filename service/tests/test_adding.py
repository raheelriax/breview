"""Folders, SSH addresses and the rows of a repository: what is told, what is saved, and what a failed clone leaves behind."""
import json, os, tempfile, threading, time
from pathlib import Path

import hosts, localgit
from api.adding import alias, checked, cloned, without_password
from api.service import Service
from config import settings
from hosts import remotes
from notes.store import Store
from tests.helpers import refused

READS = {"": {"acme/orders", "acme/refunds", "rr-home/orders"}, "rr-home": {"acme/orders", "rr-home/notes"}}
DOWN = set()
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
        if env["GH_HOST"] in DOWN:
            raise RuntimeError("error connecting to api.github.com")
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
fork = folder("fork", origin="git@github.com:rr-home/orders.git", upstream="https://me:hunter2-pass@github.com/acme/orders.git")
notes = folder("notes", origin="git@github.com:rr-home/notes.git")
lab = folder("payments", origin="git@git.old.example:acme/payments.git")
own = folder("billing", origin="git@git.acme.example:billing.git")
lone, plain = folder("lone"), str(place / "plain")
Path(plain).mkdir()

settings.save({}, place / "config.json")
app = Service(Store(place / "s.sqlite"), place, place / "config.json")
def asks(path, remote="", service="", connection=""):
    return {"key": path, "path": path if path.startswith("/") else "", "remote": remote, "service": service, "connection": connection}


def send(action, **more):
    said = []
    app.adding.add({"action": action, "folders": [], "address": "", "into": "", "repo": "", "value": "", "open_repo": "", "open_number": 0, **more}, said.append)
    return said


def look(path, **more):
    return send("look", folders=[asks(path, **more)])[-1]


def lines(row):
    return [(one["state"], one["text"], one["menu"]) for one in row["lines"]]


first = send("look", folders=[asks(notes)])
assert lines(first[0]) == [("checking", "Checking access on github.com…", "")] and lines(first[1]) == [("done", "GitHub · github.com", "")] and first[1]["counted"]
row = look(one)
assert lines(row) == [("attention", "2 accounts can read this repository. Choose the one for your reviews.", "account")] and not row["counted"]
assert row["accounts"] == [{"value": "github.com", "label": "rr-acme"}, {"value": "rr-home@github.com", "label": "rr-home"}]
row = look(one, connection="rr-home@github.com")
assert lines(row) == [("done", "GitHub · github.com. 2 accounts can read this repository.", "account")] and row["counted"] and row["connection"] == "rr-home@github.com"
row = look(fork)
assert [one["menu"] for one in row["lines"]] == ["remote", "account"] and row["remote"] == "upstream" and "hunter2-pass" not in json.dumps(row), row
row = look(fork, remote="origin")
assert lines(row) == [("done", "GitHub · github.com. This folder has 2 remotes.", "remote")] and row["counted"]
assert look(lab, service="other")["counted"] and lines(look(lab, service="other"))[0][:2] == ("off", "Not supported yet. It is added, but shows no pull requests.")
row = look(own)
assert lines(row) == [("todo", "What runs on git.acme.example?", "service")] and not row["counted"]
row = look(own, service="github")
assert lines(row)[0][1] == "GitHub Enterprise · git.acme.example. Pull requests show after you connect it." and row["counted"] and row["action"] == "connect"
two = folder("two", origin="git@git.acme.example:two.git", upstream="git@github.com:acme/refunds.git")
assert lines(look(two)) == [("attention", "This folder has 2 remotes. Choose where its pull requests are.", "remote")] and look(two)["counted"]
assert [one["menu"] for one in look(two, remote="origin")["lines"]] == ["remote", "service"]
row = look(folder("hidden", origin="https://github.com/acme/hidden.git"))
assert lines(row)[0][:2] == ("failed", "Neither rr-acme nor rr-home can see this repository.") and row["action"] == "add" and row["counted"]
DOWN.add("github.com")
row = look(notes)
assert lines(row)[0][1] == "github.com did not answer. You can add it and check later." and row["action"] == "again" and row["counted"]
DOWN.clear()
assert "no remote" in look(lone)["lines"][0]["text"] and look(plain)["lines"][0]["text"] == "This is not a Git repository." and not look(lone)["counted"] and not look(plain)["counted"]
nas = folder("nas", origin="git@nas:build.git", second="git@github.com:acme/orders.git")
assert "full name" in look(nas)["lines"][0]["text"] and not look(nas)["counted"], "a short server name is never mistaken for an owner on github.com"


def kept(*rows):
    return {e["key"]: (e["state"], e["text"]) for e in send("keep", folders=list(rows)) if e["type"] == "adding"}


assert kept(asks(nas))[nas][0] == "failed" and not app.repos
locked = Path(folder("locked", origin="git@github.com:acme/orders.git"))
locked.chmod(0)
assert "System Settings" in kept(asks(str(locked)))[str(locked)][1]
locked.chmod(0o700)


def found(value):
    return send("find", value=value)[0]


assert found("orders")["text"] == "Type it as owner/name, or paste a web address."
assert found("acme/catalgo")["text"] == "No connected account can see acme/catalgo. Check the spelling, or add the account that can." and found("acme/catalgo")["action"] == "add"
assert found("https://gitlab.acme.example/acme/catalog")["text"] == "Connect gitlab.acme.example first. Then BReview can look for it."
assert lines(found("https://github.com/acme/refunds")["rows"][0]) == lines(found("acme/refunds")["rows"][0]) == [("done", "GitHub · rr-acme. BReview keeps its own copy of the code.", "")]
row = found("acme/orders")["rows"][0]
assert row["copy"] and row["address"] == "github.com/acme/orders" and lines(row)[0][2] == "account" and not row["counted"]
DOWN.add("github.com")
assert (found("acme/refunds")["text"], found("acme/refunds")["action"]) == ("GitHub did not answer.", "again")
DOWN.clear()
SIGNED["ghe.acme.example"] = ["rr-work"]
READS["rr-work"] = {"acme/refunds", "tools/build"}
hosts.connect({"connections": [{"service": "github", "server": "ghe.acme.example", "account": "rr-work"}]})
row = found("acme/refunds")["rows"][0]
assert lines(row) == [("attention", "This name exists on 2 services. Choose one.", "remote")] and row["remotes"][1] == {"value": "ghe.acme.example", "label": "GitHub Enterprise · ghe.acme.example"}
row = look("acme/refunds", remote="ghe.acme.example")
assert row["address"] == "ghe.acme.example/acme/refunds" and row["counted"]
DOWN.add("github.com")
assert found("acme/none")["text"] == "GitHub did not answer. It was not found on GitHub Enterprise · ghe.acme.example."
DOWN.clear()
del hosts.CONNECTIONS["rr-work@ghe.acme.example"], SIGNED["ghe.acme.example"], READS["rr-work"]

clone_url = hosts.GitHub.clone_url
hosts.GitHub.clone_url = lambda self, repo: str(place / "nowhere")
assert kept(asks("acme/refunds"))["acme/refunds"][1].startswith("The code could not be copied. ") and not app.repos and not list(place.glob("repos/**/*.partial"))
hosts.GitHub.clone_url = lambda self, repo: str(place / "code.git")
real("git", "init", "-q", "--bare", place / "code.git")
assert kept(asks("acme/refunds"), asks(plain)) == {"acme/refunds": ("done", "Added"), plain: ("failed", "This is not a Git repository.")}
assert settings.read(app.repos.config)["repos"] == [{"name": "acme/refunds"}] and (place / "repos/acme/refunds.git").is_dir()
assert found("acme/refunds")["text"] == "acme/refunds is already in BReview."
hosts.GitHub.clone_url = clone_url
stopped = threading.Event()
threading.Timer(0.3, stopped.set).start()
began = time.monotonic()
try:
    real("sleep", "30", stopped=stopped.is_set)
except RuntimeError as error:
    assert str(error) == "Stopped" and time.monotonic() - began < 5
else:
    raise AssertionError("it was not stopped")
settings.save({}, app.repos.config); app.repos.load()

said = send("keep", folders=[asks(one, connection="github.com"), asks(fork, "origin"), asks(notes), asks(lab, service="other"), asks(own, service="bitbucket"), asks(lone), asks(plain)])
config = settings.read(app.repos.config)
assert [r["name"] for r in config["repos"]] == ["acme/orders", "rr-home/orders", "rr-home/notes", "git.old.example/acme/payments", "git.acme.example/billing"]
assert config["repos"][0] == {"name": "acme/orders", "path": one, "remote": "origin · git@github-work:acme/orders.git"} and config["repos"][2]["connection"] == "rr-home@github.com" and config["repos"][4]["service"] == "bitbucket" and "secret" not in json.dumps(config)
assert [e for e in said if e["type"] == "settings"][0]["repo"] == "", "with more than one, All repositories opens"
assert look(one)["lines"][0]["text"] == "Already in BReview." and not look(one)["counted"]
app.pulls.list_prs({}, lambda _: None)


def shown(name):
    return send("place", repo=name)[-1]


first = shown("acme/orders")
assert (first["remote"], first["alias"], first["connection"], first["state"]) == ("origin", "github-work", "github.com", "done")
assert first["connections"] == [{"value": "github.com", "label": "GitHub · rr-acme"}, {"value": "rr-home@github.com", "label": "GitHub · rr-home"}]
assert shown("rr-home/orders")["remotes"][0]["value"] == "upstream" and shown("git.old.example/acme/payments")["state"] == "off" and shown("git.acme.example/billing")["state"] == "off"
send("connection", repo="acme/orders", value="rr-home@github.com")
assert settings.entry(settings.read(app.repos.config), "acme/orders")["connection"] == "rr-home@github.com" and shown("acme/orders")["connection"] == "rr-home@github.com"
send("connection", repo="acme/orders", value="github.com")
assert "connection" not in settings.entry(settings.read(app.repos.config), "acme/orders")
refused(lambda: send("connection", repo="acme/orders", value="x@github.com"), "no connection")
refused(lambda: send("remote", repo="rr-home/orders", value="upstream"), "already in BReview")
assert "holds rr-home/notes, not acme/orders. Nothing was changed." in send("path", repo="acme/orders", value=notes)[0]["problem"] and app.repos["acme/orders"]["path"] == one
send("path", repo="acme/orders", value=nas)
refused(lambda: send("remote", repo="acme/orders", value="origin"), "full name")
send("path", repo="acme/orders", value=fork)
assert settings.entry(settings.read(app.repos.config), "acme/orders")["path"] == fork
app.options.settings({"action": "remove", "repo": "rr-home/orders", "key": "", "value": "", "open_repo": "", "open_number": 0}, lambda _: None)
app.options.settings({"action": "set", "repo": "acme/orders", "key": "show_notes", "value": "off", "open_repo": "", "open_number": 0}, lambda _: None)
config = settings.read(app.repos.config)
settings.entry(config, "acme/orders").update(share=True, after_review="post")
settings.save(config, app.repos.config); app.repos.load()
send("remote", repo="acme/orders", value="origin")
moved = settings.entry(settings.read(app.repos.config), "rr-home/orders")
assert moved["path"] == fork and moved["show_notes"] is False and "share" not in moved and "after_review" not in moved and not settings.entry(settings.read(app.repos.config), "acme/orders")

config = settings.read(app.repos.config)
config["defaults"] = {"after_review": "post"}
settings.entry(config, "rr-home/orders")["after_review"] = "notes"
settings.save(config, app.repos.config); app.repos.load()
send("remote", repo="rr-home/orders", value="upstream"); send("remote", repo="acme/orders", value="origin")
assert app.repos["rr-home/orders"]["after_review"] == "notes", "a stricter choice is never loosened"
settings.save({k: v for k, v in settings.read(app.repos.config).items() if k != "defaults"}, app.repos.config); app.repos.load()

late = folder("build", origin="git@ghe.acme.example:tools/build.git")
send("keep", folders=[asks(late, service="github")])
assert shown("ghe.acme.example/tools/build")["state"] == "todo" and not hosts.get(app.repos["ghe.acme.example/tools/build"]).features.pulls
SIGNED["ghe.acme.example"], READS["rr-work"] = ["rr-work"], {"tools/build"}
assert shown("ghe.acme.example/tools/build")["state"] == "done" and hosts.get(app.repos["ghe.acme.example/tools/build"]).features.pulls, "it connects itself after the sign-in"
SIGNED.clear()
assert (shown("rr-home/orders")["text"], shown("rr-home/orders")["action"]) == ("You are signed out of GitHub.", "sign in")
assert shown("rr-home/orders")["state"] == "failed" and not shown("git.acme.example/billing")["services"]
SIGNED["github.com"] = ["rr-acme"]
READS[""].discard("rr-home/orders")
assert shown("rr-home/orders")["text"] == "rr-acme cannot see rr-home/orders, and it is your only account on GitHub." and shown("rr-home/orders")["action"] == "add"
SIGNED["github.com"] = ["rr-acme", "rr-home"]
assert shown("rr-home/orders")["text"] == "rr-acme cannot see rr-home/orders. Choose another account." and not shown("rr-home/orders")["action"]
DOWN.add("github.com")
assert shown("rr-home/orders")["text"] == "github.com did not answer. BReview tries again by itself."
DOWN.clear()
config = settings.read(app.repos.config)
settings.entry(config, "rr-home/orders")["path"] = str(place / "gone")
settings.entry(config, "rr-home/notes")["path"] = "/Volumes/No Such Drive/notes"
settings.save(config, app.repos.config); app.repos.load()
gone = shown("rr-home/orders")
assert gone["problem"].endswith("It was moved or deleted.") and gone["last"] and gone["remote"] and gone["address"]
assert "Connect the drive" in shown("rr-home/notes")["problem"]
hosts.GitHub.clone_url = lambda self, repo: str(place / "code.git")
again = hosts.get(app.repos["rr-home/orders"]).bare_clone(app.repos["rr-home/orders"], place / "fresh")
assert again.is_dir() and localgit.clone_dir(app.repos["rr-home/orders"], again) == again, "without its folder, the code comes from the server"
hosts.GitHub.clone_url = clone_url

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
