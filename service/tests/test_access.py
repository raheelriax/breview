"""What an agent may read."""

from agents import access, workspace
from tests.helpers import git, work


root = work.resolve()
(root / "leak").symlink_to("/etc")
assert not workspace.brings_index(root)
(root / ".CodeGraph").mkdir(); (root / ".CodeGraph/config.json").write_text("{}"); git("add", "-f", ".CodeGraph")
assert workspace.brings_index(root)
git("rm", "-rqf", "--cached", ".CodeGraph")
for tool, args in [("Read", {"file_path": str(root / "a.ts")}), ("Glob", {"pattern": "**/*.{ts,tsx}"}), ("Grep", {"pattern": "/x..", "glob": "*.ts"}),
                   (access.CODEGRAPH, {"query": "a"})]:
    assert access.allowed(root, tool, args), (tool, args)
for tool, args in [("Read", {"file_path": "/etc/passwd"}), ("Read", {"file_path": "../x"}), ("Read", {"file_path": "~/x"}), ("Read", {"file_path": "\ufeff/etc/passwd"}),
                   ("Read", {"file_path": "\ufeff~/x"}), ("Glob", {"pattern": "\ufeff/etc/*"}), ("Grep", {"pattern": "x", "glob": "\u00a0/*"}),
                   ("Read", {"file_path": " /etc/passwd"}), ("Read", {"file_path": "a.ts\0"}), ("Glob", {"pattern": " /etc/*"}), ("Read", {"file_path": "leak/passwd"}),
                   ("Grep", {"pattern": "x", "path": "/"}), ("Grep", {"pattern": "x", "glob": "../*"}), ("Glob", {"pattern": "{../,}*"}),
                   ("Glob", {"pattern": "/etc/*"}), (access.CODEGRAPH, {"query": "a", "projectPath": "/"}), ("Bash", {"command": "ls"}),
                   ("Write", {"file_path": str(root / "a.ts")})]:
    assert not access.allowed(root, tool, args), (tool, args)
