"""Which connection a repository uses, how a remote is read, and what each step says."""
import json, subprocess, tempfile
from pathlib import Path

import platforms
import hosts, localgit
from api.connections import remote_of
from api.elsewhere import Elsewhere
from api.repos import ASKED
from api.service import Service
from config import settings
from hosts import remotes, steps
from hosts.contract import Connection
from hosts.github import GitHub
from notes.store import Store
from tests.helpers import origin, refused

NAMES = {"github-home": "github.com", "ssh.github.com": "ssh.github.com", "code": "GHE.acme.example"}
READS = {("github.com", ""): {"acme/orders"}, ("github.com", "rr-home"): {"acme/orders", "rr-home/notes"}, ("ghe.acme.example", "rr-work"): {"tools/build"}}
asked, real = [], localgit.run


def run(*command, env=None, **more):
    command = [str(part) for part in command]
    asked.append((command, env))
    if command[:2] == ["ssh", "-G"]:
        return f"user git\nhostname {NAMES.get(command[-1], command[-1])}\nport 22\n"
    if command[:3] == ["gh", "auth", "token"]:
        return f"secret-{command[command.index('--user') + 1]}\n"
    if command[:3] == ["gh", "auth", "status"]:
        server = command[command.index("--hostname") + 1]
        logins = {"github.com": ["rr-home", "rr-acme"], "ghe.acme.example": ["rr-work"]}.get(server, [])
        return json.dumps({"hosts": {server: [{"login": login, "active": login != "rr-home", "state": "success"} for login in logins]} if logins else {}})
    if command[:3] == ["gh", "repo", "view"]:
        token = env.get("GH_TOKEN", "") + env.get("GH_ENTERPRISE_TOKEN", "")
        if command[3].lower() not in READS.get((env["GH_HOST"], token.removeprefix("secret-")), ()):
            raise RuntimeError(f"Could not resolve to a Repository with the name '{command[3]}'")
        return json.dumps({"nameWithOwner": command[3].lower(), "visibility": "PRIVATE"})
    if command[0] == "gh":
        return "[]"
    return real(*command, env=env, **more)


localgit.run = run
where = lambda address: (found := remotes.read(address)) and (found.server, found.path, found.ssh)
assert where("git@github.com:acme/orders.git") == where("ssh://git@ssh.github.com:443/acme/orders") == where("github-home:acme/orders.git") == ("github.com", "acme/orders", True)
assert where("https://github.com/acme/orders/") == where("https://me:pw@github.com/acme/orders.git") == ("github.com", "acme/orders", False)
assert where("https://git.acme.example:8443/a/b/c.git") == ("git.acme.example:8443", "a/b/c", False) and where("code:a/b") == ("ghe.acme.example", "a/b", True)
for text in ("acme/orders", "/srv/code/orders.git", "file:///srv/orders.git", "ext::sh -c x", "git@h.example:../../x", "https://h.example/a/../b", "-oProxyCommand=x:a/b", "ssh://-oProxyCommand=x/a/b"):
    assert where(text) is None, text

folder = Path(tempfile.mkdtemp())
git = lambda *args: real("git", "-C", folder, *args)
git("init", "-q")


def refused_run(work, words):
    try:
        work()
    except RuntimeError as error:
        assert words in str(error), error
        return
    raise AssertionError(words)


refused_run(lambda: hosts.identify(folder), "no remote")
git("remote", "add", "origin", "git@github-home:rr-home/orders.git"); git("remote", "add", "backup", "/srv/orders.git"); git("remote", "add", "upstream", "https://github.com/acme/orders.git")
assert [r.path for r in remotes.of(folder)] == ["acme/orders", "rr-home/orders"], "the repository a fork came from is first"
git("config", "remote.origin.gh-resolved", "base")
assert [r.path for r in remotes.of(folder)][0] == "rr-home/orders", "a choice made with the GitHub CLI wins"
git("config", "--unset", "remote.origin.gh-resolved")

assert hosts.identify(folder).origin is origin and not [c for c, _ in asked if c[:3] == ["gh", "auth", "status"]], "other accounts are only asked for when needed"
home = hosts.find("github.com", "rr-home/notes")
assert home.name == "rr-home/notes" and home.origin.connection == Connection("github", "github.com", "rr-home") and home.origin.name == "GitHub"
work = hosts.find("ghe.acme.example", "tools/build")
assert work.name == "ghe.acme.example/tools/build" and work.origin.name == "GitHub Enterprise" and not work.origin.features.pictures and work.origin.features.approve
refused_run(lambda: hosts.find("github.com", "acme/hidden"), "Could not resolve")
refused_run(lambda: hosts.find("git.old.example", "acme/orders"), "no connection to git.old.example")
assert not any("switch" in command for command, _ in asked) and not any("secret" in part for command, _ in asked for part in command), "a token is never part of a command"

repo = {"name": work.name}
assert hosts.get(repo) is work.origin and work.origin.path(repo) == "tools/build" and work.origin.clone_url(repo) == "https://ghe.acme.example/tools/build.git"
assert hosts.parse_link(work.origin.pull_url(repo, 7)) == (work.name, 7) and hosts.parse_link("https://github.com/acme/orders/pull/7") == ("acme/orders", 7) and hosts.parse_link("https://github.community/a/b/pull/1") is None
assert work.origin.env()["GH_ENTERPRISE_TOKEN"] == "secret-rr-work" and home.origin.env()["GH_TOKEN"] == "secret-rr-home" and "secret" not in str(origin.env())
assert ASKED.fullmatch("ghe.acme.example/tools/build#7")[1] == work.name and not settings.REPO.fullmatch("acme/..") and not settings.REPO.fullmatch("a.example/x/../y")
before = len(asked)
refused_run(lambda: work.origin.lookup("evil.example/tools/build"), "is not a repository on GitHub Enterprise")
refused_run(lambda: work.origin.open_prs({"name": "evil.example/tools/build", "connection": "rr-work@ghe.acme.example"}), "is not a repository")
assert not [c for c, _ in asked[before:] if c[0] == "gh"], "the token of one server never goes to another"
listed = {"ghe.acme.example/acme/orders": {}, "acme/web": {}}
both = Elsewhere(None, listed)
assert both.named({"name": "acme/web"}, "https://github.com/acme/orders/pull/7") == ([], ["acme/orders#7"]), "a link means its own server"
assert both.named({"name": "acme/web"}, "acme/orders#7")[0] == [("ghe.acme.example/acme/orders", 7)]
listed["acme/orders"] = {}
assert both.named({"name": "acme/web"}, "acme/orders#7")[0] == [("acme/orders", 7)], "the exact name wins"
gone = hosts.get({"name": "acme/orders", "connection": "old@github.com"})
assert not gone.features.pulls and hosts.get({"name": "git.acme.example/a/b"}).name == "git.acme.example"

place = Path(tempfile.mkdtemp())
settings.save({"guided": True, "repos": [{"name": "acme/orders"}]}, place / "config.json")
app, said = Service(Store(place / "s.sqlite"), place, place / "config.json", str(folder)), []
app.pulls.refresh = app.pulls.emit_prs = lambda *_: None
add = lambda text: app.options.settings({"action": "add", "repo": "", "key": "", "value": text, "open_repo": "", "open_number": 0}, said.append)
add("acme/orders"); assert "connection" not in json.dumps(settings.read(app.repos.config)), "the first connection is never written"
add("rr-home/notes"); add("git@code:tools/build.git"); add("rr-home/notes")
kept = settings.read(app.repos.config)
assert kept["repos"][1:] == [{"name": "rr-home/notes", "connection": "rr-home@github.com"}, {"name": work.name, "connection": "rr-work@ghe.acme.example"}]
assert kept["connections"] == [{"service": "github", "server": "github.com", "account": "rr-home"}, {"service": "github", "server": "ghe.acme.example", "account": "rr-work"}] and "secret" not in json.dumps(kept)
told = {o["id"]: o["repos"] for o in [e for e in said if e["type"] == "origins"][-1]["origins"]}
assert told == {"github.com": ["acme/orders"], "rr-home@github.com": ["rr-home/notes"], "rr-work@ghe.acme.example": [work.name]}
refused(lambda: add("orders"), "OWNER/NAME")

for key in [key for key in hosts.CONNECTIONS if key != "github.com"]:
    del hosts.CONNECTIONS[key]
app.repos.load()
assert hosts.get(app.repos["rr-home/notes"]).connection.account == "rr-home", "the config file brings the connections back"
refused(lambda: hosts.connect({"connections": [{"service": "github", "server": "-x"}]}), "not one that BReview knows")
refused(lambda: hosts.connect({"connections": [{"server": "ghe.acme.example"}]}), "needs a service")

NAMES["github-home"], visitor = "github.com", Path(tempfile.mkdtemp())
settings.save({}, visitor / "config.json")
git("remote", "remove", "upstream"); git("remote", "set-url", "origin", "git@github-home:rr-home/notes.git")
app = Service(Store(visitor / "s.sqlite"), visitor, visitor / "config.json", str(folder), "rr-home/notes#3")
app.repos.visit_folder()
assert app.repos["rr-home/notes"]["connection"] == "rr-home@github.com" and settings.read(app.repos.config) == {}, "a visit is not saved"

there = remotes.read("git@github-home:acme/orders.git")
state = lambda text, worked=False: steps.told(there, worked, text)
assert state("", True)["state"] == "done"
assert state("Host key verification failed.")["command"] == "ssh -T git@github-home"
changed = state("@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.")
assert changed["state"] == "failed" and not changed["command"], "a changed fingerprint never comes with a command to connect"
assert "VPN" in state("ssh: Could not resolve hostname x")["text"] and "did not accept" in state("git@x: Permission denied (publickey).")["text"]
locked = state(f"debug1: Server accepts key: {Path.home()}/.ssh/id work ED25519 SHA256:abc agent\ngit@x: Permission denied (publickey).")
assert locked["command"] == f"{platforms.here().unlock} ~/.ssh/id\\ work" and "cannot read acme/orders" in state("ERROR: Repository not found.")["text"]
assert "-p 7999 git@code" in steps.told(remotes.read("ssh://git@code:7999/a/b"), False, "Host key verification failed.")["command"]

ran, plain = [], subprocess.run
subprocess.run = lambda command, **more: ran.append((command, more["env"])) or subprocess.CompletedProcess(command, 0, b"", b"")
git_config = steps.ssh(there, None)
subprocess.run = plain
assert git_config["state"] == "done" and ran[-1][0] == ["git", "ls-remote", "--", there.url, "HEAD"]
assert all(words in ran[-1][1]["GIT_SSH_COMMAND"] for words in ("BatchMode=yes", "StrictHostKeyChecking=yes", "UpdateHostKeys=no"))

mine = GitHub()
mine.setup_steps = lambda: [{"title": "Sign in", "about": "Do it", "command": "c", "check": lambda: signed, "link": ""}]
signed = True
assert [s["state"] for s in steps.listing(mine, {"name": "acme/orders"})] == ["done"] * 3 and steps.listing(mine, {"name": "acme/orders"})[-1]["text"] == "Read 0 open pull requests in acme/orders."
assert steps.listing(mine, None)[-1]["state"] == "todo"
signed = False
assert [s["state"] for s in steps.listing(mine, {"name": "acme/orders"})] == ["done", "todo", "todo"]
found = hosts.CONNECTIONS["rr-home@github.com"]
assert remote_of({"name": "rr-home/notes", "path": str(folder)}, found).host == "github-home" and remote_of({"name": "rr-home/other", "path": str(folder)}, found) is None
localgit.run = real
