"""The setup guide: each step with the command to run, and a check of whether it is already done."""
import json, shutil, subprocess, urllib.request
from concurrent.futures import ThreadPoolExecutor

from agents import sdk


LINKS = {"claude": "https://code.claude.com/docs/en/setup", "codex": "https://developers.openai.com/codex/cli",
         "opencode": "https://opencode.ai/docs", "ollama": "https://ollama.com/search?c=tools"}


def ran(*command) -> str | None:
    """The output of a command that worked, or None."""
    if not shutil.which(command[0]):
        return None
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout + done.stderr if done.returncode == 0 else None


def ollama(path: str, body: dict | None = None) -> dict | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(sdk.OLLAMA + path, json.dumps(body).encode() if body else None), timeout=3) as reply:
            return json.load(reply)
    except (OSError, ValueError):
        return None


def signed_in() -> bool:
    try:
        return bool(json.loads(ran("claude", "auth", "status") or "{}").get("loggedIn"))
    except ValueError:
        return False


def uses_tools(model: str) -> bool:
    return bool(model) and "tools" in ((ollama("/api/show", {"model": model}) or {}).get("capabilities") or [])


def installed(name: str):
    return lambda: bool(shutil.which(name))


def step(title: str, about: str, command: str = "", check=None, link: str = "", optional: bool = False) -> dict:
    return {"title": title, "about": about, "command": command, "check": check, "link": link, "optional": optional}


def steps(name: str, model: str) -> list[dict]:
    choose = lambda about, command, check: step("Choose the model", about, command, check, LINKS[name])
    agents = {
        "claude": [
            step("Install Claude Code", "BReview uses it to talk to Claude.", "curl -fsSL https://claude.ai/install.sh | bash", installed("claude"), LINKS["claude"]),
            step("Sign in to Claude", "Opens your browser. Use the account that has your Pro, Max, Team or Enterprise plan.", "claude auth login", signed_in),
        ],
        "codex": [
            step("Install Codex", "OpenAI's coding agent. BReview runs it in its read-only sandbox.", "npm install -g @openai/codex", installed("codex"), LINKS["codex"]),
            step("Sign in to ChatGPT", "Opens your browser. Choose Sign in with ChatGPT to use your plan.", "codex login", lambda: ran("codex", "login", "status") is not None),
        ],
        "opencode": [
            step("Install OpenCode", "Works with many model providers.", "curl -fsSL https://opencode.ai/install | bash", installed("opencode"), LINKS["opencode"]),
            step("Connect a provider", "Pick a provider and sign in or paste its key. Skip this if your provider's key is already set.", "opencode auth login", optional=True),
            choose("This lists the models you can use. Copy one into Settings, under Agent. Free models may keep what you send, so check their terms before using them on private code.",
                   "opencode models", lambda: bool(model)),
        ],
        "ollama": [
            step("Install Ollama", "Runs models on this Mac, so code stays here unless you pick a cloud model.", "brew install --cask ollama-app", installed("ollama"), "https://ollama.com/download"),
            step("Start Ollama", "Open the Ollama app, or run this and leave it open.", "ollama serve", lambda: ollama("/api/tags") is not None),
            choose("Download a model that supports tools, then type its name in Settings, under Agent. Set its context length to 64k or more. Small models miss more.",
                   "ollama pull qwen3-coder", lambda: uses_tools(model)),
        ],
    }
    index = [step("Install codegraph", "Optional. Helps the agent find what calls a piece of code.", "npm install -g @colbymchenry/codegraph", installed("codegraph"), optional=True)]
    return [
        step("Install the GitHub CLI", "BReview reads and posts reviews through it.", "brew install gh", installed("gh"), "https://cli.github.com"),
        step("Sign in to GitHub", "Opens your browser. BReview never sees your password.", "gh auth login", lambda: ran("gh", "auth", "token") is not None),
        *agents[name], *(index if name in ("claude", "ollama") else []),
    ]


def listing(name: str, model: str) -> list[dict]:
    found = steps(name, model)
    with ThreadPoolExecutor() as pool:
        done = list(pool.map(lambda s: bool(s["check"] and s["check"]()), found))
    return [{**{k: s[k] for k in ("title", "about", "command", "link")}, "state": "done" if ok else "optional" if s["optional"] else "todo"}
            for s, ok in zip(found, done)]
