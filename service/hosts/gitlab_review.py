"""Posts a review on GitLab: every comment as a draft, then all of them together, then the verdict."""
import hashlib, json, re, subprocess

from hosts.answers import ReviewResult

STATE = """query($path:ID!,$iid:String!){currentUser{username} project(fullPath:$path){mergeRequest(iid:$iid){webUrl diffHeadSha diffRefs{baseSha headSha startSha}
userPermissions{canApprove} approvedBy{nodes{username}} reviewers{nodes{username mergeRequestInteraction{reviewState}}}}}}"""
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
COMMAND = re.compile(r"^( {0,3})/(?=[a-z])")
SUGGESTION = re.compile(r"^( {0,3}`{3,}suggestion)(:-\d+\+\d+)?[ \t]*$", re.M)
ACTIONS = "approve|assign|assign_reviewer|award|cc|clear_.*|close|confidential|copy_metadata|create_.*|draft|due|duplicate|estimate|epic|iteration|label|labels|lock|merge|milestone|move|promote.*|" \
          "ready|reassign.*|rebase|relabel|relate|remove_.*|reopen|request_changes|request_review|reviewer|run_pipeline|ship|spend.*|submit_review|subscribe|target_branch|title|todo|unapprove|" \
          "unassign.*|unlabel|unlock|unsubscribe|weight"
IN_CODE = re.compile(rf"^( {{0,3}})/(?=(?:{ACTIONS})(?:\s|$))")
HIDDEN = "\u200b"


def safe(body: str, above: int = 0) -> str:
    """GitLab runs a line such as /merge as a command, and a suggestion there says how many lines above it are replaced."""
    out, fence = [], ""
    for line in body.replace("\r\n", "\n").split("\n"):
        found = FENCE.fullmatch(line)
        if not fence and found and not ("`" in found[1] and "`" in found[2]):
            fence = found[1]
            line = SUGGESTION.sub(rf"\1:-{above}+0", line)
        elif fence and found and found[1].startswith(fence) and not found[2].strip():
            fence = ""
        else:
            line = IN_CODE.sub(rf"\1{HIDDEN}/", line) if fence else COMMAND.sub(r"\1\\/", line)
        out.append(line)
    return "\n".join(out)


def neutral(body: str) -> str:
    """The text as it was before safe."""
    text = SUGGESTION.sub(r"\1", body.replace("\r\n", "\n"))
    return re.sub(rf"^( {{0,3}})(?:\\|{HIDDEN})/(?=[a-z])", r"\1/", text, flags=re.M)


def line_of(place: dict, path: str) -> dict:
    """A line on one side only has no number for the other side. Its code always has both."""
    kind = {"add": "new", "del": "old"}.get(place["kind"])
    return {"line_code": f"{hashlib.sha1(path.encode()).hexdigest()}_{place['old']}_{place['new']}", "type": kind,
            "old_line": None if kind == "new" else place["old"], "new_line": None if kind == "old" else place["new"]}


def position(comment: dict, refs: dict) -> dict:
    start, end = line_of(comment["start"], comment["path"]), line_of(comment["end"], comment["path"])
    numbers = {key: end[key] for key in ("old_line", "new_line") if end[key]}
    span = {"line_range": {"start": start, "end": end}} if comment["first"] < comment["last"] else {}
    return {"position_type": "text", "base_sha": refs["baseSha"], "start_sha": refs["startSha"], "head_sha": refs["headSha"], "old_path": comment["from"], "new_path": comment["path"], **numbers, **span}


class Refused(RuntimeError):
    pass


class Lost(RuntimeError):
    """No answer, so nobody knows whether it arrived."""


def call(host, method: str, address: str, body: dict | None = None):
    given = ["--input", "-", "-H", "Content-Type: application/json"] if body is not None else []
    try:
        done = subprocess.run(["glab", "api", address, "--method", method, *given], input=json.dumps(body).encode() if body is not None else None,
                              stdin=None if body is not None else subprocess.DEVNULL, capture_output=True, timeout=60, env=host.env())
    except subprocess.TimeoutExpired:
        raise Lost(f"Timed out waiting for {host.name}") from None
    said = done.stdout.decode(errors="replace").strip()
    if not done.returncode:
        return json.loads(said) if said else None
    why = done.stderr.decode(errors="replace").strip().split("\n")[-1].removeprefix("glab: ")
    if re.search(r"\(HTTP 4\d\d\)", why):
        raise Refused(why)
    raise Lost(why or f"{host.name} did not answer")


def same_account(host, me: str):
    if host.connection.account and me != host.connection.account:
        raise RuntimeError(f"The GitLab CLI is signed in as {me} now, not as {host.connection.account}. Sign in again, or choose {me} for this repository")


def send(host, method: str, address: str, body: dict):
    """One change outside a review, from the right account only."""
    same_account(host, call(host, "GET", "user")["username"])
    call(host, method, address, body)


def submit(host, repo: dict, number: int, review: dict) -> ReviewResult:
    """Comments arrive together or not at all. The summary follows as a normal comment, because GitLab makes an open thread of a draft. The verdict goes last."""
    verdict, drafts = review["verdict"], host.rest(repo, number, "/draft_notes")
    me, mr = state(host, repo, number)
    check(host, me, mr, review)
    if call(host, "GET", drafts):
        raise RuntimeError(f"You have pending comments on {host.name} itself. Submit or delete them there first, because {host.name} would post them together with these")
    ids = [c["draft_id"] for c in review["comments"]] + list(review.get("folded", [])) + [r["draft_id"] for r in review.get("replies", [])]
    result = lambda outcome, error: ReviewResult(url=mr["webUrl"], comments={i: outcome for i in ids}, body=outcome, verdict=outcome, error=error)
    made, sent = {}, []
    try:
        for comment in review["comments"]:
            note = {"note": safe(comment["body"], comment["last"] - comment["first"]), "position": position(comment, mr["diffRefs"])}
            sent.append(note["note"])
            try:
                made[call(host, "POST", drafts, note)["id"]] = comment["draft_id"]
            except Refused as error:
                raise Refused(f"{comment['path']}, line {comment['last']}: {error}") from None
        for reply in review.get("replies", []):
            sent.append(safe(reply["body"]))
            made[call(host, "POST", drafts, {"note": sent[-1], "in_reply_to_discussion_id": reply["thread"].rsplit("/", 1)[-1]})["id"]] = reply["draft_id"]
    except (Refused, Lost) as error:
        return result("failed", f"{host.name} refused the review: {error}" + withdrawn(host, drafts, sent))
    if made or review["body"] or verdict == "request_changes":
        try:
            call(host, "POST", f"{drafts}/bulk_publish", {"reviewer_state": "requested_changes" if verdict == "request_changes" else "reviewed"})
        except Refused as error:
            return result("failed", f"{host.name} refused the review: {error}" + withdrawn(host, drafts, sent))
        except Lost as error:
            return result("unknown", f"{error}. It may still have received the review")
    left = unpublished(host, drafts, made, sent)
    body, problem = ("failed", f"{host.name} did not accept all comments") if left else summarize(host, repo, number, review["body"])
    body = body if review["body"] else "skipped"
    comments = {c["draft_id"]: "failed" if c["draft_id"] in left else "posted" for c in [*review["comments"], *review.get("replies", [])]} | {i: "posted" if body == "skipped" else body for i in review.get("folded", [])}
    if problem:
        return ReviewResult(url=mr["webUrl"], comments=comments, body=body, verdict="failed", error=problem)
    try:
        decide(host, repo, number, me, mr, review)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        return ReviewResult(url=mr["webUrl"], comments=comments, body=body, verdict="unknown" if isinstance(error, Lost) else "failed", error=str(error))
    return ReviewResult(url=mr["webUrl"], comments=comments, body=body, verdict="posted")


def state(host, repo: dict, number: int) -> tuple[str, dict]:
    said = json.loads(host.api("graphql", "-f", f"query={STATE}", "-f", f"path={host.path(repo)}", "-f", f"iid={number}"))["data"]
    return said["currentUser"]["username"], said["project"]["mergeRequest"]


def approved(me: str, mr: dict) -> bool:
    return me in [one["username"] for one in mr["approvedBy"]["nodes"]]


def check(host, me: str, mr: dict, review: dict):
    same_account(host, me)
    if review["head"] != mr["diffHeadSha"]:
        raise RuntimeError("New commits were pushed. Open the pull request again, check your draft, then submit")
    if review["verdict"] != "comment" and not mr["userPermissions"]["canApprove"] and not approved(me, mr):
        raise RuntimeError(f"{host.name} does not let {me} approve or request changes here. You can still comment")


def withdrawn(host, drafts: str, sent: list[str]) -> str:
    """Goes by the text, because a draft whose answer was lost has no known ID. What the reviewer writes there meanwhile stays."""
    try:
        for one in call(host, "GET", drafts):
            if one["note"] in sent:
                call(host, "DELETE", f"{drafts}/{one['id']}")
    except (Refused, Lost):
        return f". Some of it is still pending on {host.name}. Delete it there before you try again"
    return ""


def unpublished(host, drafts: str, made: dict, sent: list[str]) -> set:
    """GitLab says that it published a review even when it left some of it out."""
    if not made:
        return set()
    try:
        left = {made[one["id"]] for one in call(host, "GET", drafts) if one["id"] in made}
    except (Refused, Lost):
        return set()
    if left:
        withdrawn(host, drafts, sent)
    return left


def summarize(host, repo: dict, number: int, text: str) -> tuple[str, str]:
    try:
        if text:
            call(host, "POST", host.rest(repo, number, "/notes"), {"body": safe(text)})
    except Refused as error:
        return "failed", f"{host.name} did not accept your summary: {error}"
    except Lost as error:
        return "unknown", f"{error}. It may still have received your summary"
    return "posted", ""


def decide(host, repo: dict, number: int, me: str, mr: dict, review: dict):
    if review["verdict"] == "approve" and not approved(me, mr):
        try:
            call(host, "POST", host.rest(repo, number, "/approve"), {"sha": review["head"]})
        except Refused as error:
            raise RuntimeError(f"{host.name} did not accept your approval: {error}") from None
    if review["verdict"] == "request_changes":
        now = {r["username"]: r["mergeRequestInteraction"] or {} for r in state(host, repo, number)[1]["reviewers"]["nodes"]}
        if now.get(me, {}).get("reviewState") != "REQUESTED_CHANGES":
            raise RuntimeError(f"{host.name} posted your comments, but did not accept your request for changes")
