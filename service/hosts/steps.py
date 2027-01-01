"""Whether a connection works, step by step. A step is done, todo, attention or failed, and says what to do next."""
import os, re, subprocess
from pathlib import Path

import localgit
from hosts.contract import Origin
from hosts.remotes import Remote

CAREFUL = "-v -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ConnectTimeout=10"
ACCEPTED = re.compile(r"Server accepts key: (.+?) [A-Z0-9-]+ SHA256:")
SILENT = ("Could not resolve hostname", "timed out", "Connection refused", "No route to host", "Network is unreachable", "Network is down")


def step(title: str, state: str, text: str = "", command: str = "", link: str = "", key: str = "", form: str = "") -> dict:
    return {"title": title, "state": state, "text": text, "command": command, "link": link, "key": key, "form": form}


def told(remote: Remote, worked: bool, said: str) -> dict:
    """What ssh said, as a step. The order counts: a changed fingerprint also says that the check failed."""
    title, host = "SSH access", remote.host
    if worked:
        return step(title, "done", f"Your key works for {host}.")
    if "IDENTIFICATION HAS CHANGED" in said:
        return step(title, "failed", f"The fingerprint of {host} is not the one this Mac knows. Do not connect until the people who run it confirm the new one.")
    if "Host key verification failed" in said:
        place = " ".join(filter(None, (remote.port and f"-p {remote.port}", f"{remote.user}@{host}" if remote.user else host)))
        return step(title, "attention", "Connect once in Terminal and check the fingerprint. BReview never trusts a new server by itself.", f"ssh -T {place}")
    if any(words in said for words in SILENT):
        return step(title, "failed", f"{host} does not answer. If it needs a VPN, connect that first.")
    if "Permission denied" in said or "Too many authentication failures" in said:
        if locked := ACCEPTED.search(said):
            return step(title, "attention", "Your key is locked. Add it to the Mac's Keychain once.", f"ssh-add --apple-use-keychain {short(locked[1])}")
        return step(title, "failed", f"{host} did not accept your key. Add your public key to your account there, then test again.", key=public_key(host))
    return step(title, "attention", f"Your key works for {host}, but it cannot read {remote.path}.")


def public_key(host: str) -> str:
    """The first public key that ssh would offer. The private one is never read."""
    try:
        told = localgit.run("ssh", "-G", "--", host, timeout=10)
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return ""
    files = [Path(f"{line.split(' ', 1)[1]}.pub").expanduser() for line in told.splitlines() if line.startswith("identityfile ")]
    return next((str(file) for file in files if file.is_file()), "")


def home_as_tilde(path: str) -> str:
    home = f"{Path.home()}/"
    return f"~/{path.removeprefix(home)}" if path.startswith(home) else path


def short(path: str) -> str:
    return re.sub(r"([^A-Za-z0-9._/~+-])", r"\\\1", home_as_tilde(path))


def careful(folder: Path | None) -> dict:
    """The environment for git with the ssh and the keys it uses there. It never trusts a server and never waits for an answer."""
    try:
        own = localgit.run("git", *(("-C", folder) if folder else ()), "config", "core.sshCommand").strip()
    except RuntimeError:
        own = ""
    return {**os.environ, "GIT_SSH_COMMAND": f"{own or os.environ.get('GIT_SSH_COMMAND') or 'ssh'} {CAREFUL}", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}


def ssh(remote: Remote | None, folder: Path | None) -> dict:
    """Asks the repository itself."""
    if not remote or not remote.ssh:
        return step("SSH access", "done", "Not needed. The code is read over HTTPS.")
    try:
        done = subprocess.run(["git", "ls-remote", "--", remote.url, "HEAD"], capture_output=True, timeout=30, env=careful(folder), stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return told(remote, False, SILENT[1])
    return told(remote, done.returncode == 0, done.stderr.decode(errors="replace"))


def listing(origin: Origin, repo: dict | None, remote: Remote | None = None) -> list[dict]:
    """The steps in order. The test needs the ones that the service itself asks for, and a repository to read."""
    folder = Path(repo["path"]).expanduser() if repo and repo.get("path") else None
    own = [asked(s) for s in origin.setup_steps()]
    if origin.connection.account and own and own[-1]["state"] == "todo":
        own[-1] |= {"state": "failed", "text": "You are signed out. Your pending comments are kept."}
    if any(s["state"] not in ("done", "attention") for s in own):
        last = step("Test", "todo", "Finish the steps above first.")
    elif not repo:
        last = step("Test", "todo", "Add a repository to test this connection.")
    else:
        try:
            last = step("Test", "done", origin.test(repo))
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            last = step("Test", "attention", f"{origin.connection.account or 'Your account'} cannot read {origin.path(repo)} on {origin.connection.server}. {error}")
    return [*([ssh(remote, folder)] if repo else []), *own, last]


def asked(given: dict) -> dict:
    """A step may tell its own state, for example when a token ends soon."""
    done = given["check"]()
    state, text = given["state"]() if "state" in given else ("done", "") if done else ("todo", given["about"])
    return step(given["title"], state, text, given["command"], given["link"], form=given.get("form", ""))
