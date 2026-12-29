"""What an agent may read: files inside the pull request's checkout, and the skills the reviewer chose."""
import re
from pathlib import Path

CODEGRAPH = "mcp__codegraph__codegraph_explore"
TOOLS = ["Read", "Grep", "Glob"]
PATH_KEYS = ("file_path", "path", "projectPath")


def plain(value) -> bool:
    """False for text a tool could read differently: hidden characters, outer spaces or a home shortcut."""
    return isinstance(value, str) and value.isprintable() and value == value.strip() and not value.startswith("~")


def inside(root: Path, value: str) -> bool:
    return plain(value) and (root / value).resolve().is_relative_to(root)


def allowed(root: Path, tool: str, args: dict, also: tuple = ()) -> bool:
    if tool not in (*TOOLS, CODEGRAPH):
        return False
    roots = (root, *also) if tool in TOOLS else (root,)
    if not all(any(inside(base, str(root / args[key]) if plain(args[key]) else args[key]) for base in roots) for key in PATH_KEYS if args.get(key)):
        return False
    pattern = args.get({"Glob": "pattern", "Grep": "glob"}.get(tool)) or ""
    return plain(pattern) and not pattern.startswith("/") and ".." not in re.split(r"[/{},]", pattern)
