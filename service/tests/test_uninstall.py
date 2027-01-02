import shutil, subprocess, sys, tempfile
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "uninstall.sh"
APP = ("Applications/BReview.app/x", "Library/Application Support/breview/venv/x", "Library/Logs/breview.log") if sys.platform == "darwin" else (".local/share/applications/breview.desktop", ".local/share/breview/venv/x")
GONE = (*APP, ".cache/breview/repos/x", ".cache/breview/index/x", ".cache/breview/worktrees/x", ".cache/breview/others/x")
MINE = (".config/breview/config.json", ".cache/breview/sessions.sqlite", ".cache/breview/pictures/own/me.rgba")
OTHER = ("Applications/Other.app/x", ".cache/other/x", ".config/other/x")


def uninstall(*options, answer="y\n", brewed=False, running=False):
    """What is left in a made-up home folder, the exit code, and what Homebrew was asked to do."""
    with tempfile.TemporaryDirectory() as folder:
        home, tools, place = Path(folder) / "home", Path(folder) / "tools", Path(folder) / ("Cellar/breview/1.0/libexec" if brewed else "clone")
        for name in (*GONE, *MINE, *OTHER):
            (home / name).parent.mkdir(parents=True, exist_ok=True)
            (home / name).touch()
        tools.mkdir()
        place.mkdir(parents=True)
        shutil.copy(SCRIPT, place)
        for name, text in (("brew", f'echo "$@" > "{folder}/brew"'), ("pgrep", f"exit {0 if running else 1}")):
            (tools / name).write_text(f"#!/bin/bash\n{text}\n")
            (tools / name).chmod(0o755)
        done = subprocess.run([place / SCRIPT.name, *options], input=answer, capture_output=True, text=True,
                              env={"HOME": str(home), "PATH": f"{tools}:/usr/bin:/bin"})
        asked = Path(folder) / "brew"
        return {n for n in (*GONE, *MINE, *OTHER) if (home / n).exists()}, done.returncode, asked.read_text().strip() if asked.exists() else ""


everything = {*GONE, *MINE, *OTHER}
assert uninstall() == ({*MINE, *OTHER}, 0, ""), "settings, answers and pictures are kept"
assert uninstall("--all", brewed=True) == ({*OTHER}, 0, "uninstall breview")
assert uninstall(brewed=True) == ({*MINE, *OTHER}, 0, "uninstall breview")
for refused in (dict(answer="\n"), dict(answer=""), dict(answer="n\n"), dict(running=True)):
    assert uninstall("--all", brewed=True, **refused) == (everything, 1, ""), refused
assert uninstall("--al") == (everything, 1, "") and uninstall("--all", "x") == (everything, 1, "")
print("uninstall ok")
