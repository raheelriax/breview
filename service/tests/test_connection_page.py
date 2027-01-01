"""The Connections page: every connection, its steps, and what can be done with it."""
import subprocess, tempfile
from pathlib import Path

import hosts, localgit
from api.service import Service
from config import settings
from hosts.github import GitHub
from notes.store import Store
from tests import helpers

SIGNED = {"github.com": ["rr-acme", "rr-home"], "ghe.acme.example": []}
real_run, plain, copied = localgit.run, subprocess.run, []


def run(*command, **more):
    if command[:2] == ("ssh", "-G"):
        return f"hostname {'github.com' if command[-1] == 'github-work' else command[-1]}\nidentityfile {place}/id_test\n"
    assert command[0] != "gh", command
    return real_run(*command, **more)


def clip(command, **more):
    if command[0] in ("pbcopy", "open"):
        copied.append(more.get("input", b"").decode() or command[1])
        return subprocess.CompletedProcess(command, 0, b"", b"")
    if command[:2] == ["git", "ls-remote"]:
        return subprocess.CompletedProcess(command, refused, b"", b"git@x: Permission denied (publickey).")
    return plain(command, **more)


place, refused = Path(tempfile.mkdtemp()), 0
folder = place / "orders"
plain(["git", "init", "-q", folder], check=True)
plain(["git", "-C", folder, "remote", "add", "origin", "git@github-work:acme/orders.git"], check=True)
settings.save({"guided": True, "connections": [{"service": "github", "server": "github.com", "account": "rr-home"}],
               "repos": [{"name": "acme/orders", "path": str(folder)}, {"name": "rr-home/notes", "connection": "rr-home@github.com"},
                         {"name": "git.acme.example/acme/payments", "service": "bitbucket"}, {"name": "git.old.example/acme/tools"}, {"name": "ghe.acme.example/acme/api", "service": "github"}]}, place / "config.json")
was = GitHub.accounts, GitHub.signed_in, GitHub.open_prs, GitHub.lookup
GitHub.accounts = staticmethod(lambda server: SIGNED.get(server, []))
GitHub.signed_in = lambda self: self.connection.account in SIGNED[self.connection.server] if self.connection.account else bool(SIGNED[self.connection.server])
GitHub.open_prs = lambda self, repo: [1, 2]
localgit.run, subprocess.run = run, clip
try:
    hosts.ask_accounts_again()
    app, said = Service(Store(place / "s.sqlite"), place, place / "config.json"), []

    def ask(**args):
        said.clear()
        app.connections.show(args, said.append)
        return {e["id"]: e for e in said if e["type"] == "connection" and e["state"] != "checking"}

    shown = ask()
    assert set(said[0]["ids"]) == set(shown) and [one["label"] for one in said[0]["services"]] == ["GitHub", "GitLab", "Bitbucket"] and [e["state"] for e in said[1:6]] == ["checking"] * 5, "every row is there before its answer"
    first = shown["github.com"]
    assert (first["name"], first["state"], first["text"], first["aliases"]) == ("GitHub", "done", "Connected as rr-acme", "github-work leads here.")
    assert [s["title"] for s in first["steps"]] == ["SSH access", "Install the GitHub CLI", "Sign in to GitHub", "Test"] and first["steps"][3]["text"] == "Read 2 open pull requests in acme/orders."
    assert [w["value"] for w in first["works"]] == ["Yes", "All comments together", "Yes", "Checks"] and not first["removable"] and first["spare"] == []
    assert shown["rr-home@github.com"]["text"] == "Connected as rr-home" and shown["rr-home@github.com"]["removable"]
    assert (shown["git.acme.example"]["name"], shown["git.acme.example"]["service"], shown["git.acme.example"]["state"]) == ("Other server", "", "off") and not shown["git.acme.example"]["supported"]
    assert shown["git.old.example"]["name"] == "Other server" and shown["git.old.example"]["steps"][-1]["state"] == "off" and not shown["git.old.example"]["works"]
    wanted = shown["ghe.acme.example"]
    assert (wanted["name"], wanted["state"]) == ("GitHub Enterprise", "todo") and wanted["steps"][2]["command"] == "gh auth login --hostname ghe.acme.example --git-protocol ssh --skip-ssh-key --web"

    app.connections.show({"action": "copy", "id": "ghe.acme.example", "step": 2}, said.append)
    assert copied == [wanted["steps"][2]["command"]]
    (place / "id_test.pub").write_text("ssh-ed25519 PUBLIC")
    (place / "id_test").write_text("PRIVATE")
    refused = 128
    assert ask(id="github.com")["github.com"]["state"] == "failed" and len(app.connections.steps_told) == 5
    app.connections.show({"action": "public", "id": "github.com", "step": 0}, said.append)
    assert copied[-1] == "ssh-ed25519 PUBLIC", "never the private key"
    refused = 0

    SIGNED["github.com"] = ["rr-acme"]
    out = ask(id="rr-home@github.com")["rr-home@github.com"]
    assert out["state"] == "failed" and "Your pending comments are kept" in out["text"]
    SIGNED["github.com"] = ["rr-acme", "rr-home"]

    gone = ask(action="remove", id="rr-home@github.com")
    kept = settings.read(app.repos.config)
    assert kept["connections"] == [] and "rr-home/notes" in [r["name"] for r in kept["repos"]] and not hosts.get(app.repos["rr-home/notes"]).features.pulls
    assert gone["rr-home@github.com"]["state"] == "todo" and gone["github.com"]["spare"] == ["rr-home"], "signed in is not the same as connected"
    assert gone["rr-home@github.com"]["account"] == "" and gone["rr-home@github.com"]["spare"] == ["rr-home"]
    
    def lookup(self, path):
        if self.connection.account != "rr-home":
            raise RuntimeError("not found")
        return path, True

    GitHub.lookup = lookup
    assert "was removed" in app.adding.place("rr-home/notes")["text"] and settings.read(app.repos.config)["connections"] == [], "looking does not bring it back"
    assert app.adding.place("ghe.acme.example/acme/api")["action"] == "connect"
    back = ask(action="use", server="github.com", account="rr-home")
    assert back["rr-home@github.com"]["state"] == "done" and hosts.get(app.repos["rr-home/notes"]).connection.account == "rr-home"
    for wrong in ({"action": "remove", "id": "github.com"}, {"action": "use", "server": "github.com", "account": "stranger"}):
        try:
            app.connections.show(wrong, said.append)
            raise SystemExit(f"accepted {wrong}")
        except RuntimeError:
            pass
finally:
    localgit.run, subprocess.run = real_run, plain
    GitHub.accounts, GitHub.signed_in, GitHub.open_prs, GitHub.lookup = staticmethod(was[0]), *was[1:]
