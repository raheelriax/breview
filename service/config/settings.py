"""Every option of the app. The app draws this list as it is, so a new setting is added only here.
Values for all repositories are under "defaults" in the config file, and a repository's own entry wins over them."""
import json, os, re, tempfile
from pathlib import Path

CONFIG = Path("~/.config/breview/config.json").expanduser()
CACHE = Path("~/.cache/breview").expanduser()
REPO = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9.:-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*(?:/(?!\.\.?(?:/|#|$))[A-Za-z0-9._-]+)+")
SWITCH = (("on", "On"), ("off", "Off"))


def setting(key, section, label, about, default, options=SWITCH, repo_only=False, app_only=False, agent=None):
    return {"agent": agent, "key": key, "section": section, "label": label, "about": about, "default": default, "options": options, "repo_only": repo_only, "app_only": app_only}


ALL = (
    setting("language", "Appearance", "Language", "The language of BReview.", "en", (("en", "English"), ("es", "Español"), ("fr", "Français"), ("de", "Deutsch")), app_only=True),
    setting("theme", "Appearance", "Theme", "The colours of the app.", "dark", (), app_only=True),
    setting("agent_color", "Appearance", "Agent colour", "Marks everything the agent writes, and the buttons that ask it something.", "violet", (), app_only=True),
    setting("save_notes", "Notes", "Save notes and answers", "When off, new notes and answers are removed the next time the app starts. Your pending comments are always kept.", True),
    setting("show_notes", "Notes", "Show agent notes in the diff", "When off, they stay hidden until you press Show notes.", True),
    setting("other_prs", "Notes", "Notes from other pull requests", "Current leaves out file summaries written before the file changed.", "current",
            (("all", "All"), ("current", "Current"), ("none", "None"))),
    setting("share", "Notes", "Share notes with your team", "Pushes review notes to a hidden ref in this repository and shows your teammates' notes. Needs saved notes. Turning it off does not remove what was already shared.", False, repo_only=True),
    setting("auto_review", "Agent", "Start an agent review when a tab opens", "Ask shows the prompt first. On starts at once with the saved prompt, but asks when findings are posted or shared without a check. A pull request that was already reviewed is left alone.", "off",
            (("off", "Off"), ("ask", "Ask"), ("on", "On"))),
    setting("after_review", "Agent", "After an agent review", "Notes only, a draft for you to check, or posted as comments that nobody has checked.", "draft",
            (("notes", "Notes only"), ("draft", "Draft"), ("post", "Post"))),
    setting("prompt", "Agent", "Review prompt", "What the agent is told when a review starts. A repository can have its own.", "", ()),
    setting("skills", "Agent", "Skills", "Files or skill folders the agent follows while reviewing, separated by commas. Leave empty for none.", (), ()),
    setting("agent", "Agent", "Agent", "Who answers questions and writes reviews. The setup guide shows how to connect each one.", "claude",
            (("claude", "Claude"), ("codex", "Codex"), ("opencode", "OpenCode"), ("ollama", "Ollama"))),
    setting("model", "Agent", "Claude model", "Used for reviews and questions.", "claude-sonnet-5-6",
            (("claude-haiku-5-5", "Haiku 5.5"), ("claude-sonnet-5-6", "Sonnet 5.6"), ("claude-opus-5-6", "Opus 5.6")), agent="claude"),
    setting("codex_model", "Agent", "Codex model", "Leave empty to use the one Codex picks.", "", (), agent="codex"),
    setting("opencode_model", "Agent", "OpenCode model", "As provider/model. Run opencode models to list them.", "", (), agent="opencode"),
    setting("ollama_model", "Agent", "Ollama model", "A model that supports tools. Names with cloud in them run on Ollama's servers, not on this computer.", "", (), agent="ollama"),
    setting("reuse_answers", "Agent", "Reuse saved answers", "The same question on unchanged code gets the saved answer without asking the agent again.", True),
    setting("use_index", "Agent", "Index the code", "Helps Claude and Ollama find callers; the others search the files. When off, it searches the files instead and nothing is indexed.", True),
    setting("diff_view", "Reviewing", "Diff view", "Split shows the old and the new file side by side when there is room.", "unified",
            (("unified", "Unified"), ("split", "Split"))),
    setting("confirm_submit", "Reviewing", "Ask before posting a review", "Submit review needs a second click.", True),
    setting("fold_viewed", "Reviewing", "Fold viewed files", "Marking a file as Viewed also folds it.", True),
    setting("ticket", "Reviewing", "Ticket pattern", "A regular expression that finds ticket IDs, used to group by ticket.", r"[A-Z][A-Z0-9]+-\d+", ()),
    setting("auto_update", "Updates", "Update BReview automatically", "New versions install in the background. You choose when to restart.", True, app_only=True),
)
BY_KEY = {s["key"]: s for s in ALL}
NAME = re.compile(r"[a-z][a-z0-9-]*")
MODEL = re.compile(r"([A-Za-z0-9][A-Za-z0-9._:/@-]*)?")


def check(key: str, value, where: str):
    """Refuses a value of the wrong kind, whether it came from the app or the config file."""
    s = BY_KEY[key]
    if s["options"] is SWITCH:
        good, wanted = isinstance(value, bool), "true or false"
    elif s["options"]:
        good, wanted = value in [o for o, _ in s["options"]], "one of: " + ", ".join(o for o, _ in s["options"])
    elif key == "skills":
        good, wanted = isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value), "a list of paths"
    elif key == "prompt":
        good, wanted = isinstance(value, str) and len(value) <= 4000, "text of up to 4000 characters"
    elif s["section"] == "Appearance":
        good, wanted = isinstance(value, str) and bool(NAME.fullmatch(value)), "a name"
    elif s["agent"]:
        good, wanted = isinstance(value, str) and bool(MODEL.fullmatch(value)), "a model name"
    else:
        good, wanted = isinstance(value, str) and compiles(value), "a regular expression"
    if not good:
        raise ValueError(f"{key} for {where} must be {wanted}")
    return value


def compiles(pattern: str) -> bool:
    try:
        return bool(pattern) and re.compile(pattern) is not None
    except re.error:
        return False


def read(path: Path = CONFIG) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def save(config: dict, path: Path = CONFIG):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        json.dump(config, out, indent=2)
        out.write("\n")
    os.replace(out.name, path)


def entry(config: dict, name: str) -> dict | None:
    return next((r for r in config.get("repos", []) if r["name"].lower() == name.lower()), None)


def resolve(config: dict, repo: dict) -> dict:
    """The repository with a value for every setting."""
    shared = {k: v for k, v in config.get("defaults", {}).items() if k in BY_KEY and not BY_KEY[k]["repo_only"]}
    out = {**{s["key"]: s["default"] for s in ALL}, **shared, **repo}
    if not out["prompt"].strip():
        out["prompt"] = shared.get("prompt", "")
    for key in BY_KEY:
        check(key, out[key], repo["name"])
    return out


def unattended(repo: dict) -> bool:
    """True when what the agent writes leaves this computer before the reviewer has read it."""
    return repo["after_review"] == "post" or (repo["share"] and repo["save_notes"])


def brain(repo: dict) -> tuple[str, str]:
    """The agent and its model."""
    name = repo["agent"]
    return name, repo["model" if name == "claude" else f"{name}_model"]


def change(config: dict, name: str, key: str, text: str | None):
    """Sets one value from the app, or with None goes back to the default. An empty name means all repositories."""
    s = BY_KEY[key]
    if s["repo_only"] and not name:
        raise ValueError(f"{s['label']} is set per repository")
    if s["app_only"] and name:
        raise ValueError(f"{s['label']} is set for the whole app")
    if name:
        target = entry(config, name)
        if target is None:
            target = {"name": name}
            config.setdefault("repos", []).append(target)
    else:
        target = config.setdefault("defaults", {})
    if text is None:
        target.pop(key, None)
        return
    value = text.strip()
    if s["options"] is SWITCH:
        value = {"on": True, "off": False}.get(value)
    elif key == "skills":
        value = [p.strip() for p in value.split(",") if p.strip()]
        missing = [p for p in value if not Path(p).expanduser().exists()]
        if missing:
            raise ValueError(f"Not found: {missing[0]}")
    target[key] = check(key, value, name or "all repositories")


def shown(value) -> str:
    return ("on" if value else "off") if isinstance(value, bool) else value if isinstance(value, str) else ", ".join(value)


def listing(config: dict, repo: dict | None) -> list[dict]:
    """What the settings screen shows for one repository, or for all of them."""
    values = resolve(config, repo or {"name": "all repositories"})
    own = repo or config.get("defaults", {})
    return [{**{k: s[k] for k in ("key", "section", "label", "about")}, "value": shown(values[s["key"]]), "own": s["key"] in own,
             "options": [{"value": v, "label": label} for v, label in s["options"]]}
            for s in ALL if not s["app_only" if repo else "repo_only"] and s["agent"] in (None, values["agent"])]
