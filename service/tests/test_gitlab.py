"""GitLab: what its answers become, and what is left there when a review does not arrive in full."""
import copy, hashlib, json, subprocess
from dataclasses import replace

import hosts, localgit
from hosts import gitlab, gitlab_review
from hosts.contract import Connection, Silent, mismatches
from tests.helpers import ON_THIS_MAC, neutral

NAME = "gitlab.acme.example/acme/tools/orders"
repo, host = {"name": NAME, "ticket": r"AB-\d+"}, gitlab.GitLab(Connection("gitlab", "gitlab.acme.example", "me"))
AT = {"oldPath": "a.ts", "newPath": "a.ts", "oldLine": None, "newLine": 3, "diffRefs": {"headSha": "h1"}}


def said(body, author="bo", position=None, system=False):
    return {"id": f"n-{body[:3]}", "url": "u", "system": system, "body": body, "createdAt": "2026-01-01T00:00:00Z", "author": author and {"username": author, "bot": author == "helper"}, "position": position}


def talk(*notes, resolvable=True, resolved=False):
    return {"id": f"d-{notes[0]['body'][:3]}", "resolvedBy": {"username": "bo"} if resolved else None, "userPermissions": {"resolveNote": True}, "resolvable": resolvable, "resolved": resolved, "notes": {"nodes": list(notes)}}


def reviewer(name, state, **more):
    return {"username": name, "mergeRequestInteraction": {"reviewState": state, **more}}


JOB = {"name": "tests", "status": "SUCCESS", "allowFailure": False, "startedAt": "2026-01-01T00:00:00Z", "duration": 52, "webPath": "/acme/tools/orders/-/jobs/1", "stage": {"name": "test"}}
END = {"hasNextPage": False, "endCursor": None}
MR = {"iid": "7", "title": "AB-1 Retry", "description": None, "author": {"username": "bo"}, "sourceBranch": "retry", "targetBranch": "main", "diffHeadSha": "h1", "userPermissions": {"createNote": True}, "state": "opened", "draft": True,
      "updatedAt": "2026-01-03T00:00:00Z", "createdAt": "2026-01-01T00:00:00Z", "webUrl": "https://gitlab.acme.example/acme/tools/orders/-/merge_requests/7", "approved": True, "approvalsLeft": 0,
      "approvedBy": {"nodes": []}, "reviewers": {"nodes": [reviewer("me", "UNREVIEWED", approvedAt=None, updatedAt="2026-01-02T00:00:00Z")]}, "diffStatsSummary": {"additions": 2, "deletions": 1},
      "conflicts": False, "detailedMergeStatus": "NOT_APPROVED", "labels": {"nodes": [{"title": "bug", "color": "#d73a4a"}]}, "mergeCommitSha": None, "diffStats": [{"path": "a.ts"}],
      "headPipeline": {"detailedStatus": {"detailsPath": "/acme/tools/orders/-/pipelines/1"}, "jobs": {"pageInfo": END, "nodes": [JOB]}}, "commits": {"nodes": [{"title": "one", "committedDate": "2026-01-02T12:00:00+00:00"}]},
      "discussions": {"pageInfo": END, "nodes": [
          talk(said("added 1 commit", system=True), resolvable=False), talk(said("Looks good"), resolvable=False), talk(said("Why?", None, AT), said("Because", "me")),
          talk(said("Old\n```suggestion:-1+0\nx\n```\n\\/merge", "me", {**AT, "oldLine": 2, "newLine": None}), resolved=True), talk(said("Gone", "bo", {**AT, "diffRefs": {"headSha": "h0"}}))]}}
asked, real = [], localgit.run


def answers(*command, env=None, **_):
    words = " ".join(map(str, command)) + " "
    asked.append((words, env))
    if "graphql" in words:
        pulls = {"pageInfo": END, "nodes": [MR]}
        return json.dumps({"data": {"currentUser": {"username": "me"}, "project": {**{key: pulls for key in ("mergeRequests", "live", "before", "asked", "approved")}, "mergeRequest": MR}}})
    if "raw_diffs" in words:
        return "+one"
    if "api user " in words:
        return json.dumps({"username": "me"})
    if "projects/acme%2Ftools%2Forders " in words:
        return json.dumps({"path_with_namespace": "acme/tools/orders", "visibility": "internal"})
    raise RuntimeError("glab: 404 Not found (HTTP 404)")


localgit.run = answers
assert mismatches(gitlab.GitLab()) == [] and not host.features.viewed and not host.features.pictures and gitlab.GitLab().features.pictures
hosts.CONNECTIONS[host.connection.id] = host
neutral(host, repo)
assert all(env["GITLAB_HOST"] == "gitlab.acme.example" for _, env in asked)
pr = host.one_pr(repo, 7)
assert (pr.head, pr.base, pr.state, pr.draft, pr.tickets, pr.size, pr.review) == ("h1", "main", "open", True, ["AB-1"], 3, ""), "approved by nobody is no approval"
threads, total = host.threads(repo, 7)
assert total == 3 and [(t.path, t.line, t.side, t.resolved, t.outdated, t.comments[0].author) for t in threads] == [("a.ts", 3, "new", False, False, "ghost"), ("a.ts", 2, "old", True, False, "me"), ("a.ts", None, "new", False, True, "bo")]
assert [(t.lines, t.resolved_by, t.may_resolve, t.may_reply) for t in threads] == [([3, 3], "", True, True), ([2, 2], "bo", True, True), ([3, 3], "", True, True)]
assert [(r.author, r.bot, r.verdict, r.body) for r in host.conversation(repo, 7)] == [("bo", False, "", "Looks good")], "threads and notes of GitLab itself are no conversation"
sent, kept = [], gitlab_review.call
now = ["me"]
gitlab_review.call = lambda _host, method, *given: {"username": now[0]} if method == "GET" else sent.append((method, *given))
host.comment(repo, 7, "/merge")
host.set_resolved(repo, 7, "gid://gitlab/Discussion/ab12", True)
now[0] = "someone"
for change in (lambda: host.comment(repo, 7, "Hi"), lambda: host.reply(repo, 7, "ab12", "Hi"), lambda: host.set_resolved(repo, 7, "ab12", False)):
    try:
        change()
        raise AssertionError("another account must not post")
    except RuntimeError as error:
        assert "signed in as someone" in str(error)
gitlab_review.call = kept
assert sent[1:] == [("PUT", "projects/acme%2Ftools%2Forders/merge_requests/7/discussions/ab12", {"resolved": True})]
assert sent[0][:2] == ("POST", "projects/acme%2Ftools%2Forders/merge_requests/7/notes") and sent[0][2]["body"] != "/merge", "a comment never runs a command of GitLab"
assert (host.description(repo, 7).author, host.description(repo, 7).body) == ("bo", "")
mine = host.own_comments(repo, 7)
assert [(c.path, c.side, c.lines, c.body) for c in mine] == [("a.ts", "old", [2], "Old\n```suggestion\nx\n```\n/merge")], "as it was before it was made safe"
assert host.overview(repo, 7)["comments"] == ["bo: Looks good"] and host.recent_prs(repo, 5, 5)[0].state == "draft"
assert hosts.parse_link("https://gitlab.acme.example/acme/tools/orders/-/merge_requests/7/diffs?x=1#note_1") == (NAME, 7) and host.parse_link("https://gitlab.acme.example.evil.example/a/b/-/merge_requests/7") is None

found, brief = host.status(repo, 7)
assert (found.phase, found.state, found.text, found.merge, found.labels[0].color, found.checks[0].note) == ("draft", "passed", "1 check passed", "clean", 0xD73A4A, "Passed in 52 s")
assert found.checks_url == "https://gitlab.acme.example/acme/tools/orders/-/pipelines/1" and host.statuses(repo) == {7: brief}
kinds = lambda **job: (lambda c: (c.kind, c.note))(gitlab.job({**JOB, **job}, "https://x", gitlab.datetime.now(gitlab.timezone.utc)))
assert kinds(status="FAILED") == ("failed", "Failed after 52 s") and kinds(status="FAILED", allowFailure=True) == ("skipped", "Failed, but it may fail")
assert kinds(status="MANUAL")[0] == "skipped" and kinds(status="PENDING", duration=None) == ("running", "Waiting to start") and kinds(status="CANCELED") == ("failed", "Cancelled")
assert replace(found, checks=[]) and gitlab.decision({**MR, "approvedBy": {"nodes": [{"username": "x"}]}}) == "approved" and gitlab.decision({**MR, "reviewers": {"nodes": [reviewer("x", "REQUESTED_CHANGES")]}}) == "changes_requested"

wait = host.waiting_for([repo])
assert len(wait) == 1 and wait[0].asked_by == "" and wait[0].asked_at == gitlab.stamp("2026-01-02T00:00:00Z") and host.my_reviews([repo]) == []
MR["reviewers"]["nodes"] = [reviewer("me", "REQUESTED_CHANGES", approvedAt=None, updatedAt="2026-01-02T00:00:00Z")]
review = host.reviewed_by([repo], "me", 0, True)
assert host.waiting_for([repo]) == [] and [(r.decision, r.commits) for r in review] == [("CHANGES_REQUESTED", 1)], "one commit came after the review"
assert host.reviewed_by([repo], "bo", 0, True) == [], "not your own"

localgit.run = lambda *_, **__: (_ for _ in ()).throw(RuntimeError("dial tcp: lookup gitlab.acme.example: no such host"))
try:
    host.lookup("acme/tools/orders")
    raise AssertionError("no answer says nothing about the repository")
except Silent:
    pass
for wrong in ("orders", "a/../b", "https://evil.example/a"):
    try:
        host.lookup(wrong)
        raise AssertionError(wrong)
    except RuntimeError as error:
        assert "is not a repository" in str(error)

tried = []


def signed(*command, env, **_):
    tried.append(command)
    assert not set(env) & set(gitlab.TOKENS), "a token of the environment would go to every server"
    if command[1] == "config":
        return "me\n" if command[-1] == "gitlab.acme.example" else "\n"
    return json.dumps({"username": "me"})


gitlab.os.environ["GITLAB_TOKEN"] = "secret"
localgit.run = signed
accounts, _ = ON_THIS_MAC
assert accounts("gitlab.acme.example") == ["me"] and accounts("git.new.example") == [] and [c[1] for c in tried] == ["config", "api", "config"], "a server without an account is never asked"
del gitlab.os.environ["GITLAB_TOKEN"]
localgit.run = real

safe, back = gitlab_review.safe, gitlab_review.neutral
for text in ("/merge", "  /approve now", "Fine\r\n/close", "```\n/merge\n```", "```js\nx\n````\n/merge", "``` a`b\n/merge", "~~~\n```\n~~~\n/merge", "```\nnever closed\n/merge"):
    assert not any(line.lstrip(" ").startswith("/") for line in safe(text).split("\n")), text
    assert back(safe(text)) == text.replace("\r\n", "\n"), text
assert safe("```\n/node_modules\n/usr/bin\n```") == "```\n/node_modules\n/usr/bin\n```" and safe("a /merge b") == "a /merge b"
assert safe("Try\n```suggestion\nx\n```", 2) == "Try\n```suggestion:-2+0\nx\n```"


class Server:
    """Keeps drafts like GitLab does."""

    def __init__(self, **odd):
        self.drafts, self.sent, self.published, self.approved, self.verdict, self.odd, self.next = [], [], [], [], "UNREVIEWED", odd, 1

    def state(self):
        return {"webUrl": "u", "diffHeadSha": "h1", "diffRefs": {"baseSha": "b", "headSha": "h1", "startSha": "s"}, "userPermissions": {"canApprove": self.odd.get("may", True)},
                "approvedBy": {"nodes": [{"username": one} for one in self.approved]}, "reviewers": {"nodes": [reviewer("me", self.verdict)]}}

    def run(self, command, input=None, env=None, **_):
        method, address, body = command[command.index("--method") + 1], command[2], json.loads(input or b"null")
        assert env["GITLAB_HOST"] == "gitlab.acme.example" and address.startswith("projects/acme%2Ftools%2Forders/merge_requests/7/")
        self.sent.append((method, address.rsplit("/7/", 1)[1], body))
        step = {"bulk_publish": "publish", "approve": "approve", "notes": "summary"}.get(address.rsplit("/", 1)[1], method)
        refuse = self.odd.get(step)
        if step == "POST" and refuse and refuse not in body["note"]:
            refuse = None
        if refuse == "late":
            raise subprocess.TimeoutExpired("glab", 60)
        if refuse:
            return subprocess.CompletedProcess(command, 1, b"{}", b"glab: 400 Bad request (HTTP 400)")
        reply = None
        if step == "GET":
            reply = self.drafts
        elif step == "POST":
            reply = {"id": self.next, **body}
            self.drafts.append(reply); self.next += 1
        elif step == "DELETE":
            self.drafts = [d for d in self.drafts if str(d["id"]) != address.rsplit("/", 1)[1]]
        elif step == "publish":
            stays = [d for d in self.drafts if self.odd.get("keeps", "\0") in d["note"]]
            self.published, self.drafts = [d for d in self.drafts if d not in stays], stays
            self.verdict = {"requested_changes": "REQUESTED_CHANGES", "reviewed": "REVIEWED"}[body["reviewer_state"]] if not self.odd.get("downgrades") else "REVIEWED"
        elif step == "approve":
            self.approved.append("me")
        return subprocess.CompletedProcess(command, 0, json.dumps(reply).encode() if reply is not None else b"", b"")


def place(kind, old, new):
    return {"kind": kind, "old": old, "new": new}


COMMENTS = [{"draft_id": 1, "path": "a.ts", "from": "was.ts", "side": "new", "first": 2, "last": 3, "start": place("ctx", 2, 2), "end": place("add", 4, 3), "body": "first\n/merge"},
            {"draft_id": 2, "path": "a.ts", "from": "was.ts", "side": "old", "first": 3, "last": 3, "start": place("del", 3, 3), "end": place("del", 3, 3), "body": "second"}]


def post(server, verdict="comment", comments=COMMENTS, body="Sum", head="h1", folded=(), replies=()):
    was = subprocess.run
    subprocess.run = server.run
    host.api = lambda *_, **__: json.dumps({"data": {"currentUser": {"username": server.odd.get("me", "me")}, "project": {"mergeRequest": copy.deepcopy(server.state())}}})
    try:
        return host.submit(repo, 7, {"head": head, "verdict": verdict, "body": body, "comments": comments, "folded": list(folded), "replies": list(replies)})
    finally:
        subprocess.run = was
        del host.api


server = Server()
done = post(server, "approve", folded=[9])
assert done.comments == {1: "posted", 2: "posted", 9: "posted"} and (done.body, done.verdict, done.error, done.url) == ("posted", "posted", "", "u")
assert [(method, step) for method, step, _ in server.sent] == [("GET", "draft_notes"), *[("POST", "draft_notes")] * 2, ("POST", "draft_notes/bulk_publish"), ("GET", "draft_notes"), ("POST", "notes"), ("POST", "approve")]
assert server.sent[-2][2] == {"body": "Sum"}, "a summary is no thread that someone has to resolve"
assert server.sent[-1][2] == {"sha": "h1"}, "an approval is for the commit that was read"
spot, code = server.published[0]["position"], hashlib.sha1(b"a.ts").hexdigest()
assert server.published[0]["note"] == "first\n\\/merge" and (spot["old_path"], spot["new_path"], spot["new_line"], spot.get("old_line")) == ("was.ts", "a.ts", 3, None)
assert spot["line_range"] == {"start": {"line_code": f"{code}_2_2", "type": None, "old_line": 2, "new_line": 2}, "end": {"line_code": f"{code}_4_3", "type": "new", "old_line": None, "new_line": 3}}
other = server.published[1]["position"]
assert other["old_line"] == 3 and "new_line" not in other and "line_range" not in other

server = Server()
said = dict(comments=COMMENTS[:1], body="", replies=[{"draft_id": 5, "thread": "gid://gitlab/Discussion/ab12", "body": "/close"}])
done = post(server, **said)
assert done.comments == {1: "posted", 5: "posted"} and server.sent[2][2] == {"note": "\\/close", "in_reply_to_discussion_id": "ab12"}
server = Server(POST="close")
assert set(post(server, **said).comments.values()) == {"failed"} and server.drafts == [] == server.published

bare = Server()
assert post(bare, "approve", [], "").verdict == "posted" and [step for _, step, _ in bare.sent] == ["draft_notes", "approve"]
for odd in ({"POST": "second"}, {"publish": "no"}):
    server = Server(**odd)
    done = post(server, "approve")
    assert {*done.comments.values(), done.body, done.verdict} == {"failed"} and server.drafts == [] == server.published and not server.approved, "nothing arrives and nothing is left there"
assert "a.ts, line 3: 400 Bad request" in post(Server(POST="second")).error
server = Server(publish="late")
done = post(server, "approve")
assert {*done.comments.values(), done.verdict} == {"unknown"} and "may still have" in done.error and not server.approved
server = Server(keeps="second")
done = post(server, "approve")
assert done.comments == {1: "posted", 2: "failed"} and done.verdict == "failed" and not server.approved and server.drafts == [], "GitLab leaves a comment out without a word"
assert done.body == "failed" and "notes" not in [step for _, step, _ in server.sent], "no summary without all comments"
for how, outcome, words in (("no", "failed", "did not accept your summary"), ("late", "unknown", "may still have received your summary")):
    server = Server(summary=how)
    done = post(server, "approve", folded=[9])
    assert done.comments == {1: "posted", 2: "posted", 9: outcome} and (done.body, done.verdict) == (outcome, "failed") and words in done.error and not server.approved
only = Server()
assert post(only, comments=[]).body == "posted" and [step for _, step, _ in only.sent] == ["draft_notes", "draft_notes/bulk_publish", "notes"] and only.verdict == "REVIEWED"
server = Server(approve="no")
done = post(server, "approve")
assert set(done.comments.values()) == {"posted"} and done.verdict == "failed" and "did not accept your approval" in done.error
assert post(Server(), "request_changes").verdict == "posted"
done = post(Server(downgrades=True), "request_changes")
assert done.verdict == "failed" and "did not accept your request for changes" in done.error, "GitLab turns it into a plain review without a word"

own = Server()
own.drafts = [{"id": 50, "note": "written on GitLab"}]
for server, given, words in ((own, {}, "pending comments on GitLab itself"), (Server(), {"head": "h0"}, "New commits were pushed"), (Server(me="other"), {}, "signed in as other now"), (Server(may=False), {"verdict": "approve"}, "does not let me approve")):
    try:
        post(server, **given)
        raise AssertionError(words)
    except RuntimeError as error:
        assert words in str(error), error
    assert not [method for method, _, _ in server.sent if method != "GET"], "refused before anything was sent"
assert own.drafts and post(Server(may=False)).verdict == "posted"
late = Server(POST="second")
arrives = late.run


def meanwhile(command, **more):
    if "POST" in command and not [d for d in late.drafts if d["id"] == 90]:
        late.drafts.append({"id": 90, "note": "typed in the browser"})
    return arrives(command, **more)


late.run = meanwhile
post(late)
assert [d["id"] for d in late.drafts] == [90], "only this review's own drafts are taken back"
