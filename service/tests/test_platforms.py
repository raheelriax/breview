"""Only an adapter knows its operating system. What a computer cannot do is refused with a reason, not with a crash."""
import io, os, re, struct, subprocess, sys, tempfile
from pathlib import Path
from unittest.mock import patch

import platforms
from api.desk import Desk, target
from platforms import drawing
from platforms.contract import Features, Platform, mismatches
from platforms.linux import Linux
from tests.helpers import refused
from tests.stand_in import Computer

SERVICE = Path(__file__).parents[1]
RAW = re.compile(r"""(?<!Literal)\[["'](security|secret-tool|pbcopy|sips|osascript|open|xdg-open|wl-copy|clip|notify-send|gdbus|zenity|kdialog)["']|"defaults", "read"|import fcntl|sys\.platform|msvcrt|startfile|platforms\.(macos|linux|windows|posix)""")

assert all(RAW.search(text) for text in ('run(["open", x])', "import fcntl, re", "if sys.platform == 1", "from platforms.macos import MacOS"))
for path in SERVICE.rglob("*.py"):
    place = path.relative_to(SERVICE).as_posix()
    if place.split("/")[0] not in ("platforms", "tests") and not place.startswith("."):
        found = [line for line in path.read_text().splitlines() if RAW.search(line)]
        assert not found, f"{place} knows an operating system. Only platforms/ may: {found}"

assert mismatches(platforms.here()) == [] and mismatches(Computer()) == []
told = platforms.described()
assert told["type"] == "platform" and set(told["features"]) == {"copy", "links", "pictures", "secrets", "pick", "reveal", "notify"}


class Hollow(Platform):
    name, features = "Hollow", Features(copy=True)

    def alone(self, file): ...


assert mismatches(Hollow()) == ["Hollow: copy is on, but copy is missing"]
refused(lambda: Computer(links=True).require("copy", "copy"), "BReview cannot copy on Testos yet")
refused(lambda: platforms.find("plan9"), "does not run on plan9")

with patch("shutil.which", lambda name: None), patch("platforms.drawing.available", lambda: False):
    bare = Linux({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"})
assert bare.features == Features() and mismatches(bare) == []
refused(lambda: bare.require("copy", "copy"), "BReview cannot copy on Linux. Install wl-clipboard")
with patch("shutil.which", lambda name: f"/usr/bin/{name}"), patch.object(Linux, "asked", lambda *_: "--action"), patch("platforms.drawing.available", lambda: True):
    assert Linux({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}).clipboard == ("wl-copy",)
    assert Linux({"DISPLAY": ":0"}).clipboard[0] == "xclip"
    desk = Linux({"DISPLAY": ":0"})
    assert desk.features == Features(*[True] * 7) and desk.dialog == "zenity"
    assert Linux({"XDG_CURRENT_DESKTOP": "KDE"}).dialog == "kdialog"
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

for said, code, chosen in (("/code/one\n/code/two\n", 0, ["/code/one", "/code/two"]), ("", 1, [])):
    with patch("subprocess.run", lambda command, **_: subprocess.CompletedProcess(command, code, said, "")):
        assert desk.pick(False, True) == chosen
with patch("subprocess.run", lambda command, **_: subprocess.CompletedProcess(command, 255, "", "")):
    try:
        desk.pick(True, False)
        raise AssertionError("a dialog that did not open is not a cancelled one")
    except RuntimeError as error:
        assert "could not open" in str(error)

if sys.platform != "win32":
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"PATH": f"{folder}:{os.environ['PATH']}"}):
        said, program, lines = Path(folder) / "said", Path(folder) / "notify-send", Path(folder) / "stdbuf"
        lines.write_text('#!/bin/bash\nshift\nexec "$@"\n')
        lines.chmod(0o755)
        for script, clicked in (("echo 7; echo default", True), ("echo 7", False)):
            program.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > {said}\n{script}\n')
            program.chmod(0o755)
            assert desk.notify("review|o/r|1", "-Done", "a <b> & c", "o/r#1") is clicked and not desk.shown
            assert said.read_text().splitlines()[-3:] == ["--", "-Done", "a &lt;b&gt; &amp; c"]
        program.write_text("#!/bin/bash\nexit 1\n")
        try:
            desk.notify("test", "a", "b", "")
            raise AssertionError("nobody saw this notification")
        except RuntimeError as error:
            assert "could not be shown" in str(error)

for name, place in (("review|o/r|7", "o/r#7"), ("reviews||0", ""), ("test", ""), ("review|o/r|0", ""), ("review|--all|7", ""), ("review|o/r|7|8", "")):
    assert target(name) == place, name

seen, computer = [], Computer(pick=True, reveal=True)
with patch("platforms.here", lambda: computer):
    computer.pick = lambda image, many: ["/code"] if many else []
    Desk().desk({"action": "pick", "id": "add", "image": False, "many": True}, seen.append)
    assert seen == [{"type": "picked", "why": "add", "image": False, "paths": ["/code"]}]
    for path in ("relative", "/no/such/folder", __file__):
        refused(lambda: Desk().desk({"action": "reveal", "path": path}, seen.append), "not there any more")
    refused(lambda: Desk().desk({"action": "notify", "id": "a", "title": "", "body": ""}, seen.append), "cannot show notifications")

if drawing.available():
    from PIL import Image
    image, out = Image.new("RGB", (300, 100), "red"), io.BytesIO()
    image.save(out, "PNG")
    bmp = drawing.square(out.getvalue(), 64)
    assert bmp[:2] == b"BM" and struct.unpack_from("<ii", bmp, 18) == (64, 64) and bmp[-3:] == b"\x00\x00\xff"
    for wrong in (b"", b"\x89PNG\r\n\x1a\n broken", out.getvalue()[:60]):
        try:
            drawing.square(wrong, 64)
            raise AssertionError("this is no picture")
        except (ValueError, OSError):
            pass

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
    own.keep_secret("test.example", "né-SECRET")
    assert own.secret("test.example") == "né-SECRET"
    own.forget_secret("test.example")
    assert own.secret("test.example") == "" and own.features.pictures
    with tempfile.TemporaryFile("w") as file, own.alone(file):
        pass

if sys.platform != "win32":
    with tempfile.NamedTemporaryFile("w") as file, platforms.here().alone(file):
        again = f"import fcntl; fcntl.flock(open({file.name!r}), fcntl.LOCK_EX | fcntl.LOCK_NB)"
        assert subprocess.run([sys.executable, "-c", again], capture_output=True).returncode, "a second copy has to wait"
