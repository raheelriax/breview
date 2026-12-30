"""Finding and installing new versions. Only a copy that Homebrew installed can be updated from the app."""
import os, plistlib, re, subprocess, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
RELEASES = "https://github.com/raheelriax/breview/releases"
VERSION = re.compile(r"\d+(\.\d+)+")


def number(text: str) -> tuple:
    """A version to compare. Homebrew adds _1 to a formula it packed again, which is the same version."""
    text = text.removeprefix("v").split("_")[0]
    if not VERSION.fullmatch(text):
        raise ValueError(f"Not a version: {text[:40]}")
    return tuple(int(part) for part in text.split("."))


def running(here: Path = HERE) -> str:
    return plistlib.loads((here / "assets/Info.plist").read_bytes())["CFBundleShortVersionString"]


def latest() -> str:
    """The newest release, from where its page leads. This needs no sign-in and does not count against the API limit."""
    with urllib.request.urlopen(urllib.request.Request(f"{RELEASES}/latest", method="HEAD"), timeout=15) as page:
        tag = page.geturl().rsplit("/", 1)[-1]
    return ".".join(map(str, number(tag)))


def prefix(here: Path = HERE) -> Path | None:
    """The Homebrew folder this copy was installed in, or None for one built from source."""
    return here.parents[3] if here.parts[-4:-2] == ("Cellar", "breview") else None


def installed(here: Path = HERE) -> str:
    """The version that opens next, which is newer than the running one after an update."""
    home = prefix(here)
    try:
        return running(home / "opt/breview/libexec") if home else running(here)
    except OSError:
        return running(here)


def install(log: Path, here: Path = HERE):
    """Has Homebrew install the newest version next to this one, whose files stay because it is still running.
    Homebrew writes to a file and gets a session of its own, so that it can finish after the app has quit."""
    brew = prefix(here) / "bin/brew"
    env = {**os.environ, "HOMEBREW_NO_INSTALL_CLEANUP": "1", "HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ENV_HINTS": "1", "HOMEBREW_NO_COLOR": "1", "NONINTERACTIVE": "1"}
    with log.open("w") as out:
        for step in (("update",), ("upgrade", "--formula", "breview")):
            done = subprocess.run([brew, *step], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, cwd="/", start_new_session=True, timeout=1800)
            if done.returncode:
                raise RuntimeError(reason(log.read_text(errors="replace")))


def reason(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    failed = next((line.removeprefix("Error: ") for line in reversed(lines) if line.startswith("Error: ")), lines[-1] if lines else "Homebrew failed")
    return failed[:200]
