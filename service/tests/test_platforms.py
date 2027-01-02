"""Only an adapter knows its operating system. What a computer cannot do is refused with a reason, not with a crash."""
import re, subprocess, sys, tempfile
from pathlib import Path
from unittest.mock import patch

import platforms
from platforms.contract import Features, Platform, mismatches
from platforms.linux import Linux
from tests.helpers import refused
from tests.stand_in import Computer

SERVICE = Path(__file__).parents[1]
RAW = re.compile(r"""(?<!Literal)\[["'](security|secret-tool|pbcopy|sips|osascript|open|xdg-open|wl-copy|clip)["']|"defaults", "read"|import fcntl|sys\.platform|msvcrt|startfile|platforms\.(macos|linux|windows|posix)""")

assert all(RAW.search(text) for text in ('run(["open", x])', "import fcntl, re", "if sys.platform == 1", "from platforms.macos import MacOS"))
for path in SERVICE.rglob("*.py"):
    place = path.relative_to(SERVICE).as_posix()
    if place.split("/")[0] not in ("platforms", "tests") and not place.startswith("."):
        found = [line for line in path.read_text().splitlines() if RAW.search(line)]
        assert not found, f"{place} knows an operating system. Only platforms/ may: {found}"

assert mismatches(platforms.here()) == [] and mismatches(Computer()) == []
told = platforms.described()
assert told["type"] == "platform" and set(told["features"]) == {"copy", "links", "pictures", "secrets"}


class Hollow(Platform):
    name, features = "Hollow", Features(copy=True)

    def alone(self, file): ...


assert mismatches(Hollow()) == ["Hollow: copy is on, but copy is missing"]
refused(lambda: Computer(links=True).require("copy", "copy"), "BReview cannot copy on Testos yet")
refused(lambda: platforms.find("plan9"), "does not run on plan9")

with patch("shutil.which", lambda name: None):
    bare = Linux({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"})
assert bare.features == Features() and mismatches(bare) == []
refused(lambda: bare.require("copy", "copy"), "BReview cannot copy on Linux. Install wl-clipboard")
with patch("shutil.which", lambda name: f"/usr/bin/{name}"):
    assert Linux({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}).clipboard == ("wl-copy",)
    assert Linux({"DISPLAY": ":0"}).clipboard[0] == "xclip"
    desk = Linux({"DISPLAY": ":0"})
    assert desk.features == Features(copy=True, links=True, secrets=True), "pictures are not read on Linux yet"
for said, day in (("19971130\n1", 6), ("19971130\n2", 0), ("19971201\n1", 0), ("", 0), ("x y", 0)):
    desk.asked = lambda *_: said
    assert desk.first_weekday() == day, (said, day)
desk.asked = lambda *_: "false"
assert desk.still()

kept, asked = {}, []


def secret_tool(command, input="", **_):
    asked.append(command)
    action, name = command[1], command[-1]
    if action == "store":
        kept[name] = input
    elif action == "clear":
        kept.pop(name, None)
    return subprocess.CompletedProcess(command, int(action == "lookup" and name not in kept), kept.get(name, "") if action == "lookup" else "", "")


with patch("subprocess.run", secret_tool):
    assert desk.secret("bitbucket.org") == ""
    desk.keep_secret("bitbucket.org", "SECRET")
    assert desk.secret("bitbucket.org") == "SECRET" and "SECRET" not in str(asked), "a token is never on a command line"
    desk.forget_secret("bitbucket.org")
    assert desk.secret("bitbucket.org") == ""
with patch("subprocess.run", lambda command, **_: subprocess.CompletedProcess(command, 1, "", "Cannot autolaunch D-Bus")):
    try:
        desk.secret("bitbucket.org")
        raise AssertionError("a locked keyring is not an empty one")
    except RuntimeError as error:
        assert "Unlock it" in str(error)

windows = (SERVICE / "platforms/windows.py").read_text()
compile(windows, "windows.py", "exec")
assert "System32/clip.exe" in windows and "NoDefaultCurrentDirectoryInExePath" in windows, "a repository cannot bring its own programs"
if sys.platform == "win32":
    from platforms.windows import Windows
    own = Windows()
    assert mismatches(own) == [] and own.first_weekday() in range(7) and own.still() in (True, False)
    own.copy("né ✓")
    pasted = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-Clipboard"], capture_output=True, timeout=60).stdout.decode()
    assert "né ✓" in pasted, pasted
    with tempfile.TemporaryFile("w") as file, own.alone(file):
        pass

if sys.platform != "win32":
    with tempfile.NamedTemporaryFile("w") as file, platforms.here().alone(file):
        again = f"import fcntl; fcntl.flock(open({file.name!r}), fcntl.LOCK_EX | fcntl.LOCK_NB)"
        assert subprocess.run([sys.executable, "-c", again], capture_output=True).returncode, "a second copy has to wait"
