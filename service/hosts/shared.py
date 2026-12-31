"""What several adapters need to turn a service's answer into a neutral one."""
import re
from datetime import datetime


def stamp(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def tickets(texts: tuple, pattern: str) -> list[str]:
    """The tickets in the first of these texts that names one."""
    for text in texts:
        found = [t.upper() for t in re.findall(pattern, text or "", flags=re.I)]
        real = list(dict.fromkeys(t for t in found if not re.search(r"-0+$", t)))
        if real:
            return real
    return []


def spent(count: int) -> str:
    return f"{count} s" if count < 60 else f"{round(count / 60)} min" if count < 5400 else f"{round(count / 3600)} h"


def told(kinds: list[str]) -> tuple[str, str]:
    """The checks in one word and in one sentence."""
    failed, running = kinds.count("failed"), kinds.count("running")
    word = "check" if len(kinds) == 1 else "checks"
    if failed:
        return "failed", f"{failed} of {len(kinds)} {word} failed"
    if running:
        return "running", f"{running} of {len(kinds)} {word} running"
    return ("passed", f"{len(kinds)} {word} passed") if kinds else ("", "")
