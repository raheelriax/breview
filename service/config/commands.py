"""Finds the command a review prompt starts with, such as /review-pr. Only merged code and the reviewer's home folder are searched, never a pull request."""
import re, subprocess
from pathlib import Path

COMMAND = re.compile(r"/([A-Za-z0-9][A-Za-z0-9_-]*)(?:\s+(.*))?", re.S)
MOST = 120000
HEAD = re.compile(r"\A---\n.*?\n---\n", re.S)


def merged(folder: str, path: str) -> str | None:
    """A file on the default branch, as last fetched. The checked-out files may belong to a pull request."""
    git = ("git", "-C", str(Path(folder).expanduser()))
    listed = subprocess.run([*git, "ls-tree", "--full-tree", "refs/remotes/origin/HEAD", "--", path], capture_output=True, text=True, timeout=30)
    if listed.returncode:
        raise ValueError(f"The default branch of {folder} is not known. Run: git -C {folder} remote set-head origin -a")
    if not listed.stdout.startswith("100"):
        return None
    return subprocess.run([*git, "cat-file", "blob", listed.stdout.split()[2]], capture_output=True, check=True, timeout=30).stdout.decode(errors="replace")


def find(name: str, folder: str | None) -> str:
    places = (f".claude/commands/{name}.md", f".claude/skills/{name}/SKILL.md")
    for path in places if folder else ():
        text = merged(folder, path)
        if text is not None:
            return text
    for path in places:
        if (Path.home() / path).is_file():
            return (Path.home() / path).read_text()
    raise ValueError(f"/{name} was not found in .claude on the default branch of this repository, or in your home folder")


def expand(prompt: str, folder: str | None) -> str:
    """The prompt as the agent gets it. The text after a command fills its $ARGUMENTS, or follows it."""
    asked = COMMAND.fullmatch(prompt.strip())
    if not asked:
        return prompt.strip()
    body, rest = HEAD.sub("", find(asked[1], folder)).strip(), (asked[2] or "").strip()
    text = body.replace("$ARGUMENTS", rest) if "$ARGUMENTS" in body else f"{body}\n\n{rest}".strip()
    if len(text) > MOST:
        raise ValueError(f"/{asked[1]} is too long for a review prompt: {len(text)} characters, the most is {MOST}")
    return text
