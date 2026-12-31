"""Tokens that BReview keeps itself, in the Mac's Keychain. They are never in a file, a log or a command line."""
import base64, json, subprocess, threading
from datetime import date, datetime

ITEM, LONGEST, SOON = "BReview", 4000, 14
FORMS = ("%d %b %Y", "%d %B %Y", "%Y-%m-%d")
CHANGING = threading.Lock()


def security(*args, send: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["security", *args], input=send, capture_output=True, text=True, timeout=30)


def kept(server: str) -> dict[str, dict]:
    """What is kept for a server, by account."""
    try:
        done = security("find-generic-password", "-s", ITEM, "-a", server, "-w")
    except OSError:
        return {}
    if done.returncode == 44 or not done.returncode and not done.stdout.strip():
        return {}
    if done.returncode:
        raise RuntimeError("The Keychain did not give BReview your token. Unlock it, then test again")
    return json.loads(base64.b64decode(done.stdout))


def write(server: str, accounts: dict[str, dict]):
    """The command goes in through stdin, where no other program can see it."""
    text = base64.b64encode(json.dumps(accounts).encode()).decode()
    line = f'add-generic-password -U -s "{ITEM}" -a "{server}" -w "{text}"\n'
    if len(line) > LONGEST:
        raise RuntimeError("This token is too long to keep")
    security("-i", send=line)
    if kept(server) != accounts:
        raise RuntimeError("The Keychain did not keep the token. Unlock it, then try again")


def keep(server: str, account: str, given: dict):
    with CHANGING:
        write(server, {**kept(server), account: given})


def forget(server: str, account: str):
    with CHANGING:
        left = {name: one for name, one in kept(server).items() if name != account}
        if left:
            write(server, left)
        else:
            security("delete-generic-password", "-s", ITEM, "-a", server)


def expiry(text: str) -> str:
    """A typed date as 2027-06-30. Empty when none was typed."""
    text = " ".join(text.split())
    for form in FORMS if text else ():
        try:
            found = datetime.strptime(text, form).date()
        except ValueError:
            continue
        if found < date.today():
            raise ValueError("This date has passed.")
        return found.isoformat()
    if text:
        raise ValueError("Type a date, such as 30 Jun 2027.")
    return ""


def day(when: date) -> str:
    return f"{when.day} {when:%B}"


def days_left(expires: str) -> int | None:
    return (date.fromisoformat(expires) - date.today()).days if expires else None
