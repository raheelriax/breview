"""Pictures of people and the agent, kept on this Mac as raw pixels that the app draws."""
import os, re, struct, subprocess, tempfile, time
from pathlib import Path

from hosts import CONNECTIONS, having
from notes.store import Store

SIDE = 64
LOGO = Path(__file__).resolve().parents[2] / "assets/logo.rgba"
DAY = 86400
MOST = 10 * 1024 * 1024
LOGIN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}(\[bot\])?")
SHARED = ["wand.and.stars", "star.fill", "bolt.fill", "flame.fill", "leaf.fill", "moon.fill", "eye.fill", "cube.fill", "hexagon.fill", "cpu", "terminal"]
CHOICES = {"me": ["github", "initials", "image", "person.fill", *SHARED], "agent": ["image", "sparkle", *SHARED]}
KINDS = (b"\x89PNG", b"\xff\xd8\xff")
UNREADABLE = "That file could not be read. Choose a PNG, JPEG or HEIC image up to 10 MB."


def known(data):
    return data.startswith(KINDS) or (data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1"))


def cover(x, y, corner):
    """How much of a pixel lies inside a square of SIDE with round corners, from 0 to 1."""
    inside = 0
    for i in range(16):
        px, py = x + (i % 4 + 0.5) / 4, y + (i // 4 + 0.5) / 4
        dx, dy = max(corner - px, px - SIDE + corner, 0), max(corner - py, py - SIDE + corner, 0)
        inside += dx * dx + dy * dy <= corner * corner
    return inside / 16


def pixels(data, corner):
    """The centre square of an image as SIDE x SIDE RGBA with round corners."""
    if not data or len(data) > MOST or not known(data):
        raise ValueError(UNREADABLE)
    with tempfile.TemporaryDirectory() as folder:
        source, square, small = (Path(folder) / n for n in ("source", "square.png", "small.bmp"))
        source.write_bytes(data)
        try:
            asked = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", source], capture_output=True, text=True, timeout=20).stdout
            side = min(int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", asked))
            subprocess.run(["sips", "-s", "format", "png", "-c", str(side), str(side), source, "--out", square], check=True, capture_output=True, timeout=20)
            subprocess.run(["sips", "-s", "format", "bmp", "-z", str(SIDE), str(SIDE), square, "--out", small], check=True, capture_output=True, timeout=20)
            bmp = small.read_bytes()
        except (ValueError, OSError, subprocess.SubprocessError):
            raise ValueError(UNREADABLE) from None
    start, wide, high, bits = struct.unpack_from("<I", bmp, 10)[0], *struct.unpack_from("<ii", bmp, 18), struct.unpack_from("<H", bmp, 28)[0]
    step, line = bits // 8, (wide * bits + 31) // 32 * 4
    if (wide, abs(high)) != (SIDE, SIDE) or step not in (3, 4):
        raise ValueError(UNREADABLE)
    out = bytearray()
    for y in range(SIDE):
        row = start + (SIDE - 1 - y if high > 0 else y) * line
        for x in range(SIDE):
            b, g, r = bmp[row + x * step:row + x * step + 3]
            out += bytes((r, g, b, round(255 * cover(x, y, corner))))
    return bytes(out)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}-{time.monotonic_ns()}")
    part.write_bytes(data)
    part.replace(path)


def person(name: str):
    """A name after its connection, or alone for the first one. The same name on another service can be somebody else."""
    key, _, login = name.rpartition(" ")
    origin = CONNECTIONS.get(key) if key else next(iter(having("pictures")), None)
    return (origin, login) if origin and origin.features.pictures and LOGIN.fullmatch(login) else None


class Pictures:
    def __init__(self, store: Store, cache: Path):
        self.store, self.cache = store, cache

    def picture(self, name, origin, login, emit):
        place = self.cache / "pictures"
        path = (place / origin.connection.server if " " in name else place) / f"{login.lower()}.rgba"
        fresh = path.exists() and time.time() - path.stat().st_mtime < DAY
        if path.exists():
            emit({"type": "picture", "name": name, "path": str(path)})
        if not fresh:
            try:
                write(path, pixels(origin.picture(login), SIDE / 2))
                emit({"type": "picture", "name": name, "path": str(path)})
            except Exception:
                return

    def own(self, who):
        return self.cache / "pictures" / "own" / f"{who}.rgba"

    def emit_looks(self, emit, who="", wrong=""):
        """Which pictures were chosen. The agent's mark is its last built-in icon, for places too small for an image."""
        for name in CHOICES:
            if self.own(name).exists():
                emit({"type": "picture", "name": f"own:{name}", "path": str(self.own(name))})
        emit({"type": "looks", "me": self.store.pref("me_picture", "github"), "login": self.store.pref("login", ""),
              "agent": self.store.pref("agent_picture", "sparkle"), "mark": self.store.pref("agent_mark", "sparkle"),
              "wrong_for": who, "wrong": wrong})

    def show(self, args, emit):
        action, who, value = args["action"], args.get("who", ""), args.get("value", "")
        if action in ("choose", "image") and who not in CHOICES:
            raise ValueError("Unknown picture")
        if action == "image":
            try:
                with open(value, "rb") as file:
                    data = file.read(MOST + 1)
                write(self.own(who), pixels(data, SIDE / 2 if who == "me" else SIDE * 6 / 22))
            except (OSError, ValueError):
                self.emit_looks(emit, who, UNREADABLE)
                return
            value = "image"
        if action in ("choose", "image"):
            if value not in CHOICES[who] or (value == "image" and not self.own(who).exists()):
                raise ValueError("Unknown picture")
            self.store.set_pref(f"{who}_picture", value)
            if who == "agent" and value != "image":
                self.store.set_pref("agent_mark", value)
        if action == "start":
            emit({"type": "picture", "name": "app:logo", "path": str(LOGO)})
            for file in sorted((LOGO.parent / "services").glob("*.rgba")):
                emit({"type": "picture", "name": f"service:{file.stem.replace('-', ':')}", "path": str(file)})
        if action == "start" and not self.store.pref("login", ""):
            try:
                self.store.set_pref("login", having("pulls")[0].viewer())
            except Exception:
                pass
        self.emit_looks(emit)
        names = [*args.get("names", []), *([self.store.pref("login", "")] if action == "start" else [])]
        for name in dict.fromkeys(names):
            if found := person(name):
                self.picture(name, *found, emit)
