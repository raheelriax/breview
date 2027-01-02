"""The launcher starts the version Homebrew installed meanwhile, when the app asks for a restart. Tabs come from the app itself."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

MAC = sys.platform == "darwin"
PROGRAM = "BReview.app/Contents/MacOS/breview" if MAC else "breview"
DATA = "Library/Application Support" if MAC else ".local/share"
RUN = Path(__file__).parents[2] / "run.sh"
SERVICE = '#!/bin/bash\necho "$4" >> "$HOME/services"\necho ready > "$2"\ntrap "echo stopped >> $HOME/services; exit" TERM\nwhile :; do sleep 0.05; done\n'


def script(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def launch(code: int):
    """Which versions opened, what the services did, and the exit code, when version 1.0 quits with this code."""
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder).resolve()
        for version, quits in (("1.0", code), ("2.0", 0)):
            place = home / "Cellar/breview" / version / "libexec"
            script(place / PROGRAM, f'#!/bin/bash\nuntil [ -s "$1" ]; do sleep 0.05; done\necho "{version} ${{3:-}}" >> "$HOME/opened"\nexit {quits}\n')
            shutil.copy(RUN, place)
            (place / "service").mkdir()
            (place / "service/requirements.txt").touch()
        venv = home / DATA / "breview/venv"
        script(venv / "bin/python", SERVICE)
        (venv / "installed").touch()
        (home / "opt").mkdir()
        (home / "opt/breview").symlink_to("../Cellar/breview/2.0")
        done = subprocess.run([home / "Cellar/breview/1.0/libexec/run.sh", "o/r#1"], env={**os.environ, "HOME": str(home), "XDG_DATA_HOME": "", "TMPDIR": str(home)}, timeout=30, capture_output=True, text=True)
        left = [p.name for p in home.glob("tmp.*")]
        return (home / "opened").read_text().split("\n")[:-1], (home / "services").read_text().split().count("o/r#1"), done.returncode, left


assert launch(75) == (["1.0 o/r#1", "2.0 "], 2, 0, [])
assert launch(0) == (["1.0 o/r#1"], 1, 0, [])
assert launch(3) == (["1.0 o/r#1"], 1, 3, [])

for ref, then in (("refs/breview/release", "2.0"), ("refs/tags/refs/breview/release", "1.0")):
    with tempfile.TemporaryDirectory() as folder:
        home, here = Path(folder).resolve(), Path(folder).resolve() / "clone"

        def git(*args):
            return subprocess.run(["git", "-C", here, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True, text=True).stdout.strip()

        script(here / PROGRAM, '#!/bin/bash\nuntil [ -s "$1" ]; do sleep 0.05; done\ncat "$HOME/clone/version" >> "$HOME/opened"\n[ "$(wc -l < "$HOME/opened")" -gt 1 ] || exit 75\n')
        shutil.copy(RUN, here)
        (here / "service").mkdir()
        (here / "service/requirements.txt").touch()
        (here / ".gitignore").write_text("BReview.app\nbreview\n")
        (here / "version").write_text("1.0\n")
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-qm", "1.0")
        (here / "version").write_text("2.0\n")
        git("commit", "-qam", "2.0")
        git("update-ref", ref, "HEAD")
        (here / "version").write_text("9.0\n")
        git("commit", "-qam", "9.0")
        git("tag", "v9.0.0")
        git("reset", "-q", "--hard", "HEAD~2")
        venv = home / DATA / "breview/venv"
        script(venv / "bin/python", SERVICE)
        (venv / "installed").touch()
        done = subprocess.run([here / "run.sh"], env={**os.environ, "HOME": str(home), "XDG_DATA_HOME": "", "TMPDIR": str(home)}, timeout=30, capture_output=True, text=True)
        assert (home / "opened").exists(), done.stderr
        assert (home / "opened").read_text().split() == ["1.0", then] and done.returncode == 0, "a clone moves to the release it fetched, not to a tag of somebody else"

with tempfile.TemporaryDirectory() as folder:
    home = Path(folder).resolve()
    here = home / "breview"
    for place, version, code in ((here, "1.0", 75), (here / "next", "2.0", 0)):
        script(place / PROGRAM, f'#!/bin/bash\nuntil [ -s "$1" ]; do sleep 0.05; done\necho "{version}" >> "$HOME/opened"\nexit {code}\n')
        shutil.copy(RUN, place)
        (place / "service").mkdir()
        (place / "service/requirements.txt").touch()
        (place / "package").write_text("linux-x86_64\n")
    (here / "mine.txt").touch()
    (here / "previous").mkdir()
    script(home / DATA / "breview/venv/bin/python", SERVICE)
    (home / DATA / "breview/venv/installed").touch()
    done = subprocess.run([here / "run.sh"], env={**os.environ, "HOME": str(home), "XDG_DATA_HOME": "", "TMPDIR": str(home)}, timeout=30, capture_output=True, text=True)
    assert (home / "opened").read_text().split() == ["1.0", "2.0"] and done.returncode == 0, done.stderr
    assert (here / "previous/mine.txt").exists() and not (here / "next").exists() and not list(home.glob("breview.*")), "the old copy is kept inside the new one"
