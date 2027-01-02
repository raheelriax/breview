"""Tokens that BReview keeps itself, in the vault of the computer. They are never in a file, a log or a command line."""
import base64, json, threading
from datetime import date, datetime

import platforms

SOON = 14
FORMS = ("%d %b %Y", "%d %B %Y", "%Y-%m-%d")
CHANGING = threading.Lock()


def kept(server: str) -> dict[str, dict]:
    """What is kept for a server, by account."""
    if not platforms.here().features.secrets:
        return {}
    text = platforms.here().secret(server)
    return json.loads(base64.b64decode(text)) if text else {}


def write(server: str, accounts: dict[str, dict]):
    platforms.here().require("secrets", "keep a token")
    platforms.here().keep_secret(server, base64.b64encode(json.dumps(accounts).encode()).decode())
    if kept(server) != accounts:
        raise RuntimeError(f"The token was not kept in {platforms.here().vault}. Unlock it, then try again")


def keep(server: str, account: str, given: dict):
    with CHANGING:
        write(server, {**kept(server), account: given})


def forget(server: str, account: str):
    with CHANGING:
        left = {name: one for name, one in kept(server).items() if name != account}
        if left:
            write(server, left)
        else:
            platforms.here().forget_secret(server)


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
