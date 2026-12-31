# Roadmap: Azure DevOps adapter + Windows-native app

## Evaluation

### GitHub coupling (bigger than the design doc suggests)

`docs/design.md` claims "GitHub and the agents each sit behind a small provider interface." That's true for
agents (`service/agents/sdk.py` et al.), but **not** for GitHub. There is no interface — `service/github/client.py`
is imported directly (`from github import client`) in ~18 files: every `service/api/*.py` module,
`agents/workspace.py`, `config/init.py`, `notes/share.py`. Those call GitHub-shaped functions directly:

- `open_prs`/`one_pr`/`search` — `gh pr list`/`gh api graphql` with GitHub's PR/search schema.
- `threads` — GitHub's `reviewThreads` GraphQL shape (resolved/outdated/diffSide).
- `submit` — POSTs to `repos/{repo}/pulls/{n}/reviews` with GitHub's event enum (`COMMENT`/`APPROVE`/`REQUEST_CHANGES`).
- `github/posting.py` (`build()`) builds that exact payload shape (`side: LEFT/RIGHT`, `start_line`/`start_side`).
- Repo identity is a hardcoded two-segment `owner/repo` string (`config/settings.py: REPO` regex, used for
  cache paths, clone URLs, `gh -R`). Azure DevOps needs **org/project/repo** (3 segments) plus a separate
  base URL (dev.azure.com vs. a server instance).
- UI copy is GitHub-specific ("posted to GitHub as comments" in the `after_review` setting description).

### What's already host-agnostic (good news)

- Diffing (`github/diff.py`) and patch/tree parsing work off local git clones, not a provider diff API — reusable as-is.
- `bare_clone`/`patch`/`changes`/`tree` are plain `git` subprocess calls against a URL — swapping the URL and
  auth (PAT instead of `gh auth`) is enough for the clone/diff path.
- Notes sharing (`notes/share.py`) pushes to a dedicated git ref (`refs/blood-review/notes`) over plain git
  push — host-agnostic as long as the user has push access and git auth is configured.
- `service/config/settings.py`'s per-repo setting model (defaults → repo override) doesn't assume GitHub.

### Windows: the blocker is the UI toolchain, not app logic

`app/` has no macOS-specific code of its own — no AppKit/Cocoa calls. It's Mac-only because it's written in
**Blood**, a pre-alpha language whose `ui`, `ui.app`, `ui.desktop` packages (external to this repo, pinned via
`package.blood`) currently only target macOS. That's a constraint of Blood's own toolchain, which this repo
doesn't control. `docs/design.md` lists "Windows and Linux" explicitly as a non-goal today.

`service/` (Python) has no such ceiling — it's plain subprocess/git/SQLite and already portable, modulo a
couple of Mac-only paths (`~/Library/...`, `~/.cache`) that need Windows equivalents.

## Roadmap

### Phase 0 — Introduce a host provider interface (no behavior change)
Refactor before adding Azure DevOps, so GitHub and ADO are two implementations, not an if/else sprinkled
through 18 files.
- New `service/hosts/` package with a `Host` protocol: `open_prs`, `one_pr`, `threads`, `bare_clone`,
  `patch`/`changes`/`tree` (can delegate to the existing git-based `diff.py` unchanged), `submit`, `viewer`,
  `lookup`/`identify`.
- Move current `service/github/client.py` behind `hosts/github.py` implementing that protocol; update the
  ~18 call sites to go through `hosts.get(repo)` instead of `from github import client`.
- Extend repo identity: `{"host": "github"|"azure", "org": ..., "project": ... (azure only), "name": ...}`.
  Replace the two-segment `REPO` regex validation with a per-host validator.
- Risk: mechanical but wide (touches most of `service/api/`). Budget this as its own PR before any ADO code.

### Phase 1 — Azure DevOps adapter
- **Auth**: PAT stored in settings (simplest, works headless); optionally detect `az devops` CLI later. No
  `gh`-equivalent dependency to install.
- **Listing/search**: ADO REST `GET .../pullrequests` with `searchCriteria` filters. ADO has no GraphQL
  search like GitHub's `is:open reviewed-by:@me` — "waiting for me" / "reviewed by me" need to be built from
  `GET pullrequests?reviewerId=` plus reviewer vote state, which is less direct than the GitHub query.
- **Diff**: reuse `diff.py` unchanged; only the clone URL (`https://{org}@dev.azure.com/{org}/{project}/_git/{repo}`)
  and auth (PAT in the URL or a git credential helper) change.
- **Threads/comments**: ADO's thread model differs (iterations, file `changeTrackingId`, thread `status`
  enum) — new parser mirroring `github/client.py:threads()`.
- **Submit**: ADO has no single atomic "review" object like GitHub's. Posting a review = create/update
  thread comments (one call each) + set the reviewer's vote (`-10`..`10`) in a separate call. This breaks the
  "everything is posted together or not at all" guarantee `docs/design.md` promises for GitHub — needs either
  a best-effort multi-call sequence with a clear partial-failure message, or accept and document the gap.
- **Ticket IDs**: title/branch regex extraction (already host-agnostic) keeps working; ADO's native
  work-item links are a nice-to-have, not required for v1.
- New `service/hosts/azure.py` + `service/tests/test_azure.py` mirroring `test_posting.py`/`test_service.py`
  coverage.

### Phase 2 — Config & UI
- Settings: per-repo "host" picker (GitHub / Azure DevOps), org/project fields for ADO, PAT entry instead
  of (or alongside) the GitHub `gh auth` flow.
- Fix GitHub-specific copy (`after_review` description, any "pull request on GitHub" strings) to be
  host-neutral.
- `breview init`/sharing: unaffected logic-wise, but needs ADO git-push auth wired the same way clone auth is.

### Phase 3 — Windows-native app
This is independent of Phase 0–2 and far larger. Two real options:
- **A: Wait on Blood.** `ui.desktop` getting a Windows backend is entirely upstream, outside this repo, and
  Blood is pre-alpha — no timeline you control.
- **B: New frontend, same service.** Rewrite `app/`'s ~45 `.blood` files in a stack with genuine Windows
  support (e.g. Tauri/Rust+WebView, or WinUI/.NET), talking to the **existing, unchanged** `service/` over
  its current local HTTP + event-stream + bearer-token protocol. This is the only path actually under your
  control, and it's why Phase 0's host interface matters: a new Windows frontend should get GitHub *and*
  Azure DevOps "for free" through the same service.
- Scope for B: full UI rewrite (diff view, tabs, threads/chat, settings, theming) — realistically months,
  not weeks. Treat it as a new project that reuses the service, not a port of the Blood code.
- `service/` portability fixes needed regardless: `~/.cache/breview`, `~/.config/breview`,
  `~/Library/Logs` → `%LOCALAPPDATA%`/`%APPDATA%` equivalents (small, mechanical).

## Sequencing

1. Phase 0 (host interface) — do this first regardless; it's valuable even before ADO exists.
2. Phase 1 + 2 (Azure DevOps) — contained to `service/` and settings, no UI rewrite. Realistic as a focused
   effort of a few weeks.
3. Phase 3 (Windows) — start only once Phase 0 has landed, so the new frontend isn't built against a
   GitHub-only service. Expect this to dwarf the ADO work in effort; scope and sequence it as its own
   project with its own plan once Phases 0–2 are done.

Don't parallelize 1–2 and 3 against the same service code — Phase 0 is the shared dependency both need.
