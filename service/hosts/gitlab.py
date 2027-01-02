"""GitLab, through the signed-in `glab` CLI. Pull requests are called merge requests there."""
import json, os, re, shutil, subprocess, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from urllib.parse import quote

import localgit, platforms
from hosts import gitlab_review
from hosts.answers import Check, Comment, Description, Label, OwnComment, PullRequest, RecentPull, Remark, Review, ReviewRequest, ReviewResult, Seen, Status, Thread
from hosts.contract import Connection, Features, Origin, Silent
from hosts.remotes import PATH
from hosts.shared import spent, stamp, tickets, told
from pulls import diff

HOME = "gitlab.com"
LINK = re.compile(rf"/({PATH.pattern}?)(?:/-)?/merge_requests/(\d{{1,9}})\b")
UNREACHED = re.compile(r"dial tcp|timeout|timed out|TLS handshake|connection re(set|fused)|no such host|HTTP 5\d\d", re.I)
PICTURES = ("https://gitlab.com/uploads/", "https://secure.gravatar.com/avatar/")
LARGEST_PICTURE = 10 * 1024 * 1024
TOKENS = ("GITLAB_TOKEN", "GITLAB_ACCESS_TOKEN", "OAUTH_TOKEN", "CI_JOB_TOKEN")
STATES = {"opened": "open", "locked": "open", "merged": "merged", "closed": "closed"}
DECIDED = {"APPROVED": "APPROVED", "REQUESTED_CHANGES": "CHANGES_REQUESTED", "REVIEWED": "COMMENTED"}
KINDS = {"SUCCESS": "passed", "FAILED": "failed", "CANCELED": "failed", "CANCELING": "failed", "SKIPPED": "skipped", "MANUAL": "skipped"}
NOTES = {"SKIPPED": "Skipped", "MANUAL": "Waits for someone to start it", "CANCELED": "Cancelled", "CANCELING": "Cancelled"}
MERGE = {"CONFLICT": "conflicts", "NEED_REBASE": "behind", "UNCHECKED": "unknown", "CHECKING": "unknown", "PREPARING": "unknown"}
PAGES = 4

PULL = """iid title description author{username} sourceBranch targetBranch diffHeadSha state draft updatedAt createdAt webUrl approved approvalsLeft approvedBy{nodes{username}}
reviewers{nodes{username mergeRequestInteraction{reviewState %s}}} diffStatsSummary{additions deletions}"""
MR = "query($path:ID!,$iid:String!%s){currentUser{username} project(fullPath:$path){mergeRequest(iid:$iid){%s}}}"
LIST = "query($path:ID!%s){project(fullPath:$path){%s}}"
OPEN = LIST % (",$endCursor:String", "mergeRequests(state:opened,first:100,after:$endCursor,sort:UPDATED_DESC){pageInfo{hasNextPage endCursor} nodes{%s}}" % (PULL % ""))
JOBS = "detailedStatus{detailsPath} jobs(first:100%s,retried:false){pageInfo{hasNextPage endCursor} nodes{name status allowFailure startedAt duration webPath stage{name}}}"
ONE_STATUS = MR % (",$endCursor:String", "%s conflicts detailedMergeStatus labels{nodes{title color}} headPipeline{%s}" % (PULL % "", JOBS % ",after:$endCursor"))
MANY_STATUS = LIST % (",$endCursor:String", "mergeRequests(state:opened,first:50,after:$endCursor,sort:UPDATED_DESC){pageInfo{hasNextPage endCursor} nodes{iid conflicts headPipeline{%s}}}" % (JOBS % ""))
THREADS = MR % (",$endCursor:String", """diffHeadSha userPermissions{createNote} discussions(first:100,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{id resolvable resolved resolvedBy{username}
userPermissions{resolveNote} notes(first:30){nodes{id url system body createdAt author{username bot} position{oldPath newPath oldLine newLine diffRefs{headSha}}}}}}""")
RECENT = LIST % ("", """live:mergeRequests(state:opened,first:%d,sort:UPDATED_DESC){nodes{...pull}} before:mergeRequests(state:merged,first:%d,sort:UPDATED_DESC){nodes{...pull}}""") + """
fragment pull on MergeRequest{iid title description author{username} sourceBranch targetBranch diffHeadSha state draft updatedAt mergeCommitSha diffStats{path}}"""
READ = MR % ("", "iid title description author{username} sourceBranch targetBranch diffHeadSha state draft updatedAt mergeCommitSha")
MINE = LIST % (",$me:String!%s", "%s") + " fragment pull on MergeRequest{" + PULL % "approvedAt updatedAt" + " %s}"
WAITING = MINE % ("", "asked:mergeRequests(state:opened,draft:false,reviewerUsername:$me,first:100,sort:UPDATED_DESC){nodes{...pull}}", "")
REVIEWED = MINE % ("%s", "asked:mergeRequests(state:STATE,reviewerUsername:$me,first:100,sort:UPDATED_DESC%s){nodes{...pull}} approved:mergeRequests(state:STATE,approvedBy:[$me],first:100,sort:UPDATED_DESC%s){nodes{...pull}}", "%s")


def who(item: dict) -> str:
    return (item.get("author") or {}).get("username", "ghost")


def reviewers(mr: dict) -> dict[str, dict]:
    return {r["username"]: r["mergeRequestInteraction"] or {} for r in mr["reviewers"]["nodes"]}


def approvers(mr: dict) -> list[str]:
    return [a["username"] for a in mr["approvedBy"]["nodes"]]


def decision(mr: dict) -> str:
    """GitLab also says approved when nobody has to approve, so somebody must have."""
    if any(r.get("reviewState") == "REQUESTED_CHANGES" for r in reviewers(mr).values()):
        return "changes_requested"
    if mr["approved"] and approvers(mr):
        return "approved"
    return "review_required" if mr["approvalsLeft"] else ""


def summary(repo: dict, mr: dict) -> PullRequest:
    size = mr["diffStatsSummary"] or {"additions": 0, "deletions": 0}
    return PullRequest(repo=repo["name"], number=int(mr["iid"]), title=diff.shown(mr["title"]), author=who(mr), tickets=tickets((mr["title"], mr["sourceBranch"], mr["description"]), repo["ticket"]),
                       head=mr["diffHeadSha"] or "", base=mr["targetBranch"], branch=mr["sourceBranch"], state=STATES[mr["state"]], draft=mr["draft"], review=decision(mr),
                       updated=mr["updatedAt"], created=mr["createdAt"], url=mr["webUrl"], size=size["additions"] + size["deletions"])


def recent(mr: dict) -> RecentPull:
    state = STATES[mr["state"]]
    return RecentPull(number=int(mr["iid"]), title=mr["title"], author=who(mr), state="draft" if mr["draft"] and state == "open" else state, branch=mr["sourceBranch"], head=mr["diffHeadSha"] or "",
                      base=mr["targetBranch"], body=mr["description"] or "", files=[f["path"] for f in mr.get("diffStats") or []], merged_as=mr["mergeCommitSha"] or "", updated=mr["updatedAt"])


def spoken(discussion: dict) -> list[dict]:
    return [n for n in discussion["notes"]["nodes"] if not n["system"]]


def thread(discussion: dict, head: str) -> Thread:
    """GitLab moves a thread along with every push until its line is gone, so an older commit means that it is outdated."""
    notes = spoken(discussion)
    at = notes[0]["position"]
    outdated = bool(at) and at["diffRefs"]["headSha"] != head
    line = (at["newLine"] or at["oldLine"]) if at else None
    return Thread(id=discussion["id"], path=(at["newPath"] or at["oldPath"]) if at else None, line=None if outdated else line, side="old" if at and at["oldLine"] and not at["newLine"] else "new",
                  lines=[line, line] if line else [], hunk="", resolved=bool(discussion["resolved"]), resolved_by=(discussion["resolvedBy"] or {}).get("username", ""), outdated=outdated,
                  may_resolve=discussion["userPermissions"]["resolveNote"], may_reply=discussion["may_reply"], review="", url=notes[0]["url"],
                  comments=[Comment(author=who(n), body=gitlab_review.neutral(n["body"]), created=stamp(n["createdAt"])) for n in notes])


def my_review(repo: dict, mr: dict, me: str) -> Review | None:
    """When it was sent is only known for the last one."""
    mine = reviewers(mr).get(me) or {}
    said = "APPROVED" if me in approvers(mr) else DECIDED.get(mine.get("reviewState"))
    if not said or who(mr) == me:
        return None
    at = stamp((said == "APPROVED" and mine.get("approvedAt")) or mine.get("updatedAt") or mr["updatedAt"])
    pushed = [when for c in (mr.get("commits") or {"nodes": []})["nodes"] if (when := stamp(c["committedDate"])) > at]
    return Review(pr=summary(repo, mr), decision=said, head=None, times=[at], commits=len(pushed), pushed=max(pushed, default=0))


def job(found: dict, site: str, now: datetime) -> Check:
    state, took = found["status"], found["duration"] or 0
    kind = KINDS.get(state, "running")
    if state == "RUNNING" and found["startedAt"]:
        note = f"Running for {spent(max(int(now.timestamp() - stamp(found['startedAt'])), 0))}"
    elif kind == "failed" and found["allowFailure"]:
        kind, note = "skipped", "Failed, but it may fail"
    elif state == "FAILED":
        note = f"Failed after {spent(took)}" if took else "Failed"
    else:
        note = f"Passed in {spent(took)}" if kind == "passed" else NOTES.get(state, "Waiting to start")
    return Check(title=diff.shown(found["name"]), kind=kind, note=note, required=False, url=f"{site}{found['webPath']}" if found["webPath"] else "")


def seen(mr: dict, jobs: list[Check]) -> Seen:
    state, text = told([j.kind for j in jobs])
    return Seen(checks=state, checks_text=text, conflict=bool(mr["conflicts"]))


class GitLab(Origin):
    name = "GitLab"
    features = Features(pulls=True, approve=True, request_changes=True, own_verdict=True, line_ranges=True, draft_state=True, decision=True, checks=True, merge_state=True, labels=True,
                        resolved=True, outdated=True, waiting=True, reviewed=True, pictures=True, resolve=True, conversation=True, reply=True)
    posting = "All comments together"
    kept = "Signed in with the GitLab CLI. BReview does not keep your password or token."
    requests = "merge request"

    def __init__(self, connection: Connection = Connection("gitlab", HOME)):
        self.connection, self.login = connection, ""
        if connection.server != HOME:
            self.features = replace(self.features, pictures=False)

    @staticmethod
    def accounts(server: str) -> list[str]:
        """glab keeps one account for each server. Its name is on this computer, so a server without one is never asked."""
        try:
            kept = localgit.run("glab", "config", "get", "user", "--host", server, env=environment(server), timeout=15).strip()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return []
        if not kept:
            return []
        try:
            return [json.loads(localgit.run("glab", "api", "user", env=environment(server), timeout=20))["username"]]
        except subprocess.TimeoutExpired:
            return [kept]
        except (RuntimeError, OSError, ValueError, KeyError) as error:
            return [kept] if UNREACHED.search(str(error)) else []

    @staticmethod
    def runs_on(server: str) -> bool:
        """Without a sign-in GitLab answers this address with its own refusal. No token is sent."""
        try:
            urllib.request.urlopen(f"https://{server}/api/v4/version", timeout=5).close()
        except urllib.error.HTTPError as error:
            return error.code == 401 and "X-Gitlab-Meta" in error.headers
        except (OSError, ValueError):
            return False
        return False

    @property
    def site(self) -> str:
        return f"https://{self.connection.server}"

    def env(self) -> dict:
        return environment(self.connection.server)

    def api(self, *args, **more) -> str:
        return localgit.run("glab", "api", *args, env=self.env(), **more)

    def ask(self, query: str, repo: dict, **values) -> dict:
        given = [part for key, value in values.items() for part in ("-f", f"{key}={value}")]
        return found_in(json.loads(self.api("graphql", "-f", f"query={query}", "-f", f"path={self.path(repo)}", *given)), self.name)

    def pages(self, query: str, repo: dict, inside, most: int = PAGES, **values):
        """The answers page by page. inside gives the part of an answer that has the pages."""
        after = {}
        for _ in range(most):
            found = self.ask(query, repo, **values, **after)
            yield found
            page = (inside(found) or {}).get("pageInfo") or {}
            if not page.get("hasNextPage"):
                return
            after = {"endCursor": page["endCursor"]}

    def checked(self, path: str) -> str:
        if not PATH.fullmatch(path) or "/" not in path:
            raise RuntimeError(f"{path} is not a repository on {self.name}")
        return path

    def path(self, repo: dict) -> str:
        return self.checked(super().path(repo))

    def rest(self, repo: dict, number: int, more: str = "") -> str:
        return f"projects/{quote(self.path(repo), safe='')}/merge_requests/{number}{more}"

    def lookup(self, path: str) -> tuple[str, bool]:
        try:
            found = json.loads(self.api(f"projects/{quote(self.checked(path), safe='')}", timeout=20))
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            if isinstance(error, subprocess.TimeoutExpired) or UNREACHED.search(str(error)):
                raise Silent(f"{self.connection.server} did not answer") from None
            raise
        return self.checked(found["path_with_namespace"]), found["visibility"] == "public"

    def clone_url(self, repo: dict) -> str:
        return f"{self.site}/{self.path(repo)}.git"

    def git_auth(self, repo: dict) -> list[tuple[str, str]]:
        """The empty one first switches off the helpers of the reviewer's own git."""
        return [("credential.helper", ""), ("credential.helper", "!glab auth git-credential")]

    def signed_in(self) -> bool:
        there = self.accounts(self.connection.server)
        return bool(there) and self.connection.account in ("", *there)

    def setup_steps(self) -> list[dict]:
        return [
            {"title": "Install the GitLab CLI", "about": platforms.here().how_to_install, "command": platforms.here().installs.get("glab", ""), "check": lambda: bool(shutil.which("glab")), "link": "https://gitlab.com/gitlab-org/cli"},
            {"title": f"Sign in to {self.name}", "about": "It opens your browser. On an older server, leave out --web and use a token with the scopes api and write_repository.",
             "command": f"glab auth login --hostname {self.connection.server} --git-protocol ssh --web", "check": self.signed_in, "link": ""},
        ]

    def viewer(self) -> str:
        self.login = self.login or json.loads(self.api("user"))["username"]
        return self.login

    def head_ref(self, number: int, head: str) -> str:
        return f"refs/merge-requests/{number}/head"

    def parse_link(self, link: str) -> tuple[str, int] | None:
        found = LINK.match(link.removeprefix(self.site)) if link.startswith(f"{self.site}/") else None
        return (f"{self.connection.server}/{found[1]}", int(found[2])) if found else None

    def pull_url(self, repo: dict, number: int) -> str:
        return f"{self.site}/{self.path(repo)}/-/merge_requests/{number}"

    def open_prs(self, repo: dict) -> list[PullRequest]:
        return [summary(repo, mr) for page in self.pages(OPEN, repo, lambda found: found["mergeRequests"]) for mr in page["mergeRequests"]["nodes"]]

    def one_pr(self, repo: dict, number: int) -> PullRequest:
        return summary(repo, self.one(MR % ("", PULL % ""), repo, number))

    def one(self, query: str, repo: dict, number: int) -> dict:
        return merge_request(self.ask(query, repo, iid=number), number)

    def discussions(self, repo: dict, number: int) -> tuple[str, list[dict]]:
        found = [merge_request(page, number) for page in self.pages(THREADS, repo, lambda page: merge_request(page, number)["discussions"], most=20, iid=number)]
        return found[-1]["diffHeadSha"], [{**d, "may_reply": mr["userPermissions"]["createNote"]} for mr in found for d in mr["discussions"]["nodes"] if spoken(d)]

    def threads(self, repo: dict, number: int) -> tuple[list[Thread], int]:
        """Only what can be answered as a thread. A plain comment on the whole pull request is none, as on other services."""
        head, there = self.discussions(repo, number)
        found = [thread(d, head) for d in there if d["resolvable"]]
        return found, len(found)

    def description(self, repo: dict, number: int) -> Description:
        """GitLab does not tell whether the text was changed."""
        mr = self.one(MR % ("", "description author{username} createdAt webUrl"), repo, number)
        return Description(author=who(mr), body=mr["description"] or "", created=stamp(mr["createdAt"]), edited=False, url=mr["webUrl"])

    def conversation(self, repo: dict, number: int) -> list[Remark]:
        plain = [n for d in self.discussions(repo, number)[1] if not d["resolvable"] for n in spoken(d) if not n["position"]]
        return sorted((Remark(id=n["id"], author=who(n), bot=bool((n["author"] or {}).get("bot")), verdict="", body=gitlab_review.neutral(n["body"]), created=stamp(n["createdAt"]), url=n["url"])
                       for n in plain), key=lambda r: r.created)

    def set_resolved(self, repo: dict, number: int, thread: str, on: bool):
        gitlab_review.send(self, "PUT", self.rest(repo, number, f"/discussions/{quote(thread.rsplit('/', 1)[-1], safe='')}"), {"resolved": on})

    def reply(self, repo: dict, number: int, thread: str, body: str):
        gitlab_review.send(self, "POST", self.rest(repo, number, f"/discussions/{quote(thread.rsplit('/', 1)[-1], safe='')}/notes"), {"body": gitlab_review.safe(body)})

    def comment(self, repo: dict, number: int, body: str):
        gitlab_review.send(self, "POST", self.rest(repo, number, "/notes"), {"body": gitlab_review.safe(body)})

    def overview(self, repo: dict, number: int) -> dict:
        mr = self.one(MR % ("", "title description author{username} state draft sourceBranch targetBranch commits(first:60){nodes{title}}"), repo, number)
        head, there = self.discussions(repo, number)
        lines = [{"path": t.path, "line": t.line, "resolved": t.resolved, "comments": [f"{c.author}: {c.body[:1000]}" for c in t.comments]} for t in (thread(d, head) for d in there) if t.path]
        state = STATES[mr["state"]]
        return {"title": mr["title"], "author": who(mr), "state": "draft" if mr["draft"] and state == "open" else state, "branch": mr["sourceBranch"], "base": mr["targetBranch"],
                "description": (mr["description"] or "")[:12000], "commits": [c["title"] for c in mr["commits"]["nodes"]][::-1],
                "comments": [f"{who(n)}: {n['body'][:1000]}" for d in there if not spoken(d)[0]["position"] for n in spoken(d)][-30:], "comments on lines": lines[-40:]}

    def own_comments(self, repo: dict, number: int) -> list[OwnComment]:
        me, (_, there) = self.viewer(), self.discussions(repo, number)
        firsts = [spoken(d)[0] for d in there]
        return [OwnComment(path=at["newPath"] or at["oldPath"], side="new" if at["newLine"] else "old", lines=[at["newLine"] or at["oldLine"]], body=gitlab_review.neutral(n["body"]), author=me)
                for n in firsts if who(n) == me and (at := n["position"])]

    def submit(self, repo: dict, number: int, review: dict) -> ReviewResult:
        return gitlab_review.submit(self, repo, number, review)

    def recent_prs(self, repo: dict, live: int, merged: int) -> list[RecentPull]:
        found = self.ask(RECENT % (min(live, 100), min(merged, 100)), repo)
        return [recent(mr) for mr in found["live"]["nodes"] + found["before"]["nodes"]]

    def read_pr(self, repo: dict, number: int) -> tuple[RecentPull, str]:
        with ThreadPoolExecutor(2) as pool:
            view, patch = pool.submit(self.one, READ, repo, number), pool.submit(self.api, self.rest(repo, number, "/raw_diffs"))
            try:
                return recent(view.result()), patch.result()
            except RuntimeError as error:
                return recent(view.result()), f"Not available: {error}"

    def status(self, repo: dict, number: int) -> tuple[Status, Seen]:
        now = datetime.now(timezone.utc)
        found = [merge_request(page, number) for page in self.pages(ONE_STATUS, repo, lambda page: (merge_request(page, number)["headPipeline"] or {}).get("jobs"), iid=number)]
        mr, pipeline = found[0], found[0]["headPipeline"]
        jobs = sorted((job(j, self.site, now) for one in found for j in (one["headPipeline"] or {"jobs": {"nodes": []}})["jobs"]["nodes"]), key=lambda j: j.title.lower())
        state = STATES[mr["state"]]
        shown = seen(mr, jobs)
        merge = "conflicts" if mr["conflicts"] else MERGE.get(mr["detailedMergeStatus"], "clean")
        return Status(phase="draft" if mr["draft"] and state == "open" else state, state=shown.checks, text=shown.checks_text or "No checks", merge=merge if state == "open" else "", base=mr["targetBranch"], url=mr["webUrl"],
                      checks_url=f"{self.site}{pipeline['detailedStatus']['detailsPath']}" if pipeline else f"{mr['webUrl']}/pipelines", review=decision(mr) if state == "open" or decision(mr) == "approved" else "",
                      labels=[Label(name=diff.shown(label["title"]), color=int(label["color"].removeprefix("#"), 16)) for label in mr["labels"]["nodes"]], checks=jobs), shown

    def statuses(self, repo: dict) -> dict[int, Seen]:
        out, now = {}, datetime.now(timezone.utc)
        for page in self.pages(MANY_STATUS, repo, lambda found: found["mergeRequests"]):
            out |= {int(mr["iid"]): seen(mr, [job(j, self.site, now) for j in (mr["headPipeline"] or {"jobs": {"nodes": []}})["jobs"]["nodes"]]) for mr in page["mergeRequests"]["nodes"]}
        return out

    def in_each(self, asked: list, ask) -> list:
        with ThreadPoolExecutor(6) as pool:
            return [one for found in pool.map(ask, asked) for one in found]

    def waiting_for(self, repos: list[dict]) -> list[ReviewRequest]:
        """GitLab does not tell who asked."""
        me = self.viewer()

        def ask(repo):
            found = [(mr, reviewers(mr).get(me) or {}) for mr in self.ask(WAITING, repo, me=me)["asked"]["nodes"] if me not in approvers(mr)]
            return [ReviewRequest(pr=summary(repo, mr), asked_by="", asked_at=stamp(mine.get("updatedAt") or mr["createdAt"]))
                    for mr, mine in found if mine.get("reviewState") in ("UNREVIEWED", "REVIEW_STARTED", "UNAPPROVED")]
        return self.in_each(repos, ask)

    def reviews(self, repos: list[dict], me: str, states: tuple, since: float = 0, commits: str = "") -> list[Review]:
        """One query for each state, because GitLab refuses larger ones."""
        query = REVIEWED % (",$since:Time!" if since else "", *[",updatedAfter:$since" if since else ""] * 2, commits)
        given = {"since": datetime.fromtimestamp(since, timezone.utc).isoformat()} if since else {}

        def ask(one):
            repo, state = one
            answer = self.ask(query.replace("STATE", state), repo, me=me, **given)
            found = {mr["iid"]: mr for mr in answer["asked"]["nodes"] + answer["approved"]["nodes"]}
            return [r for mr in found.values() if (r := my_review(repo, mr, me))]
        return self.in_each([(repo, state) for repo in repos for state in states], ask)

    def reviewed_by(self, repos: list[dict], me: str, since: float, live: bool) -> list[Review]:
        return self.reviews(repos, me, ("opened",), commits="commits(first:30){nodes{committedDate}}") if live else self.reviews(repos, me, ("merged", "closed"), since)

    def my_reviews(self, repos: list[dict]) -> list[Review]:
        return self.reviews(repos, self.viewer(), ("opened",)) if repos else []

    def picture(self, login: str) -> bytes:
        found = json.loads(self.api(f"users?username={quote(login, safe='')}"))
        address = found[0]["avatar_url"] if found else ""
        if not (address or "").startswith(PICTURES):
            raise ValueError("Unexpected picture address")
        with urllib.request.urlopen(address, timeout=10) as reply:
            return reply.read(LARGEST_PICTURE + 1)


def environment(server: str) -> dict:
    """glab refuses a port in --hostname, but takes it from here. A token in the environment would go to every server, so only the ones that glab keeps are used."""
    return {**{key: value for key, value in os.environ.items() if key not in TOKENS}, "GITLAB_HOST": server, "GLAB_CHECK_UPDATE": "false", "NO_PROMPT": "1"}


def found_in(answer: dict, name: str) -> dict:
    if not (project := (answer.get("data") or {}).get("project")):
        raise RuntimeError(f"{name} does not show this repository to you")
    return project


def merge_request(project: dict, number: int) -> dict:
    if not project["mergeRequest"]:
        raise RuntimeError(f"There is no pull request #{number}")
    return project["mergeRequest"]
