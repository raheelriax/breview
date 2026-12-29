"""Finds the command a review prompt starts with, such as /review-pr. Only the reviewer's own folders are searched, never the pull request."""
import re
from pathlib import Path

COMMAND = re.compile(r"/([A-Za-z0-9][A-Za-z0-9_-]*)(?:\s+(.*))?", re.S)
MOST = 120000
HEAD = re.compile(r"\A---\n.*?\n---\n", re.S)


def find(name: str, folder: str | None) -> Path:
    for base in (*([Path(folder).expanduser()] if folder else []), Path.home()):
        for path in (base / ".claude/commands" / f"{name}.md", base / ".claude/skills" / name / "SKILL.md"):
            if path.is_file():
                return path
    raise ValueError(f"/{name} was not found in the .claude folder of this repository or of your home folder")


def expand(prompt: str, folder: str | None) -> str:
    """The prompt as the agent gets it. The text after a command fills its $ARGUMENTS, or follows it."""
    asked = COMMAND.fullmatch(prompt.strip())
    if not asked:
        return prompt.strip()
    body, rest = HEAD.sub("", find(asked[1], folder).read_text()).strip(), (asked[2] or "").strip()
    text = body.replace("$ARGUMENTS", rest) if "$ARGUMENTS" in body else f"{body}\n\n{rest}".strip()
    if len(text) > MOST:
        raise ValueError(f"/{asked[1]} is too long for a review prompt: {len(text)} characters, the most is {MOST}")
    return text
