"""Comments that the reviewer asked for in the chat. The agent writes them as blocks, and the app puts them on their lines."""
import re

from agents import review

BLOCK = re.compile(r"^(`{4,})comment[ \t]+(\S.*?):(\d+)(?:[-–](\d+))?[ \t]+(new|old)[ \t]*\n(.*?)\n\1[ \t]*$", re.M | re.S)
MOST = 10


def taken(answer: str, files: dict) -> tuple[str, list[dict]]:
    """The answer without its blocks, and the comments that have a place in the diff. The text of the others stays in the answer."""
    placed = []

    def take(block) -> str:
        _, path, first, last, side, body = block.groups()
        place, body = {"path": path.strip("`"), "side": side, "first": int(first), "last": int(last or first)}, body.strip()
        try:
            if not body or len(placed) == MOST:
                raise ValueError("the comment is empty" if not body else f"only {MOST} comments fit in one answer")
            note = review.checked(files, {**place, "kind": "concern", "text": body})
            placed.append({**place, "code": note["code"], "body": body})
            return ""
        except ValueError as error:
            quoted = "\n".join(f"> {line}" for line in body.splitlines())
            return f"This comment could not be placed on `{place['path']}:{place['first']}`: {error}.\n\n{quoted}"

    text = re.sub(r"\n{3,}", "\n\n", BLOCK.sub(take, answer)).strip()
    return text or ("The comment is ready below." if len(placed) == 1 else "The comments are ready below."), placed


def recalled(talk: dict) -> str:
    """An earlier answer with its comments, so that the agent knows what was already written."""
    return "\n\n".join([talk["answer"], *(f"[Comment on {c['path']}:{c['first']}-{c['last']}, {c['state']}]\n{c['body']}" for c in talk["comments"])])
