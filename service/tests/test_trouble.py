"""The reason the app gets when something did not work."""
from api.trouble import why


for text, kind in {"Invalid API key · Please run /login": "signed_out", "Claude usage limit reached": "limit", "2 of 3 files reviewed. You've hit your limit": "limit",
                   "The agent stopped before finishing": "closed", "codex stopped without an answer": "closed", "codex is not installed. Open the setup guide for the steps": "told",
                   "Skill not found: x": "told", "gh: Not Found (HTTP 404)": "gone", "connection refused": ""}.items():
    assert why(RuntimeError(text)) == kind, (text, why(RuntimeError(text)))
