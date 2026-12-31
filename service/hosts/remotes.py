"""Where the code of a repository is: the remotes of a folder, and the real server behind an SSH name."""
import re, subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import localgit

SERVER = re.compile(r"(?=[^/]*[.:])[A-Za-z0-9][A-Za-z0-9.-]*(?::\d{1,5})?")
PART = r"(?!\.\.?(?:/|$))[A-Za-z0-9._~-]+"
PATH = re.compile(rf"{PART}(?:/{PART})*")
PASSWORD = re.compile(r"^(https?://)[^/]*@")
SSH_NAME = re.compile(r"(?:([A-Za-z0-9._-]+)@)?([A-Za-z0-9][A-Za-z0-9._-]*):(?!//)/?(.+)")
ADDRESS = re.compile(r"(ssh|https)://(?:([A-Za-z0-9._-]+)(?::[^@/]*)?@)?([A-Za-z0-9][A-Za-z0-9._-]*)(?::(\d{1,5}))?/+(.+)")
SAME = {"ssh.github.com": "github.com", "altssh.gitlab.com": "gitlab.com", "altssh.bitbucket.org": "bitbucket.org"}
CHOSEN = re.compile(r"^remote\.(.+)\.gh-resolved base$", re.M)
FIRST = ("upstream", "github", "origin")


@dataclass(frozen=True)
class Remote:
    """host is the name in the address, which may be one from ~/.ssh/config. server is where it leads."""
    server: str
    path: str
    ssh: bool = False
    host: str = ""
    user: str = ""
    port: str = ""
    url: str = ""
    name: str = ""


def real(host: str) -> str:
    """The server that ssh would connect to. This reads the configuration and connects to nothing."""
    try:
        told = dict(line.split(" ", 1) for line in localgit.run("ssh", "-G", "--", host, timeout=10).splitlines() if " " in line)
    except (RuntimeError, OSError, subprocess.SubprocessError):
        told = {}
    found = told.get("hostname", host).lower()
    return SAME.get(found, found)


def read(address: str) -> Remote | None:
    """None when it is not the address of a repository on a server."""
    if found := ADDRESS.fullmatch(address):
        kind, user, host, port, path = found.groups()
        ssh = kind == "ssh"
    elif found := SSH_NAME.fullmatch(address):
        (user, host, path), port, ssh = found.groups(), None, True
    else:
        return None
    path = path.rstrip("/").removesuffix(".git")
    if not PATH.fullmatch(path):
        return None
    server = real(host) if ssh else host.lower() + (f":{port}" if port not in (None, "443") else "")
    return Remote(server, path, ssh, host, user or "", port or "", address)


def of(folder: Path) -> list[Remote]:
    """The remotes of a folder, the one that most likely has the pull requests first."""
    urls = {}
    for line in localgit.run("git", "-C", folder, "remote", "-v").splitlines():
        name, _, rest = line.partition("\t")
        if rest.endswith(" (fetch)"):
            urls[name] = rest.removesuffix(" (fetch)")
    try:
        chosen = CHOSEN.findall(localgit.run("git", "-C", folder, "config", "--get-regexp", r"^remote\..*\.gh-resolved$"))
    except RuntimeError:
        chosen = []
    order = [name for name in (*chosen, *FIRST) if name in urls]
    return [replace(found, name=name) for name in dict.fromkeys([*order, *urls]) if (found := read(urls[name]))]
