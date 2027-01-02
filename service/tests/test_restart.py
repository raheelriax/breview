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
