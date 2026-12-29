"""Agent settings and the setup guide."""

from config import guide, settings


for given, value in (("codex:gpt-5", "codex:gpt-5"), ("", ""), ("anthropic/claude", "anthropic/claude")):
    config = {}
    settings.change(config, "", "opencode_model", given)
    assert config["defaults"]["opencode_model"] == value
for wrong in ("--auto", "a b", "x\ny"):
    try:
        settings.change({}, "", "codex_model", wrong)
        raise SystemExit(f"accepted {wrong!r}")
    except ValueError:
        pass
assert settings.brain(settings.resolve({"defaults": {"agent": "ollama", "ollama_model": "m"}}, {"name": "o/r"})) == ("ollama", "m")
seen_keys = [s["key"] for s in settings.listing({"defaults": {"agent": "codex"}}, None)]
assert "codex_model" in seen_keys and "model" not in seen_keys and "ollama_model" not in seen_keys

for name, _ in settings.BY_KEY["agent"]["options"]:
    listed = guide.steps(name, "")
    assert len(listed) > 3 and all(s["about"] and (s["command"] or s["link"]) for s in listed)

sends = lambda **values: settings.unattended(settings.resolve({}, {"name": "o/r", **values}))
assert not sends() and sends(after_review="post") and sends(share=True) and not sends(share=True, save_notes=False)

whole = {"repos": [{"name": "a/b"}]}
settings.change(whole, "", "theme", "light")
assert whole["defaults"]["theme"] == "light"
assert [i["value"] for i in settings.listing(whole, None) if i["key"] == "theme"] == ["light"]
assert not [i for i in settings.listing(whole, whole["repos"][0]) if i["key"] == "theme"]
for where, bad in (("a/b", "dark"), ("", "../x"), ("", "")):
    try:
        settings.change(whole, where, "theme", bad)
        raise AssertionError((where, bad))
    except ValueError:
        pass
assert whole["defaults"]["theme"] == "light"
