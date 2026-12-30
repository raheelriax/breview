"""Finds the command a review prompt starts with, such as /review-pr. Only merged code and the reviewer's home folder are searched, never a pull request."""
import re, subprocess
from pathlib import Path

COMMAND = re.compile(r"/([A-Za-z0-9][A-Za-z0-9_-]*)(?:\s+(.*))?", re.S)
MOST = 120000
VALUE = re.compile(r"\{(link|number|title|branch|base)\}")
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


def find(name: str, folder: str | None) -> tuple[str, str, str]:
    """Where the command is, what it says and its path: repository, home, or missing."""
    places = (f".claude/commands/{name}.md", f".claude/skills/{name}/SKILL.md")
    for path in places if folder else ():
        text = merged(folder, path)
        if text is not None:
            return "repository", text, path
    for path in places:
        if (Path.home() / path).is_file():
            return "home", (Path.home() / path).read_text(), str(Path.home() / path)
    return "missing", "", ""


def check(prompt: str, folder: str | None) -> tuple[str, str]:
    """The command a prompt starts with and where it is. Both are empty when there is no command, or it cannot be looked up."""
    asked = COMMAND.fullmatch(prompt.strip())
    if not asked:
        return "", ""
    try:
        return asked[1], find(asked[1], folder)[0]
    except ValueError:
        return asked[1], ""


def source(prompt: str, folder: str | None) -> str:
    """The path of the command a prompt starts with, empty when there is none."""
    asked = COMMAND.fullmatch(prompt.strip())
    return find(asked[1], folder)[2] if asked else ""


def fill(text: str, values: dict) -> str:
    return VALUE.sub(lambda found: str(values.get(found[1], found[0])), text)


def expand(prompt: str, folder: str | None, values: dict = {}) -> str:
    """The prompt as the agent gets it. The text after a command fills its $ARGUMENTS, or follows it. An unknown command stays as typed.
    The command is found before the values are filled in, so that a pull request's title cannot name one."""
    asked = COMMAND.fullmatch(prompt.strip())
    where, text, _ = find(asked[1], folder) if asked else ("missing", "", "")
    if where == "missing":
        return fill(prompt.strip(), values)
    body, rest = HEAD.sub("", text).strip(), fill((asked[2] or "").strip(), values)
    text = body.replace("$ARGUMENTS", rest) if "$ARGUMENTS" in body else f"{body}\n\n{rest}".strip()
    if len(text) > MOST:
        raise ValueError(f"/{asked[1]} is too long for a review prompt: {len(text)} characters, the most is {MOST}")
    return text
