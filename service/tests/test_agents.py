"""Stopping an agent, and the limits given to Codex and OpenCode."""
import asyncio, json, tempfile
from pathlib import Path

from agents import cli, review, sdk


async def slow():
    try:
        await asyncio.sleep(30)
    finally:
        ended.append(True)


async def quick():
    return "ok"

ended = []
assert asyncio.run(sdk.until_stopped(quick(), lambda: False)) == "ok"
try:
    asyncio.run(sdk.until_stopped(slow(), lambda: True))
    raise AssertionError("the agent kept running")
except sdk.Stopped:
    assert ended == [True]

tree = Path(tempfile.mkdtemp()) / "tree"
tree.mkdir()
command, env, start = cli.opencode("p/m", tree, "s", ())
rules = json.loads(env["OPENCODE_CONFIG_CONTENT"])["agent"]["breview"]["permission"]
assert start != tree and env["PWD"] == str(start) and not list(start.iterdir()) and str(tree) not in command
assert rules["*"] == "deny" and rules["external_directory"] == {"*": "deny", f"{tree}/*": "allow"}
command, env, start = cli.codex("", tree, "s", ())
assert {"--ephemeral", "--ignore-user-config", "--ignore-rules", "project_doc_max_bytes=0", 'default_permissions="breview"'} <= set(command) and "-m" not in command
assert not any("write" in part or "danger" in part for part in command)

assert cli.event_of(b'{"type":"item.completed","item":{"type":"agent_message","text":"hi"}}') == ("text", "hi")
assert cli.event_of(b'{"type":"text","part":{"text":"hi"}}') == ("text", "hi")
assert cli.event_of(b'{"type":"error","error":{"name":"E","data":{"message":"no"}}}') == ("error", "no") and cli.event_of(b"noise") == ("", "")
mine = {"a.ts": {"path": "a.ts", "rows": [{"k": "add", "o": 0, "n": 3, "t": "x"}]}}
pick = lambda item: review.described(mine, item) if item["kind"] == "about" else review.checked(mine, item)
found = cli.notes_in('Here:\n{"files":[{"path":"a.ts","about":"A"},{"path":"/etc/passwd","about":"B"}],"notes":[{"path":"a.ts","side":"new","first":3,"last":3,"kind":"bug","text":"T"},'
                     '{"path":"a.ts","side":"new","first":9,"last":9,"kind":"bug","text":"T"},{"path":"a.ts"},7]}', pick)
assert [(n["path"], n["kind"]) for n in found] == [("a.ts", "about"), ("a.ts", "bug")]
try:
    cli.notes_in("no json", pick)
    raise SystemExit("accepted a review without JSON")
except RuntimeError:
    pass
