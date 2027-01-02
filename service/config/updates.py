"""Finding and installing new versions. A copy that Homebrew installed gets it from there.
A clone or an unpacked archive only gets the release ready, and run.sh moves to it when the app restarts."""
import os, plistlib, re, shutil, subprocess, tarfile, tempfile, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
RELEASES = "https://github.com/raheelriax/breview/releases"
VERSION = re.compile(r"\d+(\.\d+)+")
CLONE = "https://github.com/raheelriax/breview.git"
FETCHED = "refs/breview/release"
MOST = 300 * 1024 * 1024
CAUSES = (
    (r"no space left|not enough (disk )?space|disk full", "There is not enough disk space."),
    (r"already locked|another active homebrew|already running", "Another install is busy. Try again in a few minutes."),
    (r"permission denied|not writable|operation not permitted", "BReview has no permission to change its files."),
    (r"curl:|could not resolve|failed to download|download failed|unable to access|timed out|urlopen error|connection reset", "The download stopped. Check your internet connection."),
)


class Unanswered(Exception):
    """The release page was reached and said something else than a version."""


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
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{RELEASES}/latest", method="HEAD"), timeout=15) as page:
            return ".".join(map(str, number(page.geturl().rsplit("/", 1)[-1])))
    except (urllib.error.HTTPError, TimeoutError, ValueError) as error:
        raise Unanswered from error


def prefix(here: Path = HERE) -> Path | None:
    """The Homebrew folder this copy was installed in, or None for one built from source."""
    return here.parents[3] if here.parts[-4:-2] == ("Cellar", "breview") else None


def git(*args, here: Path = HERE) -> str:
    return subprocess.run(["git", "-C", here, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60).stdout.strip()


def clone(here: Path = HERE) -> bool:
    """Whether this is a clone that can move to a release without touching anyone's work: on main, and without changes."""
    return (here / ".git").exists() and git("branch", "--show-current", here=here) == "main" and not git("status", "--porcelain", "--untracked-files=no", here=here)


def package(here: Path = HERE) -> str:
    """The kind of archive this copy was unpacked from, such as linux-x86_64, as release.sh wrote it down."""
    try:
        return (here / "package").read_text().strip()
    except OSError:
        return ""


def installable(here: Path = HERE) -> bool:
    return bool(prefix(here) or package(here)) or clone(here)


def fetched(here: Path) -> str:
    """The release that fetch() got, when the clone can move forward to it, or the running version. Tags are not read, because they can come from a fork."""
    release = git("show-ref", "--verify", "--hash", FETCHED, here=here)
    if not release or git("merge-base", "HEAD", release, here=here) != git("rev-parse", "HEAD", here=here):
        return running(here)
    return plistlib.loads(git("show", f"{release}:assets/Info.plist", here=here).encode())["CFBundleShortVersionString"]


def installed(here: Path = HERE) -> str:
    """The version that opens next, which is newer than the running one after an update."""
    home = prefix(here)
    if not home and clone(here):
        return fetched(here)
    try:
        return running(home / "opt/breview/libexec" if home else here / "next")
    except OSError:
        return running(here)


def install(log: Path, version: str, here: Path = HERE):
    if prefix(here):
        brewed(log, here)
    elif kind := package(here):
        unpack(f"{RELEASES}/download/v{version}/breview-{version}-{kind}.tar.gz", version, here)
    else:
        fetch(log, version, here)


def unpack(link: str, version: str, here: Path):
    """Puts the release in the folder next, inside this copy. It gets that name only when it is whole."""
    if not os.access(here.parent, os.W_OK):
        raise PermissionError("Permission denied")
    with tempfile.TemporaryDirectory(dir=here, prefix="part-") as folder:
        archive = Path(folder) / "archive"
        with urllib.request.urlopen(link, timeout=60) as page, archive.open("wb") as out:
            while block := page.read(1024 * 1024):
                out.write(block)
                if out.tell() > MOST:
                    raise RuntimeError("The archive is too large")
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(folder, filter="data")
        fresh = Path(folder) / f"breview-{version}"
        if running(fresh) != version or not package(fresh):
            raise RuntimeError("The archive holds something else")
        shutil.rmtree(here / "next", ignore_errors=True)
        fresh.rename(here / "next")


def fetch(log: Path, version: str, here: Path):
    """Gets the release without changing a file, because this version is still running."""
    with log.open("w") as out:
        done = subprocess.run(["git", "-C", here, "fetch", "--no-tags", CLONE, f"+refs/tags/v{version}:{FETCHED}"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, timeout=600)
    if done.returncode:
        raise RuntimeError(log.read_text(errors="replace"))


def brewed(log: Path, here: Path):
    """Has Homebrew install the newest version next to this one, whose files stay because it is still running.
    Homebrew writes to a file and gets a session of its own, so that it can finish after the app has quit."""
    brew = prefix(here) / "bin/brew"
    env = {**os.environ, "HOMEBREW_NO_INSTALL_CLEANUP": "1", "HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ENV_HINTS": "1", "HOMEBREW_NO_COLOR": "1", "NONINTERACTIVE": "1"}
    with log.open("w") as out:
        for step in (("update",), ("upgrade", "--formula", "breview")):
            done = subprocess.run([brew, *step], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, cwd="/", start_new_session=True, timeout=1800)
            if done.returncode:
                raise RuntimeError(log.read_text(errors="replace"))


def source(here: Path = HERE) -> str:
    return "Homebrew" if prefix(here) else "The download" if package(here) else "Git"


def unfinished(here: Path = HERE) -> str:
    return f"{source(here)} could not finish."


def reason(error: Exception, here: Path = HERE) -> str:
    """Why an install failed, in words for the reader. What Homebrew or Git said stays in the log."""
    if isinstance(error, urllib.error.HTTPError) and error.code == 404:
        return "There is no package of it for this computer yet. Try again later."
    if isinstance(error, FileNotFoundError) and not package(here):
        return f"{source(here)} was not found on this computer."
    return next((said for pattern, said in CAUSES if re.search(pattern, str(error), re.I)), unfinished(here))
