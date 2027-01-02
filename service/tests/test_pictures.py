"""Pictures of people and the agent."""
import os, struct, sys, tempfile, time, zlib
from pathlib import Path

import hosts
from api import pictures
from hosts.contract import Connection
from api.service import Service
from notes.store import Store
from tests.helpers import origin

if sys.platform != "darwin":
    sys.exit(0)  # pictures are read with sips, which only a Mac has


def png(wide, high, paint):
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"".join(bytes(paint(x, y)) for x in range(wide)) for y in range(high))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


side = pictures.SIDE
wide = png(300, 100, lambda x, y: (255, 0, 0) if x < 100 or x >= 200 else (0, 0, 255) if y < 50 else (0, 255, 0))
round_one = pictures.pixels(wide, side / 2)
at = lambda x, y: tuple(round_one[(y * side + x) * 4:(y * side + x) * 4 + 4])
near = lambda a, b: all(abs(i - j) < 60 for i, j in zip(a, b))
assert len(round_one) == side * side * 4 and at(0, 0)[3] == 0 and at(side // 2, 5)[3] == 255
assert near(at(side // 2, 8), (0, 0, 255, 255)) and near(at(side // 2, side - 8), (0, 255, 0, 255))
for bad in (b"", b"<svg/>", b"\x89PNG broken", b"\x89PNG" + b"0" * pictures.MOST):
    try:
        pictures.pixels(bad, 1)
        assert False
    except ValueError as error:
        assert str(error) == pictures.unreadable()

folder = Path(tempfile.mkdtemp())
(folder / "config.json").write_text("{}")
service = Service(Store(folder / "s.sqlite"), folder, folder / "config.json")
fetched = []
origin.picture = lambda login: fetched.append(login) or wide


def ask(**args):
    events = []
    service.pictures.show(args, events.append)
    return [e["name"] for e in events if e["type"] == "picture"], [e for e in events if e["type"] == "looks"][-1]


shown, looks = ask(action="show", names=["sam", "sam", "../etc", "dependabot[bot]", "a/b", ""])
assert shown == ["sam", "dependabot[bot]"] and fetched == ["sam", "dependabot[bot]"]
assert (looks["me"], looks["agent"], looks["mark"], looks["wrong"]) == ("github", "sparkle", "sparkle", "")
assert ask(action="show", names=["sam"])[0] == ["sam"] and len(fetched) == 2
other = type(origin)(Connection("github", "code.example"))
other.features, other.picture = origin.features, lambda login: fetched.append(f"other {login}") or wide
hosts.CONNECTIONS["me@code.example"] = other
assert ask(action="show", names=["me@code.example sam", "gone@code.example sam", "me@code.example ../x"])[0] == ["me@code.example sam"] and fetched[-1] == "other sam", "the same name elsewhere is somebody else"
assert (folder / "pictures" / "code.example" / "sam.rgba").exists()
del hosts.CONNECTIONS["me@code.example"]; fetched.pop()
old = folder / "pictures" / "sam.rgba"
os.utime(old, (time.time() - 2 * pictures.DAY,) * 2)
assert ask(action="show", names=["sam"])[0] == ["sam", "sam"] and len(fetched) == 3

assert ask(action="choose", who="agent", value="bolt.fill")[1]["mark"] == "bolt.fill"
(folder / "own.png").write_bytes(wide)
(folder / "bad.png").write_bytes(b"no")
shown, looks = ask(action="image", who="agent", value=str(folder / "own.png"))
assert shown == ["own:agent"] and looks["agent"] == "image" and looks["mark"] == "bolt.fill"
looks = ask(action="image", who="agent", value=str(folder / "bad.png"))[1]
assert looks["wrong"] == pictures.unreadable() and looks["wrong_for"] == "agent" and looks["agent"] == "image"
for who, value in (("me", "image"), ("me", "sparkle"), ("agent", "github"), ("agent", "x"), ("you", "cpu")):
    try:
        ask(action="choose", who=who, value=value)
        assert False
    except ValueError:
        pass
