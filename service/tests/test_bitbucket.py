"""Bitbucket: what its answers become, what arrives when a review stops halfway, and where the token is."""
import base64, http.server, json, re, subprocess, tempfile, threading
from datetime import date, timedelta
from pathlib import Path

import hosts, platforms
from api.service import Service
from config import settings
from hosts import bitbucket, steps, tokens
from platforms.macos import MacOS
from hosts.contract import Connection, Silent, mismatches
from notes.store import Store
from tests.helpers import IN_KEYCHAIN, neutral

repo, host = {"name": "bitbucket.org/acme/orders", "ticket": r"AB-\d+"}, bitbucket.Bitbucket(Connection("bitbucket", "bitbucket.org", "rr-acme"))
ME, BO = {"uuid": "{me}", "nickname": "Rae R", "username": "rr-acme"}, {"uuid": "{bo}", "nickname": "Bo"}
HEAD, OTHER = "a" * 40, "b" * 40
keychain, ran, plain = {}, [], subprocess.run



def refused(work, words):
    try:
        work()
    except (RuntimeError, ValueError) as error:
        assert words in str(error), error
        return
    raise AssertionError(words)


def security(command, input="", **more):
    if command[0] != "security":
        return plain(command, input=input or None, **more)
    ran.append(command)
    if command[1] == "-i":
        found = re.fullmatch(r'add-generic-password -U -s "(.*)" -a "(.*)" -w "(.*)"\n', input)
        keychain[found[2]] = found[3]
        return subprocess.CompletedProcess(command, 0, "", "")
    server = command[command.index("-a") + 1]
    if command[1] == "delete-generic-password":
        keychain.pop(server, None)
    return subprocess.CompletedProcess(command, 0 if server in keychain else 44, keychain.get(server, "") + "\n", "")


subprocess.run, hosts.Bitbucket.accounts = security, staticmethod(IN_KEYCHAIN)
mac = MacOS()
platforms.here = lambda: mac
soon = (date.today() + timedelta(days=6)).isoformat()
tokens.keep("bitbucket.org", "rr-acme", {"email": "rr@acme.example", "token": "SECRET-1", "expires": soon})
tokens.keep("bitbucket.org", "rr-home", {"email": "home@acme.example", "token": "SECRET-2", "expires": ""})
assert "SECRET" not in str(ran) and base64.b64encode(b"SECRET-1").decode() not in str(ran), "a token is never on a command line"
assert host.secret()["token"] == "SECRET-1" and host.token_state() == ("attention", "The token expires in 6 days.")
tokens.forget("bitbucket.org", "rr-home")
assert list(tokens.kept("bitbucket.org")) == ["rr-acme"]
assert "SECRET" not in str(host.git_options(repo)) and host.env()["BREVIEW_TOKEN"] == "SECRET-1"
helper = plain(["sh", "-c", f"{bitbucket.HELPER[1:]} get"], capture_output=True, text=True, env=host.env()).stdout
assert helper == "username=x-bitbucket-api-token-auth\npassword=SECRET-1\n"
assert [tokens.expiry(text) for text in ("", "30 Jun 2099", "2099-06-30", " 30  June 2099 ")] == ["", *["2099-06-30"] * 3]
refused(lambda: tokens.expiry("soon"), "such as 30 Jun 2027")
refused(lambda: tokens.expiry("1 Jan 2020"), "has passed")


def said(number, body, user=BO, **more):
    return {"id": number, "content": {"raw": body}, "user": user, "deleted": False, "pending": False, "created_on": "2026-01-01T00:00:00+00:00", **more}


def part(user, state=None, when="2026-01-02T00:00:00+00:00"):
    return {"user": user, "state": state, "participated_on": when, "role": "REVIEWER"}


COMMENTS = [said(1, "Why?", inline={"path": "a.ts", "to": 3, "from": None}), said(2, "Because", ME, parent={"id": 1}), said(3, "Old", ME, inline={"path": "a.ts", "to": None, "from": 2}, resolution={"type": "x", "user": BO}),
            said(4, "", deleted=True), said(5, "Looks good"), said(6, "", deleted=True, inline={"path": "b.ts", "to": 1}), said(7, "An answer", parent={"id": 6}), said(8, "Not sent", ME, pending=True)]
PR = {"id": 7, "title": "AB-1 Retry", "description": None, "author": BO, "state": "OPEN", "draft": False, "source": {"branch": {"name": "retry"}, "commit": {"hash": HEAD[:12]}}, "destination": {"branch": {"name": "main"}},
      "updated_on": "2026-01-03T00:00:00+00:00", "created_on": "2026-01-01T00:00:00+00:00", "links": {"html": {"href": "https://bitbucket.org/acme/orders/pull-requests/7"}}, "merge_commit": None,
      "participants": [part(ME)], "reviewers": [ME]}
BUILD = {"key": "k", "name": "tests", "state": "SUCCESSFUL", "created_on": "2026-01-01T00:00:00+00:00", "updated_on": "2026-01-01T00:00:52+00:00", "url": "https://ci.acme.example/1"}


class Server:
    """Takes comments like Bitbucket does. odd says for a word in a request what goes wrong."""

    def __init__(self, **odd):
        self.odd, self.sent, self.heads = odd, [], [HEAD]

    def __call__(self, method, address, sign_in, body=None, timeout=30):
        assert sign_in == ("rr@acme.example", "SECRET-1") and address.startswith(bitbucket.API)
        path = address.removeprefix(f"{bitbucket.API}/").split("?")[0].removeprefix("repositories/acme/orders")
        if method == "DELETE":
            self.sent.append((method, path))
            return ""
        if method == "POST":
            wrong = next((what for word, what in self.odd.items() if word in json.dumps(body) + path), None)
            if wrong == "late":
                raise Silent("Bitbucket did not answer")
            if wrong:
                raise bitbucket.Refused("No (HTTP 400)")
            self.sent.append((path.rsplit("/", 1)[1], body))
            return "{}"
        many = {"/pullrequests": [PR], "/pullrequests/7/comments": COMMENTS, "/pullrequests/7/statuses": [BUILD], "/pullrequests/7/diffstat": [{"new": {"path": "a.ts"}, "old": None}],
                "/pullrequests/7/commits": [{"message": "one\n\nmore", "date": "2026-01-02T12:00:00+00:00"}], "/pullrequests/7/conflicts": []}
        if path in many:
            return json.dumps({"values": many[path]})
        if path == "/pullrequests/7/diff":
            return "+one"
        if path.startswith("/commit/"):
            return json.dumps({"hash": next(h for h in (HEAD, OTHER) if h.startswith(path.rsplit("/", 1)[1]))})
        if path == "/pullrequests/7":
            head = self.heads.pop(0) if len(self.heads) > 1 else self.heads[0]
            return json.dumps({**PR, "source": {**PR["source"], "commit": {"hash": head[:12]}}})
        if path in ("", "user"):
            return json.dumps(ME if path else {"full_name": "acme/orders", "is_private": True})
        raise bitbucket.Refused("Not found (HTTP 404)")


real_call, bitbucket.call = bitbucket.call, Server()
assert mismatches(host) == []
hosts.CONNECTIONS[host.connection.id] = host
neutral(host, repo)
threads, total = host.threads(repo, 7)
assert total == 3 and [(t.path, t.line, t.side, t.resolved, [c.author for c in t.comments]) for t in threads] == [("a.ts", 3, "new", False, ["Bo", "Rae R"]), ("a.ts", 2, "old", True, ["Rae R"]), ("b.ts", 1, "new", False, ["Bo", "Bo"])]
assert threads[2].comments[0].body == "This comment was deleted." and [(c.path, c.side, c.lines) for c in host.own_comments(repo, 7)] == [("a.ts", "old", [2])]
assert [(t.id, t.lines, t.resolved_by, t.may_resolve, t.may_reply) for t in threads] == [("1", [3, 3], "", True, True), ("3", [2, 2], "Bo", True, True), ("6", [1, 1], "", False, False)]
moved = bitbucket.thread([said(9, "Gone", inline={"path": "a.ts", "to": 9, "from": None, "start_to": 7, "outdated": True})])
assert (moved.line, moved.lines, moved.outdated) == (None, [7, 9], True)
assert [(r.author, r.verdict, r.body) for r in host.conversation(repo, 7)] == [("Bo", "", "Looks good")] and host.description(repo, 7).body == ""
assert host.overview(repo, 7)["comments"] == ["Bo: Looks good"]
found, seen = host.status(repo, 7)
assert (found.state, found.text, found.merge, found.checks[0].note, found.review) == ("passed", "1 check passed", "clean", "Passed in 52 s", "") and host.statuses(repo) == {}
assert hosts.parse_link("https://bitbucket.org/acme/orders/pull-requests/7/diff#x") == (repo["name"], 7) and host.parse_link("https://bitbucket.org.evil.example/acme/orders/pull-requests/7") is None
assert host.head_ref(7, HEAD) == HEAD and host.head_ref(7, HEAD[:12]) == ""
refused(lambda: host.patch("x", repo, host.one_pr(repo, 7).__class__(**{**host.one_pr(repo, 7).__dict__, "head": HEAD[:12]})), "source branch no longer exists")
assert [r.pr.number for r in host.waiting_for([repo])] == [7] and [(r.decision, r.commits) for r in host.reviewed_by([repo], "Rae R", 0, True)] == [("COMMENTED", 1)]
PR["participants"] = [part(ME, "changes_requested")]
assert [(r.author, r.verdict) for r in host.conversation(repo, 7)] == [("Bo", ""), ("Rae R", "changes_requested")]
host.set_resolved(repo, 7, "1", True)
host.set_resolved(repo, 7, "1", False)
host.comment(repo, 7, "Good")
host.reply(repo, 7, "1", "Yes")
assert bitbucket.call.sent == [("resolve", None), ("DELETE", "/pullrequests/7/comments/1/resolve"), ("comments", {"content": {"raw": "Good"}}), ("comments", {"content": {"raw": "Yes"}, "parent": {"id": 1}})]
refused(lambda: host.set_resolved(repo, 7, "1/../2", True), "invalid literal")
assert host.waiting_for([repo]) == [] and host.my_reviews([repo])[0].decision == "CHANGES_REQUESTED" and host.one_pr(repo, 7).review == "changes_requested"
for wrong in ("orders", "../orders", "a/b/c", "https://evil.example/a"):
    refused(lambda: host.lookup(wrong), "is not a repository")

GIVEN = [{"draft_id": 1, "path": "a.ts", "side": "new", "first": 2, "last": 3, "body": "first"}, {"draft_id": 2, "path": "a.ts", "side": "old", "first": 3, "last": 3, "body": "second"},
         {"draft_id": 3, "path": "a.ts", "side": "new", "first": 9, "last": 9, "body": "third"}]


def post(server, verdict="approve", head=HEAD, **more):
    bitbucket.call = server
    return host.submit(repo, 7, {"head": head, "verdict": verdict, "body": "Sum", "comments": GIVEN, "folded": [9], **more})


server = Server()
done = post(server)
assert done.comments == {1: "posted", 2: "posted", 3: "posted", 9: "posted"} and (done.body, done.verdict, done.error) == ("posted", "posted", "")
assert [what for what, _ in server.sent] == ["comments"] * 4 + ["approve"], "the verdict goes last"
assert server.sent[0][1]["inline"] == {"path": "a.ts", "to": 3, "start_to": 2} and server.sent[1][1]["inline"] == {"path": "a.ts", "from": 3}
server = Server(second="no")
done = post(server)
assert done.comments == {1: "posted", 2: "failed", 3: "posted", 9: "failed"} and (done.body, done.verdict) == ("failed", "failed") and "a.ts, line 3: No" in done.error
assert [what for what, _ in server.sent] == ["comments"] * 2, "no summary and no approval without all comments"
server = Server(second="late")
done = post(server)
assert done.comments == {1: "posted", 2: "unknown", 3: "failed", 9: "failed"} and done.verdict == "failed" and len(server.sent) == 1, "nothing more is sent after a lost answer"
done = post(Server(approve="no"))
assert set(done.comments.values()) == {"posted"} and done.verdict == "failed" and "but not your verdict" in done.error
server = Server()
server.heads = [HEAD, OTHER]
done = post(server)
assert done.verdict == "failed" and "new commits were pushed" in done.error and "approve" not in [what for what, _ in server.sent], "an approval is never for code that was not read"
server = Server()
refused(lambda: post(server, head=OTHER), "New commits were pushed")
assert not server.sent
server = Server()
assert post(server, "request_changes", body="", comments=[], folded=[]).body == "skipped" and [what for what, _ in server.sent] == ["request-changes"]
assert post(Server(), "comment").verdict == "posted"
REPLIES = [{"draft_id": 5, "thread": "1", "body": "fifth"}, {"draft_id": 6, "thread": "3", "body": "sixth"}]
server = Server()
done = post(server, comments=GIVEN[:1], folded=[], replies=REPLIES)
assert done.comments == {1: "posted", 5: "posted", 6: "posted"} and [(body or {}).get("parent") for _, body in server.sent] == [None, {"id": 1}, {"id": 3}, None, None]
server = Server(fifth="no")
done = post(server, comments=[], folded=[], replies=REPLIES)
assert done.comments == {5: "failed", 6: "posted"} and (done.body, done.verdict) == ("failed", "failed") and "A reply: No" in done.error and len(server.sent) == 1
server = Server(fifth="late")
done = post(server, comments=[], folded=[], replies=REPLIES)
assert done.comments == {5: "unknown", 6: "failed"} and done.verdict == "failed" and not server.sent

bitbucket.call = Server()
bitbucket.call.__class__ = type("Any", (Server,), {"__call__": lambda self, method, address, sign_in, *_, **__: json.dumps(ME)})
assert bitbucket.Bitbucket.sign_in("bitbucket.org", {"email": " rr@acme.example ", "token": "SECRET-3\n", "expires": ""}) == "rr-acme" and host.secret()["token"] == "SECRET-3"
refused(lambda: bitbucket.Bitbucket.sign_in("bitbucket.org", {"email": "", "token": "x"}), "Type your email")
place = Path(tempfile.mkdtemp())
settings.save({"repos": [{"name": repo["name"]}]}, place / "config.json")
hosts.CONNECTIONS.pop(host.connection.id, None)
app, told = Service(Store(place / "s.sqlite"), place, place / "config.json"), []
app.connections.show({"action": "sign_in", "server": "bitbucket.org", "email": "rr@acme.example", "token": "SECRET-4", "expires": "soon"}, told.append)
assert told == [{"type": "connection_signed", "id": "", "text": "Type a date, such as 30 Jun 2027."}] and host.secret()["token"] == "SECRET-3"
told.clear()
app.connections.show({"action": "sign_in", "server": "bitbucket.org", "email": "rr@acme.example", "token": "SECRET-4", "expires": ""}, told.append)
assert told[0] == {"type": "connection_signed", "id": "rr-acme@bitbucket.org", "text": ""} and "SECRET" not in json.dumps(told)
assert [one["account"] for one in settings.read(app.repos.config)["connections"]] == ["rr-acme"] and not [f for f in place.rglob("*") if f.is_file() and b"SECRET" in f.read_bytes()]
assert hosts.get(app.repos[repo["name"]]).connection.account == "rr-acme"
listed = steps.listing(host, None)
assert [(s["title"], s["state"], s["form"]) for s in listed] == [("Create an API token", "done", ""), ("Add the token", "done", "token"), ("Test", "todo", "")] and "SECRET" not in str(listed)
host.sign_out()
assert not keychain and steps.listing(host, None)[1]["text"] == "You are signed out. Your pending comments are kept."
assert hosts.chosen("bitbucket") == "datacenter" and hosts.Bitbucket.accounts("git.acme.example") == [] and "Bitbucket" not in [one["label"] for one in hosts.choices()]


class Away(http.server.BaseHTTPRequestHandler):
    got = []

    def do_GET(self):
        self.got.append((self.path, self.headers.get("Authorization")))
        if self.path.startswith("/2.0/away"):
            self.send_response(302); self.send_header("Location", f"http://localhost:{self.server.server_port}/stolen"); self.send_header("Content-Length", "0"); self.end_headers()
            return
        code = int(self.path.rsplit("/", 1)[1])
        said = json.dumps({"error": {"message": "Nope", "detail": {"required": ["write:pullrequest:bitbucket"]}}}).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(said))); self.end_headers(); self.wfile.write(said)

    def log_message(self, *_):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Away)
threading.Thread(target=web.serve_forever, daemon=True).start()
bitbucket.API = f"http://127.0.0.1:{web.server_port}/2.0"
ask = lambda path: real_call("GET", f"{bitbucket.API}/{path}", ("e", "t"))
refused(lambda: ask("away"), "another server")
assert [path for path, _ in Away.got] == ["/2.0/away"], "the token does not follow to another server"
refused(lambda: ask("401"), "Use the email of your Atlassian account")
refused(lambda: ask("403"), "The token needs write:pullrequest:bitbucket. Create a new token with all four scopes.")
refused(lambda: ask("503"), "has a problem right now")
refused(lambda: real_call("GET", "https://evil.example/2.0/x", ("e", "t")), "another server")
web.shutdown()
subprocess.run = plain
