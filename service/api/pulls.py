"""The list of pull requests, and opening one."""
import json, subprocess
from concurrent.futures import ThreadPoolExecutor

from config import settings
from github import client, diff
from notes import share

BATCH = 400

STATES = {"A": "added", "D": "deleted", "R": "renamed"}


class Pulls:
    def list_prs(self, _args, emit):
        emit({"type": "prefs", "group": self.store.pref("group", "repo"), "then": self.store.pref("then", "none"),
              "hide_list": bool(self.store.pref("hide_list", "")), "hide_tree": bool(self.store.pref("hide_tree", "")),
              "zoom": int(self.store.pref("zoom", "100")), "sort": self.store.pref("sort", "updated"),
              "hidden": json.loads(self.store.pref("hidden", "[]")), "shut": json.loads(self.store.pref("shut", "[]")), "opened": bool(self.store.pref("opened", "")), "agent": bool(self.store.pref("agent", ""))})
        self.emit_prs(emit)
        self.visit_folder()
        with ThreadPoolExecutor(8) as pool:
            jobs = {name: pool.submit(self.refresh, repo) for name, repo in self.repos.items()}
        self.emit_prs(emit)
        for name, job in jobs.items():
            if job.exception():
                emit({"type": "error", "text": f"{name}: {job.exception()}"})

    def refresh(self, repo: dict):
        current = client.open_prs(repo)
        self.store.replace_open(repo["name"], current)
        live = {p["number"] for p in current}
        for pr in self.store.prs():
            if pr["repo"] == repo["name"] and pr["state"] == "open" and pr["number"] not in live:
                now = client.one_pr(repo, pr["number"])
                self.store.save(now)
                if now["state"] != "open":
                    self.workspaces.remove(client.bare_clone(repo, self.cache), repo["name"], pr["number"])

    def emit_prs(self, emit):
        repos = self.repos
        emit({"type": "prs", "prs": [{**p, "mode": r["after_review"], "notes": r["show_notes"], "confirm": r["confirm_submit"], "fold": r["fold_viewed"], "split": r["diff_view"] == "split"}
                                     for p in self.store.prs() if (r := repos.get(p["repo"]))]})

    def open_pr(self, args, emit):
        repo, number = self.repos[args["repo"]], int(args["number"])
        emit({"type": "status", "text": "Fetching changes"})
        with ThreadPoolExecutor(3) as pool:
            fresh, talk = pool.submit(client.one_pr, repo, number), pool.submit(client.threads, repo, number)
            clone = pool.submit(client.bare_clone, repo, self.cache)
            pr, (threads, total), clone = fresh.result(), talk.result(), clone.result()
        files, viewed = diff.parse_patch(*client.patch(clone, pr)), self.store.viewed(repo["name"], number)
        files += diff.outside(files, threads)
        self.store.save(pr)
        self.store.open_session(pr)
        start, rows, listed = 0, [], []
        for file in files:
            mine = [t for t in threads if t["path"] in (file["path"], file["from"])]
            body = [diff.row("file", file["path"]), *diff.with_threads(file, mine)]
            listed.append({"path": file["path"], "old": file["from"], "state": STATES.get(file.get("status"), "changed"), "added": file["added"], "deleted": file["deleted"],
                           "row": start, "digest": file["digest"], "viewed": viewed.get(file["path"]) == file["digest"],
                           "comments": len(mine)})
            rows += body
            start += len(body)
        emit({"type": "files", "head": pr["head"], "files": listed, "total": len(rows), "start": self.auto_start(repo, pr)})
        for at in range(0, len(rows), BATCH):
            emit({"type": "rows", "rows": rows[at:at + BATCH]})
        self.emit_answers(clone, repo["name"], number, emit)
        if repo["share"] and repo["save_notes"]:
            try:
                if share.sync(self.store, repo, clone, number):
                    self.emit_answers(clone, repo["name"], number, emit)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                emit({"type": "status", "text": f"Team notes not updated: {error}"})
        if total > len(threads):
            emit({"type": "error", "text": f"Showing {len(threads)} of {total} comment threads"})

    def auto_start(self, repo, pr) -> str:
        """Whether opening this pull request starts an agent review. Findings that post themselves are never started unasked."""
        if pr["state"].lower() != "open" or self.store.reviewed(repo["name"], pr["number"]):
            return "off"
        return "ask" if repo["auto_review"] == "on" and settings.unattended(repo) else repo["auto_review"]

    def set_custom(self, args, _emit):
        self.store.set_custom(args["repo"], int(args["number"]), str(args["name"])[:60])

    def set_viewed(self, args, _emit):
        self.store.set_viewed(args["repo"], int(args["number"]), args["path"], args["digest"], args["on"])

    def set_prefs(self, args, _emit):
        for key in ("group", "then"):
            self.store.set_pref(key, str(args[key]))
        for key in ("hide_list", "hide_tree", "agent"):
            self.store.set_pref(key, "yes" if args.get(key) else "")
        self.store.set_pref("zoom", str(int(args.get("zoom", 100))))
        self.store.set_pref("sort", str(args.get("sort", "updated")))
        self.store.set_pref("opened", "yes" if args.get("opened") else "")
        for key in ("hidden", "shut"):
            self.store.set_pref(key, json.dumps([str(name) for name in args.get(key, [])]))
