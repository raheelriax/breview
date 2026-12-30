"""The app's look lives in app/theme: no colour, size, font or icon is written anywhere else, and every theme is readable."""
import re
from pathlib import Path

APP = Path(__file__).parents[2] / "app"
THEME = APP / "theme"
RAW = {
    "colour": re.compile(r"\b0x[0-9a-fA-F]{6}|Color\.srgb"),
    "size": re.compile(r"(?<![\w.])(?!0\.0\b|1\.0\b)\d+\.\d+\b"),
    "font": re.compile(r"\bFACE_|Font\.sized"),
}
HALF = re.compile(r"[*/] 2\.0\b")
WIRE = re.compile(r"HTTP/1\.\d")
symbols = set(re.findall(r'ICON_\w+: str = "([^"]+)"', (THEME / "icons.blood").read_text()))


def problems(text):
    for number, line in enumerate(text.splitlines(), 1):
        code = WIRE.sub("", HALF.sub("", line.split("//")[0]))
        found = [name for name, rule in RAW.items() if rule.search(code)]
        found += ["icon" for word in re.findall(r'"([^"]*)"', code) if word in symbols]
        yield from (f"{number}: {name}: {line.strip()[:120]}" for name in found)


assert [p.split(": ")[1] for p in problems('fill(0xffffff)\npad: 7.5\nui.FACE_MONO\nicon("xmark")\nw / 2.0 + 0.0')] == ["colour", "size", "font", "icon"]
wrong = [f"{path.relative_to(APP)}:{p}" for path in sorted(APP.rglob("*.blood"))
         if THEME not in path.parents and path.name != "package.blood" and not path.name.endswith("_tests.blood") for p in problems(path.read_text())]
assert not wrong, "use a token from app/theme:\n" + "\n".join(wrong)


def light(colour):
    parts = [int(colour[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    low, high = sorted((light(a), light(b)))
    return (high + 0.05) / (low + 0.05)


CODE = ("text", "keyword", "literal", "comment", "number", "kind", "function")
PAIRS = [
    (("text", "muted"), ("canvas", "sunken", "surface", "hover", "selected", "control")),
    (("text",), ("control_hover", "control_pressed", "row_pressed", "agent_control", "agent_soft", "pending_soft")),
    (("accent", "success", "danger", "agent", "pending"), ("canvas", "sunken", "surface", "hover", "selected")),
    (("muted", "agent", "danger", "accent"), ("agent_soft",)),
    (("muted", "pending", "danger"), ("pending_soft",)),
    (("muted", "accent"), ("section_bg",)),
    (("on_fill",), ("accent_fill", "success_fill", "success_fill_hover", "success_fill_pressed")),
    (("on_agent",), ("agent",)),
    (CODE + ("muted", "accent"), ("canvas", "add_bg", "del_bg")),
]
assert round(contrast("000000", "ffffff")) == 21
found = {path.stem: dict(re.findall(r"(\w+): 0x([0-9a-f]{6})", path.read_text())) for path in THEME.glob("*.blood") if "-> Theme {\n    Theme {" in path.read_text()}
listed = set(re.findall(r"colours: (\w+)\(\)", (THEME / "themes.blood").read_text()))
assert found and set(found) == listed, "every theme file is listed in themes.blood"
kinds = {name: re.search(r"window: \.(\w+)", (THEME / f"{name}.blood").read_text())[1].lower() for name in found}
painted = re.findall(r'(\w+): Paint \{ agent: 0x([0-9a-f]{6}), soft: 0x([0-9a-f]{6}), control: 0x([0-9a-f]{6})', (THEME / "tints.blood").read_text())
assert len(painted) >= 2 and len(painted) == (THEME / "tints.blood").read_text().count("Paint { agent: 0x")
for name, kind in kinds.items():
    found |= {f"{name} with {a}": {**found[name], "agent": a, "agent_soft": b, "agent_control": c} for k, a, b, c in painted if k == kind}
faint = [f"{name}: {ink} on {back} is {contrast(c[ink], c[back]):.2f}" for name, c in found.items() for inks, backs in PAIRS for ink in inks for back in backs if contrast(c[ink], c[back]) < 4.5]
assert not faint, "too faint to read:\n" + "\n".join(faint)
