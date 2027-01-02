# BReview: design

Desktop app for reviewing GitHub pull requests with an agent beside the diff. Tag the agent on a
file, line or range, ask what the code does, and get an answer based on the whole repository.

Experimental. Each person signs in with their own Claude or Codex subscription.
If it is ever offered as a product, it needs API keys or provider approval.

## Goals

- Ask about any file, line or range without leaving the review.
- Let the agent annotate a diff; dismiss a note or turn it into a review comment.
- Reuse earlier answers instead of evaluating the same code again.
- Resume a review where it was left.

Not goals for now: editing code, Bitbucket Data Center, team-shared sessions. Linux and Windows are being prepared (see Platforms) and are not released.

It has failed if diffs scroll badly, if a cached answer is shown as current after its code changed,
or if anything reaches GitHub that the reviewer did not choose to send.

## Architecture

    Blood app: UI only
       |  HTTP + event stream on 127.0.0.1, random port, bearer token
    Python service: GitHub through `gh`, git, sessions, Claude and Codex SDKs, answer cache, codegraph

- The app starts and stops the service. The token keeps other local programs and web pages from
  using the subscription.
- GitHub and git calls take seconds, so they live in the service and never block the UI.
- Blood is pre-alpha, so the toolchain version is pinned.
- Each service that keeps repositories, and each agent, sits behind a small interface.

## Layout

| Folder | What it holds |
|---|---|
| `app/core` | State, messages, the update function, and the connection to the service |
| `app/pulls` | The list of pull requests and its grouping |
| `app/tabs` | Open pull requests, and what each one keeps while another is shown |
| `app/diff` | Diff rows, the file tree and how they are drawn |
| `app/threads` | Questions, notes, comments and the comment box |
| `app/review` | Running agent reviews, the draft and the submit window |
| `app/settings` | The settings screen and the setup guide |
| `app/platforms` | What the window needs from macOS, Linux or Windows: the contract and one layer for each |
| `app/theme` | Colours, text styles, sizes, icon names and animation timings |
| `app/languages` | The texts in each language, and the file that is made from them |
| `app/ui` | The window, its layout and menus, the header and shared widgets |
| `service/api` | The HTTP server, and one file per group of requests |
| `service/agents` | Running each agent, what it may read, prompts, checkouts and reviews |
| `service/hosts` | One adapter per service, behind the contract in `contract.py`. The only place that knows `gh` or any other service |
| `service/platforms` | One adapter per operating system, behind the contract in `contract.py`. The only place that runs `pbcopy`, `open` and the like |
| `service/pulls` | What is the same for every service: parsing patches, building a review, the other pull requests, history and rule files |
| `service/localgit.py` | Plain git on a clone that is already there: diff, patch, tree, commits |
| `service/notes` | The local store, and sharing notes through git |
| `service/config` | Settings, the setup guide and `breview init` |

- `service/api/service.py` makes one object per group of requests and hands it only what it needs. The repositories and the config file belong to
  `repos.py`; every group shares that one object and none of them keeps a list of its own.
- Files ending in `_view.blood` only draw. The logic sits beside them in the same folder.
- App tests are next to the code as `*_tests.blood`. Service tests are in `service/tests`, one file per area.
- Folders in `app` share one namespace, which is how Blood's own apps are laid out.
- In the service, `api` uses the other packages and none of them use `api`.

## Origins

An origin is one connection to a service such as GitHub. `hosts.get(repo)` gives its adapter, and nothing outside `service/hosts` asks which
service it is. `python -m tests origins` fails when something does.

- An adapter lists what it can do in `Features`. Everything is off until it is turned on, so a forgotten feature is missing, not broken.
- A feature that is on needs its methods, and a method needs its feature. BReview does not start when they do not match.
- Something an origin cannot do is refused in the service too, because shortcuts and automatic posting reach the same action.
- The app gets the features of each connection in the `origins` event and asks `can(s, repo)` in `app/core/origins.blood`. What is off takes no space:
  no button, no empty line, no filter choice. The data of a feature that is off is cleared when it arrives, so views need no condition for it.
- Texts name the service with `origin_name(s, repo)`, never with a fixed name.
- After a list could not be read, `origin.signed_out(error)` tells whether the account has to sign in again. Being offline or refused is not that. The app gets
  the connections in the `signed_out` event. Home is replaced only when no other connection works.
- Adapters translate and never decide. Drafts, duplicates and wording stay in the shared code.
- Adapters answer with the frozen classes in `hosts/answers.py`. A missing field or a wrong value fails in the adapter that made it, not later in a view.
  Shared code turns them into plain data only where they are stored or sent to the app.

A connection is a service, a server and an account. `github.com` with the active account of the GitHub CLI is always there. Others are under `connections`
in the config file, without tokens, and a repository names its own with `connection`.

- Repositories on github.com are called `owner/name`. All others start with their server: `ghe.acme.example/tools/build`. `origin.path(repo)` leaves the server out.
- `hosts.find` tries the connections of a server, then the accounts signed in there. The first one that can read the repository is used.
- Another account gets its token in the environment of one command. `gh auth switch` is never used, because it changes the account for the whole Mac.
- `hosts/remotes.py` reads remotes and asks `ssh -G` which server an SSH name means. `hosts/steps.py` checks a connection. It never trusts a new server.
- `api/adding.py` turns folders and SSH addresses into repositories. What it cannot tell from a remote it asks: which remote, and what runs on a server.
  A repository whose service is not connected or not supported is saved too, and is left out of every list of pull requests.
- `api/connections.py` sends every connection with its steps to the Connections page and the setup guide. The steps come from the adapter's `setup_steps()`,
  and `posting` and `kept` are its own words for that page. The app sends back only the number of a step, never a command.
- A removed connection stays removed until the reviewer chooses an account again. Its repositories, notes and pending comments are kept.
- What runs on an unknown server is found by asking it once, without a token (`runs_on`). Only when that fails the reviewer is asked.
- The same name on two services can be two people, so the app puts the connection in front of a name when it asks for a picture (`face` in `app/ui/pictures.blood`).
- Logos are official files in `assets/services`, named `SERVICE-light.rgba` and `SERVICE-dark.rgba` (64 x 64 RGBA). Without a file the tile shows letters.

GitLab (`hosts/gitlab.py`, `hosts/gitlab_review.py`) differs from GitHub in ways that are easy to miss:

- A review is a draft for each comment, then one call that publishes them, then the summary, then the approval. The summary is a normal comment, because
  GitLab makes an open thread of a draft. When a draft is refused, the others are taken back. GitLab
  reports success even when it left a draft out or turned a request for changes into a plain review, so both are read back.
- `glab` keeps one account for each server. BReview refuses to post when it is not the account of the connection.
- GitLab runs a line that starts with `/merge` as a command. `safe` makes such lines plain text, and `neutral` undoes it for comparing.
- A comment needs the line on both sides of the diff. `posting.build` gives it as `start` and `end`.
- A thread comes without its code and without the first line of a range. `diff.hunk_to` takes the code from the patch.
- Files marked as viewed are kept in the browser there, so no other program can read them. BReview keeps its own marks for GitLab.
- `glab` refuses a port in `--hostname`, so the server goes in `GITLAB_HOST`. Tokens in the environment are left out, because they would go to every server.

Bitbucket Cloud (`hosts/bitbucket.py`) has no command-line tool, so BReview signs in itself:

- The token is only in the Keychain (`hosts/tokens.py`). `security` gets it through stdin and git through the environment, so it is never on a command line.
  The app shows dots from a second text field (`app/settings/token.blood`), so the token cannot be copied out of it.
- Comments are posted one after another, then replies, then the summary, then the verdict. After a refused one the rest still goes out, but no summary and no verdict.
  After a lost answer nothing more is sent. What did not arrive stays in the draft.
- An approval does not say which commit it is for, so the head is read again right before it.
- There is no ref for a pull request. BReview fetches its commit, which fails when the source branch is gone.
- The list shows no checks, because Bitbucket would need a request for each pull request and allows about 1000 in an hour.

To add one: write the adapter, add one line to `SERVICES` in `hosts/__init__.py`, and give `neutral` in `tests/helpers.py` its stored answers.

## Platforms

A platform is the computer BReview runs on. It works like an origin: BReview defines what it needs, and macOS, Linux and Windows each supply it or say
that they cannot. There are two contracts, because the window and the service are two programs.

- **Service:** `service/platforms/contract.py`. `platforms.here()` gives the adapter, and nothing outside `service/platforms` asks which system it is.
  `python -m tests platforms` fails when something does. An ability that is on needs its method, or BReview does not start.
- **Window:** the `Platform` service in `app/platforms/contract.blood`, with the layers `MacOS`, `Linux` and `Windows`. `main` picks one, and a build
  leaves the others out. `s.can` holds the abilities, and a control that needs one that is off is not drawn.
- The service sends its abilities to the window in the `platform` event, before the list.
- An action that is off is refused in the service too, with what to install when that helps.

| | macOS | Linux | Windows |
|---|---|---|---|
| Copy | Yes | With wl-clipboard, xclip or xsel | Yes |
| Open links | Yes | With xdg-utils | Yes |
| Pictures of people | Yes | With Pillow | With Pillow |
| Choose folders and files | Yes | With zenity or kdialog | Yes |
| Show in the file manager | Yes | With xdg-utils | Yes |
| Notifications | Yes | With notify-send 0.8 or newer | No |
| Keep a Bitbucket token | Keychain | With secret-tool | Credential Manager |

To add one: write both adapters, add a branch to `find` in `service/platforms/__init__.py` and one to `main`.

- Blood has no Linux or Windows shape for some of the macOS symbols. `app/platforms/signs.blood` gives a character for each of those.
- `run.sh`, `install.sh`, `uninstall.sh` and `release.sh` work on macOS and Linux. On Linux the archive brings its own `libwgpu_native.so`.
- The service reads and writes files as UTF-8. Python on Windows does that only with `PYTHONUTF8=1`, so whatever starts the service there has to set it.
- Blood 0.0.28 to 0.0.30 cannot build an app with `ui.desktop` on Windows ([the bug](https://github.com/anomalyco/blood/issues/214)). The fix is merged, but not released yet.
- Blood has no dialogs or notifications on Linux, so the service provides them. The window sends `/desk` a request, which stays open until
  the dialog is closed or the notification is gone.
- On Linux, `notice.sh` shows the notification and lives on when BReview quits. A click then starts BReview with that pull request.

Still missing: scripts and notifications for Windows.

## Themes

Views never contain a colour, size, font, icon name or animation timing. They use the names in `app/theme`:

| File | What it holds |
|---|---|
| `theme.blood` | The list of colours, named by what they are used for |
| `dark.blood`, `light.blood` | One theme each |
| `themes.blood` | The themes to choose from in Settings |
| `tints.blood` | The agent's colours to choose from, each with a dark and a light version |
| `type.blood`, `sizes.blood`, `icons.blood` | Text styles, spacing and sizes, and icon names, shared by all themes |

To add a theme, copy `dark.blood`, rename its function, change the colours and add one line to `themes.blood`. It then appears
under Settings, Appearance. A missing colour does not compile. `python -m tests design` fails when a view has a value of its
own, or when text in any theme has a contrast below 4.5:1.

## Languages

Texts of the app are in `app/languages`, one JSON file per language with the same keys. `blood run breview.languages.main`, started in `app`,
makes `texts.blood` from them with the library [blood-i18n](https://github.com/FernandoX7/blood-i18n). Never edit that file by hand.

- The key `theme.dark` becomes the function `tr.theme_dark(spoken(s))`, so a wrong key does not compile.
- A key that is missing in one language is refused, and a test fails when `texts.blood` is older than the JSON files.
- A text with a number holds a whole sentence for each form, never a word with an "s" added.
- Logic never looks at a translated text. It compares keys.
- Code, branch names, output of git, pull requests and prompts for agents are not translated.
- Make the file before the code uses a new key, because the generator is compiled together with the app.
- For Home the service sends facts and times as keys and numbers. `moments.blood` has the words.
- Headings such as `TABS_AREA` are also the keys that folding is saved under. `heading_words` translates them on the screen only.
- The service knows the names of settings in English. `setting_words` in `languages.blood` has the translated ones.

To add a language, add its JSON file, its key in `LANGUAGES` in `make.blood`, and its name in the `language` setting in `service/config/settings.py`.

## Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| Blood drives the `claude` and `codex` CLIs | One runtime, but we maintain the protocols | Rejected |
| Node service using the SDKs | Official SDKs | Rejected in favour of Python |
| Python service using the SDKs | Official SDKs for both, adds a second runtime | Chosen |

## Repository access

The service keeps its own bare clone per repository in `~/.cache/breview`, seeded from a local clone
when there is one. Diffs come from it. When the agent is first asked about a PR, the PR gets a detached
worktree at its head commit. The user's checkout is never touched.

PR code is untrusted. Agents get read and search tools only, and project settings and hooks from the
PR are not loaded. Git LFS is off in worktrees, because a PR can name the server it downloads from.
Hidden and direction-changing characters are shown as their code.

The agent also gets the repository's other pull requests: up to 100 open ones and the 30 merged last. To save tokens, the prompt lists
only the few that change the same files. The rest are in an index file, with a file for each description and diff, which the agent
searches only when the question needs it. An agent review hears about them only when some change the same files. They are loaded again after five minutes, and only what changed is written.

Pull requests of other repositories are for chats and questions only, never for an agent review, because a review can be posted.
One is read when the reviewer names it, or when Claude or Ollama asks for it. The agent may pick only from repositories in the app
that use the same agent and model, so code never goes to a model that was not chosen for it.

Saved data is readable only by the user. Python packages are pinned with hashes: to update them, change
`service/requirements.in` and run the command at the top of `service/requirements.txt`.

## Sessions

One session per PR: threads, drafts, viewed files, status. Group by repo (default), author, ticket ID
or custom group, with an optional second level.

- Ticket IDs come from the title, then the branch, then the description, using a pattern per repo.
- Ticket groups span repositories. A PR with several tickets appears under each.
- Placeholders such as `AB-0000` count as no ticket.
- Merged and closed PRs are not listed, unless they have pending comments, have a tab, or the State filter asks for them.

## Answer cache

SQLite. An answer stores its question, code range, provider, model, and the content hash of every
file the agent read.

| Situation | Result |
|---|---|
| Same question, all hashes match | Saved answer, no agent call |
| New question on the same code | Agent starts from the earlier answers |
| Any hash differs | Marked outdated; agent rechecks from the old answer |

Re-ask always skips the cache. Searches can depend on files that were not opened, so an answer that
used search is also tied to the PR's head commit.

## Annotations

Everything known about a file or line shows in the diff: file summaries, agent notes and saved answers. Clicking one opens
its thread, and a follow-up carries the whole thread.

- The agent saves notes one at a time through two tools, which reject files and lines outside its part of the diff.
- A file is reviewed again only when its change differs from the one last reviewed.
- An annotation stores the code it is about. The app finds that code again after a push; if it is gone, the annotation moves to
  the file header, marked outdated.
- Annotations from other pull requests in the same repository show when the file matches and the code is still there.

## Reviews

- Without rules from the reviewer, a review is ours: the diff is split into parts, and each part gets an agent that describes the files
  and adds a few notes.
- With rules (a command, a skill or any prompt), the rules lead. One agent gets the whole pull request and follows them in their own
  order. The app knows no repository's rules: `agents/whole.py` only says what the agent can read and where its findings go.
- Rule files are read from the default branch, so a pull request cannot change the rules it is reviewed by. The service copies them, the
  history of the changed files and the diffs that are too long for the prompt into `~/.cache/breview/material`.
- Rules often start with `git` or `gh` commands. There is no shell: running a command could run the pull request's code. `github/lookups.py`
  holds the few questions allowed instead: history, blame and one commit, only within the pull request's own history. Its state and check
  results are in the prompt. Codex and OpenCode cannot get such tools, so they find the blame of the replaced lines in a file.
- Rules often say to post, run or start something. The agent has no tool for that. Findings become notes with the rules' own word for how
  serious they are, and the report goes to the chat. What happens next is only up to the "After a review" setting.
- The report fills in the summary of a draft. It is never posted automatically, because nobody has read it.

## Look

- The layout, colours and wording follow GitHub's pull request page. All colours come from one `Theme` value, so a new theme is a
  new function in `app/theme/`.
- A conversation is one row of the diff list. `thread_height` must match what `draw_thread` draws, because the list places rows by
  the heights it is given.
- There is one text box, `text_box` in `app/threads/text_box.blood`, for comments, the review summary, the chat and the review
  prompt. Blood has no multi-line editor for this kind of window, so the box takes the raw keys and mouse itself: `composer.blood`
  holds the text, selection and undo, `keyboard.blood` the keys, `formatting.blood` the Markdown tools.
- A new line in the box resizes only its own row. The page scrolls only when the line being typed would leave the screen.

## Settings

- `service/config/settings.py` lists every setting. The app draws whatever it is sent, so a new setting needs no change in the app.
- A repository's own value wins over the one for all repositories, which wins over the default.
- Sharing can only be turned on per repository, because it publishes to other people.
- Notes made while saving is off are marked, and removed when the app next starts. They are never shared.

## Updates

- `service/config/updates.py` compares the running version with the latest GitHub release, and has Homebrew install it. The app does not
  replace its own files, because Homebrew would then record the wrong version.
- The old version stays on disk, so the open window and its reviews keep working. Homebrew removes it in a later cleanup.
- An install goes on when the app quits. What Homebrew said is in `~/.cache/breview/update.log`.
- A clone on `main` without changes only fetches the release. When the app quits to restart, `run.sh` moves the clone to it and builds it.
- An unpacked archive has a file `package` with its kind, such as `linux-x86_64`. The release is unpacked into its folder `next`. On a restart,
  `run.sh` puts that in place, and keeps the old one as `previous`.
- The app never restarts by itself.
- Before that, the app hands its tabs, scroll positions and unsaved text to the service (`app/tabs/keep.blood`), and quits only once they are
  stored. The next start gets them once. Text whose lines are gone goes to the chat box.
- A review or an answer that is running stops at a restart, so the app asks first. The review shows as stopped, and the question goes back in
  its box.
- The cross on the sign hides one version. An install that failed by itself shows only on the About page.
- A copy built from source only learns that there is a new version.

## Pull request status

- Checks, conflicts, the review decision and labels come from one GraphQL query (`service/hosts/github_status.py`). The agent is told the same.
- GitHub also lists runs that a newer run replaced. Only the latest run of each check counts.
- The list asks once per repository. The open pull request asks again every 2 minutes, every 30 seconds while checks run, and after a few
  seconds while GitHub is still working out conflicts.
- A failed refresh keeps the last known status and says how old it is.
- Rows of the open checks do not move under the pointer: news waits until it leaves.
- Failed checks and conflicts warn before an approval and never block it.

## Submitting reviews

- Asked for a comment, the agent writes it as a block with its file and lines (`service/agents/comments.py`). The service takes the block out
  and puts it in the draft on those lines. This works with every agent, because it needs no tool.
- Only a click on Post now posts it. The agent reads text that others wrote, which could ask it to post something.
- Post now posts that one comment and leaves the rest of the draft and its summary alone.
- A note keeps the state of its comment: pending or posted. It is not offered again, also after an edit, and later reviews are told what was posted.
- Before posting, the service asks GitHub for your own comments on the pull request, and leaves out any with the same text on the same line.
- Drafts live in the local store. The service builds one GitHub review from them, so everything is posted together or not at all.
- A submit names the commit and the comments that were on screen. It is refused if either changed.
- A failed submit is never retried, because GitHub may have accepted it before the reply was lost.
- Text posted without a person reading it is escaped to plain text.
- A comment whose code is no longer in the diff goes into the review summary with its file name.

## Sharing notes

- Notes are commits on `refs/blood-review/notes`, pushed directly and never forced. A lost race is fetched and tried again.
- Each person writes only `notes/PR/LOGIN.json`, so merging never has a conflict.
- Commits use the name and email from the person's own checkout.
- Shared files are untrusted: malformed notes are dropped, hidden characters are shown, and the agent gets them as background.
- A teammate's finding never enters your draft unless you add it. A file they reviewed is still reviewed by your own agent.

## Code index: codegraph only

Tested on a large TypeScript repository with a 33-file PR, against grep.

| | codegraph 1.6.0 | gortex 0.64.15 | graphify 0.9.48 |
|---|---|---|---|
| First index | 18s | 74s | 75s |
| New PR worktree | 13s | 3.5s | 86s (under load) |
| Direct callers of a common hook | 8 of 8 | 8 of 8 | 8 of 8 |
| Deleted hook gone after update | Yes | Yes | No |
| Callers of a store-object method, 6 files | Not found | 1 of 6 | No match |
| Background memory | None | About 1.4 GB | None |

A PR worktree copies the base index, then syncs in the background. Agents also get grep and must use
it before claiming that nothing calls a symbol. The index sits behind an interface; gortex is the
fallback if cross-repo tracing becomes important.

## Agents

| Agent | How it runs | What keeps it read-only |
|---|---|---|
| Claude | Agent SDK | Our own check on every tool call |
| Ollama | The same SDK, pointed at Ollama on this Mac | The same check |
| Codex | `codex exec` | Codex's sandbox: reads the worktree only, no network, no environment secrets |
| OpenCode | `opencode run` | Its permission rules, read tools only |

- OpenCode runs plugins from the folder it starts in, even with project config turned off. It starts in an empty folder
  and gets the worktree as the only outside folder it may read.
- Worktrees are checked out with symlinks as plain text, because OpenCode follows them.
- OpenCode fails when two copies start together, so it runs one at a time.
- Codex and OpenCode return a review as JSON. Every note goes through the same checks as Claude's.
- Answers are typed out by the app. Agents often send text in one piece: Claude's Sonnet and Opus after every tool they use, Codex and
  OpenCode always. With reduced motion the text appears as it arrives.

## Next

More themes, and hosts other than GitHub.

## Releasing

1. Raise the version in `assets/Info.plist` and `app/package.blood`, and merge that.
2. On `main`, run `./release.sh`. It packs the last commit into `build.noindex/release`: the archive and `breview.rb`.
3. `gh release create vVERSION build.noindex/release/breview-VERSION-arm64.tar.gz --generate-notes`. The `Linux` workflow then builds the archive for Linux and attaches it, which takes some minutes.
4. Copy `breview.rb` to `Formula/` in `raheelriax/homebrew-tap` and push it.

The app is not signed with an Apple developer certificate. That is why it is a formula and not a cask: macOS blocks unsigned
apps from casks, but not files that a formula installs.
