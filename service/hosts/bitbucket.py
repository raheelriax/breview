"""Bitbucket Cloud, through its API. BReview keeps the token itself, because Bitbucket has no tool of its own that does."""
import base64, json, os, re, socket, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from urllib.parse import quote, urlencode, urlsplit

import platforms
from hosts import tokens
from hosts.answers import Check, Comment, Description, OwnComment, PullRequest, RecentPull, Remark, Review, ReviewRequest, ReviewResult, Seen, Status, Thread
from hosts.contract import Connection, Features, Origin, Silent
from hosts.shared import spent, stamp, tickets, told

HOME, API = "bitbucket.org", "https://api.bitbucket.org/2.0"
PATH = re.compile(r"(?!\.\.?/)[A-Za-z0-9_.-]+/(?!\.\.?$)[A-Za-z0-9_.-]+")
LINK = re.compile(r"/([^/?#]+/[^/?#]+)/pull-requests/(\d+)(?:[/?#]|$)")
STATES = {"OPEN": "open", "MERGED": "merged", "DECLINED": "closed", "SUPERSEDED": "closed"}
KINDS = {"SUCCESSFUL": "passed", "FAILED": "failed", "INPROGRESS": "running", "STOPPED": "failed"}
SCOPES = "read:user:bitbucket read:repository:bitbucket read:pullrequest:bitbucket write:pullrequest:bitbucket"
TOKENS = "https://id.atlassian.com/manage-profile/security/api-tokens"
PEOPLE = "+values.participants,+values.reviewers"
PAGES, FULL = 20, 40
HELPER = '!f() { test "$1" = get && echo username=x-bitbucket-api-token-auth && echo "password=$BREVIEW_TOKEN"; }; f'


class Refused(RuntimeError):
    """Bitbucket answered, and nothing was changed."""


class SameServer(urllib.request.HTTPRedirectHandler):
    """The token never follows a redirect to another server."""

    def redirect_request(self, request, fp, code, message, headers, address):
        old, new = urlsplit(request.full_url), urlsplit(address)
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            raise Refused("Bitbucket sent BReview to another server")
        return super().redirect_request(request, fp, code, message, headers, address)


WEB = urllib.request.build_opener(SameServer)


def call(method: str, address: str, sign_in: tuple[str, str], body: dict | None = None, timeout: int = 30) -> str:
    if not address.startswith(f"{API}/"):
        raise Refused("Bitbucket sent BReview to another server")
    headers = {"User-Agent": "BReview", "Accept": "application/json, text/plain", "Authorization": "Basic " + base64.b64encode(":".join(sign_in).encode()).decode()}
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(address, data, {**headers, **({"Content-Type": "application/json"} if data else {})}, method=method)
    try:
        with WEB.open(request, timeout=timeout) as reply:
            return reply.read().decode(errors="replace")
    except urllib.error.HTTPError as error:
        if error.code >= 500:
            raise Silent(f"Bitbucket has a problem right now (HTTP {error.code})") from None
        raise Refused(reason(error.code, error.read())) from None
    except (OSError, socket.timeout):
        raise Silent("Bitbucket did not answer") from None


def reason(code: int, said: bytes) -> str:
    try:
        error = json.loads(said)["error"]
    except (ValueError, KeyError, TypeError):
        error = {}
    detail = error.get("detail")
    needs = detail.get("required") if isinstance(detail, dict) else None
    if code == 401:
        return "Bitbucket did not accept this email and token. Use the email of your Atlassian account, not your user name."
    if code == 403 and needs:
        return f"The token needs {' and '.join(needs)}. Create a new token with all four scopes."
    if code == 429:
        return "Bitbucket allows no more requests for now. Try again later."
    return f"{error.get('message') or 'Bitbucket refused this'} (HTTP {code})"


class Bitbucket(Origin):
    name = "Bitbucket"
    features = Features(pulls=True, approve=True, request_changes=True, own_verdict=True, line_ranges=True, draft_state=True, decision=True, checks=True, merge_state=True,
                        resolved=True, outdated=True, waiting=True, reviewed=True, resolve=True, conversation=True, reply=True)
    posting = "One comment after another"

    @property
    def kept(self):
        return f"The token is in {platforms.here().vault}."

    def __init__(self, connection: Connection = Connection("bitbucket", HOME)):
        self.connection, self.me, self.whole = connection, None, {}

    @staticmethod
    def accounts(server: str) -> list[str]:
        """Nobody when the vault is locked. What needs the token then tells why."""
        try:
            return list(tokens.kept(server)) if server == HOME else []
        except RuntimeError:
            return []

    @staticmethod
    def sign_in(server: str, given: dict) -> str:
        """Keeps the token only when Bitbucket accepts it."""
        platforms.here().require("secrets", "keep a token")
        email, token = given["email"].strip(), given["token"].strip()
        if not email or not token or re.search(r"\s", email + token):
            raise ValueError("Type your email and paste the token")
        expires = tokens.expiry(given.get("expires", ""))
        account = json.loads(call("GET", f"{API}/user", (email, token)))["username"]
        tokens.keep(server, account, {"email": email, "token": token, "expires": expires})
        return account

    def sign_out(self):
        for account in [self.connection.account] if self.connection.account else self.accounts(self.connection.server):
            tokens.forget(self.connection.server, account)

    def secret(self) -> dict:
        there = tokens.kept(self.connection.server)
        found = there.get(self.connection.account) if self.connection.account else next(iter(there.values()), None)
        if not found:
            raise Refused("BReview has no token for Bitbucket. Add one in Settings, Connections.")
        return found

    def send(self, method: str, address: str, body: dict | None = None, **more) -> str:
        mine = self.secret()
        return call(method, address if address.startswith("https:") else f"{API}/{address}", (mine["email"], mine["token"]), body, **more)

    def read(self, address: str, **query) -> dict:
        return json.loads(self.send("GET", f"{address}?{urlencode(query, doseq=True)}" if query else address))

    def pages(self, address: str, most: int = PAGES, **query) -> list[dict]:
        found, page = [], self.read(address, **query)
        for _ in range(most):
            found += page["values"]
            if not page.get("next"):
                break
            page = self.read(page["next"])
        return found

    def checked(self, path: str) -> str:
        if not PATH.fullmatch(path):
            raise RuntimeError(f"{path} is not a repository on {self.name}")
        return path

    def path(self, repo: dict) -> str:
        return self.checked(super().path(repo))

    def at(self, repo: dict, more: str = "") -> str:
        return f"repositories/{self.path(repo)}{more}"

    def pull(self, repo: dict, number: int, more: str = "") -> str:
        return self.at(repo, f"/pullrequests/{int(number)}{more}")

    def lookup(self, path: str) -> tuple[str, bool]:
        found = json.loads(self.send("GET", f"repositories/{self.checked(path)}", timeout=20))
        return self.checked(found["full_name"]), not found["is_private"]

    def clone_url(self, repo: dict) -> str:
        return f"https://{HOME}/{self.path(repo)}.git"

    def git_auth(self, repo: dict) -> list[tuple[str, str]]:
        """The helper reads the token from the environment, so it is not on git's command line. The empty one switches off the reviewer's own helpers."""
        return [("credential.helper", ""), ("credential.helper", HELPER)]

    def env(self) -> dict:
        return {**os.environ, "BREVIEW_TOKEN": self.secret()["token"], "GIT_TERMINAL_PROMPT": "0"}

    def signed_in(self) -> bool:
        there = self.accounts(self.connection.server)
        return bool(there) and self.connection.account in ("", *there)

    def token_state(self) -> tuple[str, str]:
        """A state and a text for the step, when the token ends soon or has ended."""
        if not self.signed_in():
            return "todo", ""
        expires = self.secret().get("expires", "")
        left = tokens.days_left(expires)
        if left is not None and left < 0:
            return "failed", f"This token expired on {tokens.day(date.fromisoformat(expires))}. Pull requests are from the last update until you add a new one."
        if left is not None and left <= tokens.SOON:
            return "attention", "The token expires today." if not left else f"The token expires in {left} day{'' if left == 1 else 's'}."
        return "done", ""

    def setup_steps(self) -> list[dict]:
        return [
            {"title": "Create an API token", "about": "Create it with these four scopes, then copy it.", "command": SCOPES, "check": self.signed_in, "link": TOKENS},
            {"title": "Add the token", "about": "", "command": "", "check": self.signed_in, "link": "", "form": "token", "state": self.token_state},
        ]

    def who(self) -> dict:
        self.me = self.me or self.read("user")
        return self.me

    def viewer(self) -> str:
        return name_of(self.who())

    def head_ref(self, number: int, head: str) -> str:
        """Bitbucket has no ref for a pull request, only its commit. A short one means that Bitbucket no longer has it."""
        return head if len(head) == FULL else ""

    def commit(self, repo: dict, short: str) -> str:
        """Answers have only the first 12 characters. A commit never changes, so each is asked for once."""
        key = self.path(repo), short
        if key not in self.whole:
            try:
                self.whole[key] = self.read(self.at(repo, f"/commit/{quote(short, safe='')}"), fields="hash")["hash"]
            except Refused:
                return short
        return self.whole[key]

    def summary(self, repo: dict, pr: dict) -> PullRequest:
        branch, title, text = ((pr["source"].get("branch") or {}).get("name") or ""), pr["title"], pr.get("description") or ""
        state = STATES[pr["state"]]
        return PullRequest(repo=repo["name"], number=pr["id"], title=title, author=name_of(pr["author"]), tickets=tickets((title, branch, text), repo["ticket"]), head=self.commit(repo, hash_of(pr["source"])),
                           base=pr["destination"]["branch"]["name"], branch=branch, state=state, draft=bool(pr.get("draft")), review=decision(pr), updated=pr["updated_on"], created=pr["created_on"],
                           url=pr["links"]["html"]["href"], size=0)

    def summaries(self, repo: dict, found: list[dict]) -> list[PullRequest]:
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(lambda pr: self.summary(repo, pr), found))

    def listed(self, repo: dict, state: str = "OPEN", most: int = PAGES, size: int = 50, **query) -> list[dict]:
        return self.pages(self.at(repo, "/pullrequests"), most, state=state, pagelen=size, fields=PEOPLE, **query)

    def parse_link(self, link: str) -> tuple[str, int] | None:
        site = f"https://{HOME}"
        found = LINK.match(link.removeprefix(site)) if link.startswith(f"{site}/") else None
        return (f"{HOME}/{found[1]}", int(found[2])) if found and PATH.fullmatch(found[1]) else None

    def pull_url(self, repo: dict, number: int) -> str:
        return f"https://{HOME}/{self.path(repo)}/pull-requests/{number}"

    def open_prs(self, repo: dict) -> list[PullRequest]:
        return self.summaries(repo, self.listed(repo))

    def one_pr(self, repo: dict, number: int) -> PullRequest:
        return self.summary(repo, self.read(self.pull(repo, number)))

    def talks(self, repo: dict, number: int) -> list[list[dict]]:
        """Each first comment with its replies. A deleted one stays only while something answers it."""
        there = {c["id"]: c for c in self.pages(self.pull(repo, number, "/comments"), pagelen=100) if not c.get("pending")}
        out = {}
        for one in there.values():
            first = one
            while (parent := (first.get("parent") or {}).get("id")) in there:
                first = there[parent]
            out.setdefault(first["id"], [first])
            if one is not first:
                out[first["id"]].append(one)
        return [[talk[0], *(c for c in talk[1:] if not c["deleted"])] for talk in out.values() if any(not c["deleted"] for c in talk)]

    def threads(self, repo: dict, number: int) -> tuple[list[Thread], int]:
        found = [thread(talk) for talk in self.talks(repo, number) if talk[0].get("inline")]
        return found, len(found)

    def description(self, repo: dict, number: int) -> Description:
        """Bitbucket does not tell whether the text was changed."""
        pr = self.read(self.pull(repo, number))
        return Description(author=name_of(pr["author"]), body=pr.get("description") or "", created=stamp(pr["created_on"]), edited=False, url=pr["links"]["html"]["href"])

    def conversation(self, repo: dict, number: int) -> list[Remark]:
        """Bitbucket keeps only the last verdict of each person, without a text."""
        pr = self.read(self.pull(repo, number))
        said = [Remark(id=str(c["id"]), author=name_of(c.get("user")), bot=is_bot(c.get("user")), verdict="", body=text_of(c), created=stamp(c["created_on"]), url=page_of(c))
                for talk in self.talks(repo, number) if not talk[0].get("inline") for c in talk if not c["deleted"]]
        said += [Remark(id=f"verdict {p['user']['uuid']}", author=name_of(p["user"]), bot=is_bot(p["user"]), verdict=p["state"], body="", created=stamp(p["participated_on"]), url=pr["links"]["html"]["href"])
                 for p in pr.get("participants") or [] if p.get("state") in ("approved", "changes_requested") and p.get("participated_on") and p.get("user")]
        return sorted(said, key=lambda r: r.created)

    def set_resolved(self, repo: dict, number: int, thread: str, on: bool):
        self.send("POST" if on else "DELETE", self.pull(repo, number, f"/comments/{int(thread)}/resolve"))

    def comment(self, repo: dict, number: int, body: str):
        self.send("POST", self.pull(repo, number, "/comments"), {"content": {"raw": body}})

    def reply(self, repo: dict, number: int, thread: str, body: str):
        self.send("POST", self.pull(repo, number, "/comments"), answer(thread, body))

    def overview(self, repo: dict, number: int) -> dict:
        pr, there = self.read(self.pull(repo, number)), self.talks(repo, number)
        commits = self.pages(self.pull(repo, number, "/commits"), 1, pagelen=60, fields="values.message")
        lines = [{"path": t.path, "line": t.line, "resolved": t.resolved, "comments": [f"{c.author}: {c.body[:1000]}" for c in t.comments]} for t in (thread(talk) for talk in there if talk[0].get("inline"))]
        state = STATES[pr["state"]]
        return {"title": pr["title"], "author": name_of(pr["author"]), "state": "draft" if pr.get("draft") and state == "open" else state, "branch": (pr["source"].get("branch") or {}).get("name") or "",
                "base": pr["destination"]["branch"]["name"], "description": (pr.get("description") or "")[:12000], "commits": [c["message"].split("\n")[0] for c in commits][::-1],
                "comments": [f"{name_of(c['user'])}: {text_of(c)[:1000]}" for talk in there if not talk[0].get("inline") for c in talk][-30:], "comments on lines": lines[-40:]}

    def own_comments(self, repo: dict, number: int) -> list[OwnComment]:
        me = self.who()
        firsts = [talk[0] for talk in self.talks(repo, number)]
        return [OwnComment(path=at["path"], side="new" if at.get("to") else "old", lines=[at.get("to") or at.get("from")], body=text_of(c), author=name_of(me))
                for c in firsts if (at := c.get("inline")) and not c["deleted"] and (c.get("user") or {}).get("uuid") == me["uuid"]]

    def submit(self, repo: dict, number: int, review: dict) -> ReviewResult:
        """One after another, then the verdict, so an approval never arrives without its comments. What is refused stays in the draft."""
        now = self.one_pr(repo, number)
        if now.head != review["head"]:
            raise RuntimeError("New commits were pushed. Open the pull request again, check your draft, then submit")
        errors, comments, lost = [], {}, False

        def post(address: str, body: dict | None, where: str = "") -> str:
            nonlocal lost
            if lost:
                return "failed"
            try:
                self.send("POST", address, body)
                return "posted"
            except Refused as error:
                errors.append(f"{where}{error}")
                return "failed"
            except Silent as error:
                lost = True
                errors.append(f"{error}. It may still have received the last part")
                return "unknown"

        for one in review["comments"]:
            comments[one["draft_id"]] = post(self.pull(repo, number, "/comments"), {"content": {"raw": one["body"]}, "inline": inline(one)}, f"{one['path']}, line {one['last']}: ")
        for one in review.get("replies", []):
            comments[one["draft_id"]] = post(self.pull(repo, number, "/comments"), answer(one["thread"], one["body"]), "A reply: ")
        complete = not errors
        body = post(self.pull(repo, number, "/comments"), {"content": {"raw": review["body"]}}) if review["body"] and complete else "failed" if review["body"] else "skipped"
        comments |= {i: "posted" if body == "skipped" else body for i in review.get("folded", [])}
        verdict = "failed" if errors else "posted" if review["verdict"] == "comment" else self.decide(repo, number, review, post, errors)
        return ReviewResult(url=now.url, comments=comments, body=body, verdict=verdict, error=" ".join(dict.fromkeys(errors)))

    def decide(self, repo: dict, number: int, review: dict, post, errors: list[str]) -> str:
        """Bitbucket does not ask which commit the verdict is for, so it is checked once more right before."""
        try:
            moved = self.one_pr(repo, number).head != review["head"]
        except (Refused, Silent) as error:
            errors.append(f"Your comments are posted, but not your verdict: {error}")
            return "failed"
        if moved:
            errors.append("Your comments are posted, but not your verdict, because new commits were pushed. Open the pull request again.")
            return "failed"
        return post(self.pull(repo, number, "/approve" if review["verdict"] == "approve" else "/request-changes"), None, "Your comments are posted, but not your verdict: ")

    def recent(self, repo: dict, pr: dict, files: bool = True) -> RecentPull:
        state = STATES[pr["state"]]
        changed = [(one.get("new") or one["old"])["path"] for one in self.pages(self.pull(repo, pr["id"], "/diffstat"), 1, pagelen=100, fields="values.new.path,values.old.path")] if files else []
        return RecentPull(number=pr["id"], title=pr["title"], author=name_of(pr["author"]), state="draft" if pr.get("draft") and state == "open" else state, branch=(pr["source"].get("branch") or {}).get("name") or "",
                          head=self.commit(repo, hash_of(pr["source"])) if state == "open" else hash_of(pr["source"]), base=pr["destination"]["branch"]["name"], body=pr.get("description") or "", files=changed,
                          merged_as=(pr.get("merge_commit") or {}).get("hash") or "", updated=pr["updated_on"])

    def recent_prs(self, repo: dict, live: int, merged: int) -> list[RecentPull]:
        """Without the files, because Bitbucket needs one more request for those of each."""
        found = [pr for state, most in (("OPEN", live), ("MERGED", merged)) for pr in self.listed(repo, state, 1, min(most, 50))]
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(lambda pr: self.recent(repo, pr, False), found))

    def read_pr(self, repo: dict, number: int) -> tuple[RecentPull, str]:
        about = self.recent(repo, self.read(self.pull(repo, number)))
        try:
            return about, self.send("GET", self.pull(repo, number, "/diff"))
        except RuntimeError as error:
            return about, f"Not available: {error}"

    def status(self, repo: dict, number: int) -> tuple[Status, Seen]:
        with ThreadPoolExecutor(3) as pool:
            pr, builds = pool.submit(self.read, self.pull(repo, number)), pool.submit(self.pages, self.pull(repo, number, "/statuses"), 5, pagelen=100)
            clash = pool.submit(self.conflicts, repo, number)
            pr, builds, clash = pr.result(), builds.result(), clash.result()
        checks, state = sorted((check(b) for b in builds), key=lambda c: c.title.lower()), STATES[pr["state"]]
        kind, text = told([c.kind for c in checks])
        page = pr["links"]["html"]["href"]
        shown = Seen(checks=kind, checks_text=text, conflict=bool(clash))
        return Status(phase="draft" if pr.get("draft") and state == "open" else state, state=kind, text=text or "No checks", merge="" if state != "open" else "unknown" if clash is None else "conflicts" if clash else "clean",
                      base=pr["destination"]["branch"]["name"], url=page, checks_url=page, review=decision(pr) if state == "open" or decision(pr) == "approved" else "", labels=[], checks=checks), shown

    def conflicts(self, repo: dict, number: int) -> bool | None:
        try:
            return bool(self.read(self.pull(repo, number, "/conflicts"))["values"])
        except (Refused, Silent):
            return None

    def statuses(self, repo: dict) -> dict[int, Seen]:
        """The list shows no checks: Bitbucket would need a request for each pull request, and allows about 1000 in an hour."""
        return {}

    def in_each(self, repos: list[dict], ask) -> list:
        with ThreadPoolExecutor(6) as pool:
            return [one for found in pool.map(ask, repos) for one in found]

    def waiting_for(self, repos: list[dict]) -> list[ReviewRequest]:
        """Bitbucket does not tell who asked."""
        me = self.who()["uuid"]

        def ask(repo):
            found = [pr for pr in self.listed(repo) if me in [r["uuid"] for r in pr.get("reviewers") or []] and not (mine(pr, me) or {}).get("state")]
            return [ReviewRequest(pr=pr, asked_by="", asked_at=stamp(pr.created)) for pr in self.summaries(repo, found)]
        return self.in_each(repos, ask)

    def reviewed_by(self, repos: list[dict], me: str, since: float, live: bool) -> list[Review]:
        after = {"q": f'updated_on > {datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")}'} if since and not live else {}

        def ask(repo):
            found = [pr for state in (("OPEN",) if live else ("MERGED", "DECLINED")) for pr in self.listed(repo, state, PAGES if live else 2, **after)]
            return self.reviews(repo, found, live)
        return self.in_each(repos, ask)

    def my_reviews(self, repos: list[dict]) -> list[Review]:
        return self.in_each(repos, lambda repo: self.reviews(repo, self.listed(repo), False)) if repos else []

    def reviews(self, repo: dict, found: list[dict], count: bool) -> list[Review]:
        """Bitbucket keeps only the last thing somebody did, and not on which commit."""
        me = self.who()["uuid"]
        done = [(pr, part) for pr in found if pr["author"] and pr["author"].get("uuid") != me and (part := mine(pr, me)) and part.get("participated_on")]
        out = []
        for (pr, part), brief in zip(done, self.summaries(repo, [pr for pr, _ in done])):
            when = stamp(part["participated_on"])
            pushed = [stamp(c["date"]) for c in self.pages(self.pull(repo, pr["id"], "/commits"), 1, pagelen=30, fields="values.date")] if count else []
            newer = [one for one in pushed if one > when]
            verdict = {"approved": "APPROVED", "changes_requested": "CHANGES_REQUESTED"}.get(part.get("state"), "COMMENTED")
            out.append(Review(pr=brief, decision=verdict, head=None, times=[when], commits=len(newer), pushed=max(newer, default=0.0)))
        return out


def name_of(user: dict | None) -> str:
    return (user or {}).get("nickname") or (user or {}).get("display_name") or "ghost"


def is_bot(user: dict | None) -> bool:
    return (user or {}).get("type") == "app_user"


def page_of(comment: dict) -> str:
    return ((comment.get("links") or {}).get("html") or {}).get("href") or ""


def text_of(comment: dict) -> str:
    return "This comment was deleted." if comment["deleted"] else (comment["content"].get("raw") or "")


def hash_of(end: dict) -> str:
    return (end.get("commit") or {}).get("hash") or ""


def mine(pr: dict, me: str) -> dict | None:
    return next((p for p in pr.get("participants") or [] if (p.get("user") or {}).get("uuid") == me), None)


def decision(pr: dict) -> str:
    states = {p.get("state") for p in pr.get("participants") or []}
    return "changes_requested" if "changes_requested" in states else "approved" if "approved" in states else ""


def thread(talk: list[dict]) -> Thread:
    start, at = talk[0], talk[0]["inline"]
    new, outdated, done = bool(at.get("to")) or not at.get("from"), bool(at.get("outdated")), start.get("resolution")
    line = at.get("to") or at.get("from")
    first = at.get("start_to" if new else "start_from") or line
    return Thread(id=str(start["id"]), path=at["path"], line=None if outdated else line, side="new" if new else "old", lines=[first, line] if line else [], hunk="", resolved=bool(done),
                  resolved_by=name_of(done["user"]) if done and done.get("user") else "", outdated=outdated, may_resolve=not start["deleted"], may_reply=not start["deleted"], review="", url=page_of(start),
                  comments=[Comment(author=name_of(c.get("user")), body=text_of(c), created=stamp(c["created_on"])) for c in talk])


def answer(thread: str, body: str) -> dict:
    return {"content": {"raw": body}, "parent": {"id": int(thread)}}


def inline(comment: dict) -> dict:
    """from is a line of the old file, and to one of the new file."""
    end, start = ("to", "start_to") if comment["side"] == "new" else ("from", "start_from")
    return {"path": comment["path"], end: comment["last"], **({start: comment["first"]} if comment["first"] < comment["last"] else {})}


def check(build: dict) -> Check:
    kind = KINDS[build["state"]]
    seconds = round(stamp(build["updated_on"]) - stamp(build["created_on"]))
    note = {"passed": f"Passed in {spent(seconds)}", "failed": "Stopped" if build["state"] == "STOPPED" else f"Failed after {spent(seconds)}", "running": "Running"}[kind]
    address = build.get("url") or ""
    return Check(title=build.get("name") or build["key"], kind=kind, note=note, required=False, url=address if address.startswith("https://") else "")
