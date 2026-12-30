"""Runs Codex and OpenCode, which are programs rather than libraries, so that they can only read the pull request's files."""
import asyncio, json, os, re, threading
from pathlib import Path

NAMES = ("codex", "opencode")
ONE_AT_A_TIME = threading.Lock()
KEYS = ("OPENAI_API_KEY", "CODEX_API_KEY")
FORM = (
    "You have no tools for saving notes. When finished, reply with one JSON object and nothing else: "
    '{"files": [{"path": "", "about": ""}], "notes": [{"path": "", "side": "new or old", "first": 1, "last": 1, "kind": "explain, concern or bug", "text": ""}]}. '
    "files holds what describe_file would get, and notes holds what add_note would get."
)


def indexable(repo: dict) -> bool:
    """These programs search the files themselves, so only the other agents get the code index."""
    return repo["use_index"] and repo["agent"] not in NAMES


def codex(model: str, root: Path, system: str, folders: tuple) -> tuple[list, dict, Path]:
    reads = "".join(f", {json.dumps(str(f), ensure_ascii=False)}=\"read\"" for f in folders)
    rules = ("project_doc_max_bytes=0", 'approval_policy="never"', 'default_permissions="breview"', 'shell_environment_policy={inherit="core"}',
             'permissions.breview={filesystem={":minimal"="read", ":workspace_roots"={"."="read"}' + reads + "}, network={enabled=false}}")
    command = ["codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--no-subagents", "--web-search", "disabled", "-C", str(root)]
    for rule in rules:
        command += ["-c", rule]
    return command + (["-m", model] if model else []) + ["-"], {k: v for k, v in os.environ.items() if k not in KEYS}, root


def opencode(model: str, root: Path, system: str, folders: tuple) -> tuple[list, dict, Path]:
    """Starts in an empty folder: OpenCode runs plugins found where it starts, and a pull request can contain one."""
    if not model:
        raise RuntimeError("Choose an OpenCode model in Settings first")
    empty = root.parent / "empty"
    empty.mkdir(exist_ok=True)
    outside = {"*": "deny", **{f"{folder}/*": "allow" for folder in (root, *folders)}}
    rules = {"*": "deny", "read": "allow", "grep": "allow", "glob": "allow", "external_directory": outside}
    config = {"share": "disabled", "autoupdate": False, "agent": {"breview": {"mode": "primary", "prompt": system, "permission": rules}}}
    env = {**os.environ, "PWD": str(empty), "OPENCODE_CONFIG_CONTENT": json.dumps(config), "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
           "OPENCODE_DISABLE_CLAUDE_CODE": "1", "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1"}
    return ["opencode", "--pure", "run", "--agent", "breview", "-m", model, "--format", "json", "--dir", str(empty)], env, empty


def event_of(line: bytes) -> tuple[str, str]:
    """What one output line says, the same for both programs: ("text" | "status" | "error" | "", detail)."""
    try:
        event = json.loads(line)
    except ValueError:
        return "", ""
    item, part = event.get("item") or {}, event.get("part") or {}
    if event.get("type") in ("error", "turn.failed"):
        error = event.get("error") or event
        return "error", str(error.get("message") or (error.get("data") or {}).get("message") or error)
    if item.get("type") == "agent_message" and event["type"] == "item.completed":
        return "text", item.get("text", "")
    if item.get("type") == "command_execution" and event["type"] == "item.started":
        return "status", re.sub(r"^\S+ -lc ", "", item.get("command", ""))[:120]
    if event.get("type") == "text":
        return "text", part.get("text", "")
    if event.get("type") == "tool_use":
        given = (part.get("state") or {}).get("input") or {}
        return "status", f"{part.get('tool', '')} {given.get('filePath') or given.get('pattern') or ''}"[:120]
    return "", ""


async def run(brain: tuple, root: Path, prompt: str, emit, system: str, folders: tuple = ()) -> str:
    """The agent's last message."""
    name, model = brain
    command, env, start = {"codex": codex, "opencode": opencode}[name](model, root, system, folders)
    asked = f"The repository is in {root}\n\n{prompt}" if name == "opencode" else f"{system}\n\n{prompt}"
    while name == "opencode" and not ONE_AT_A_TIME.acquire(blocking=False):
        await asyncio.sleep(0.2)
    process, said, wrong = None, "", ""
    try:
        process = await asyncio.create_subprocess_exec(*command, cwd=start, env=env, limit=2 ** 25, stdin=asyncio.subprocess.PIPE,
                                                       stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        process.stdin.write(asked.encode())
        process.stdin.close()
        async for line in process.stdout:
            kind, detail = event_of(line)
            if kind == "text":
                said = detail
            elif kind == "status":
                emit({"type": "status", "text": detail.replace(f"{root}/", "")})
            elif kind == "error":
                wrong = detail
        code = await process.wait()
    except FileNotFoundError:
        raise RuntimeError(f"{command[0]} is not installed. Open the setup guide for the steps") from None
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        if name == "opencode":
            ONE_AT_A_TIME.release()
    if code or not said.strip():
        raise RuntimeError(wrong or f"{command[0]} stopped without an answer")
    return said.strip()


def reply_in(text: str) -> dict:
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def notes_in(text: str, check) -> list[dict]:
    """The valid notes in a reply. check raises ValueError or TypeError for a bad one, which is left out."""
    try:
        reply = reply_in(text)
        given = [{**f, "kind": "about"} for f in reply.get("files", [])] + list(reply.get("notes", []))
    except (ValueError, TypeError, AttributeError):
        raise RuntimeError("The agent did not return its review in the expected form. Try a larger model") from None
    good = []
    for item in given:
        try:
            good.append(check(item))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return good
