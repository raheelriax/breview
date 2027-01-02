<div align="center">

<img src="assets/logo.png" alt="" width="112">

# BReview

**Your review and the agent's, side by side in one diff.**

A native app for pull requests on GitHub, GitLab and Bitbucket. The agent reads ahead and leaves notes on the lines.<br>
You read the code, question it, and decide what gets posted.

[![Latest release](https://img.shields.io/github/v/release/raheelriax/breview?label=release)](https://github.com/raheelriax/breview/releases/latest)
![Apple Silicon, macOS 15 or newer](https://img.shields.io/badge/macOS_15+-Apple_Silicon-555)
![Linux, as a preview](https://img.shields.io/badge/Linux-preview-555)
[![MIT license](https://img.shields.io/github/license/raheelriax/breview)](LICENSE)

`brew install raheelriax/tap/breview && breview install`

[Get started](#get-started) · [Services](#github-gitlab-and-bitbucket) · [Linux and Windows](#mac-linux-and-windows) · [Guide](docs/guide.md) · [Setup](docs/setup.md) · [Design](docs/design.md)

</div>

![A pull request in BReview: the diff in the middle, an agent note and a comment box under the lines they are about, and the list of notes beside it](docs/images/notes.png)

## Two reviews, one screen

Reading a big pull request alone is slow, and it is easy to miss things. Handing it to an agent is fast, but then you have a
list of findings about code you never read. BReview puts both in the same place, so each covers for the other.

| | You | The agent |
|---|---|---|
| **Good at** | Judgement, intent, what the team agreed on | Reading every file, finding callers, checking the details |
| **In BReview** | Read the diff, comment, reply, approve or request changes | Explains each file, flags bugs and concerns on the exact lines |
| **On the pull request** | You decide what is posted | Findings wait in your draft until you submit |

Agent notes, your questions, your comments and your teammates' comments sit in **one conversation under the lines they are
about**. No second window, no pasting code into a chat.

## How a review goes

1. **Open a pull request.** It starts on Overview: what it is for, which threads are open and what people said.
2. **Press Start agent review.** The agent says what each file is for and pins notes to lines while you start reading.
3. **Ask about anything.** Point at a line, press `A` and ask "what calls this?". It looks through the whole repository, not
   just the diff.
4. **Write your own comments.** Press `C`. The box has a Markdown toolbar and a preview, and can suggest a change.
5. **Keep what is right.** Edit or delete the agent's findings, and add any answer to your review with one click.
6. **Submit once.** One review with your comments, your replies, your summary and your verdict.

New commits? Start the review again and it only looks at the files that changed. Notes move with their code.

## A closer look

### Overview: the whole discussion on one page

The description, every thread in the code and the conversation, with a mark on what is new since your last visit. Reply and
resolve without leaving the page, or in the diff. A reply can wait for your review or be posted at once. Press `O` to go between
Overview and the diff; both keep their place.

![The Overview page, with a reply being written in a thread and a tick to resolve the thread with it](docs/images/overview.png)

### Chat: ask about the whole pull request

"What should I read first?" "What could break?" "Does another pull request undo this?" Every pull request has its own private
chat, and answers link to the lines they are about.

![The chat beside the diff, answering what to read first with links to files and lines](docs/images/chat.png)

### Home: what needs you, across all your repositories

Reviews to submit, pull requests waiting for you, new commits since your last review and what the agent found while you were
away. The list beside it can be filtered, grouped and sorted, and shows failed checks, conflicts and review decisions.

![Home, with counts of reviews at the top and lists of pull requests that need attention](docs/images/home.png)

The shop in these pictures is made up. The agent's review and answer on its "Retry failed refunds" are real, including the bug.

## GitHub, GitLab and Bitbucket

Use one of them or all at once, also with several accounts. BReview shows only what a service can do, and calls things by the
service's own name.

![The Connections page, with GitHub, GitLab and Bitbucket connected](docs/images/connections.png)

| | GitHub | GitLab | Bitbucket Cloud |
|---|:-:|:-:|:-:|
| Your own server | Yes, Enterprise | Yes | |
| Comment, reply and resolve | Yes | Yes | Yes |
| Approve and request changes | Yes | Yes | Yes |
| How a review is posted | All at once | All at once | One comment after another |
| Checks and conflicts | Yes | Yes | Yes |
| Labels | Yes | Yes | |
| Viewed files in step with the website | Yes | | |
| Agent notes shared with your team | Yes | | |
| You sign in with | GitHub CLI | GitLab CLI | API token, kept in your Mac's Keychain or your keyring |

GitLab and Bitbucket are new. Bitbucket, and approving on GitLab, have only been tested with sample data so far, so please
[open an issue](https://github.com/raheelriax/breview/issues) if something is wrong. Bitbucket Data Center and Azure DevOps are
not supported yet.

## Mac, Linux and Windows

BReview is made for the Mac. Linux is a preview that you [build yourself](#linux-preview): it starts, but has hardly been used on a real
desktop yet. Windows is being prepared, and waits for
[a fix in Blood](https://github.com/anomalyco/blood/issues/214).

What a system cannot do yet is left out of the app, so you do not run into it:

| | Mac | Linux | Windows |
|---|:-:|:-:|:-:|
| State | Released | Preview | In the works |
| Copy and open links | Yes | Yes, see [what it needs](#linux-preview) | Yes |
| Choose folders, and show them in the file manager | Yes | Yes | Yes |
| Notifications | Yes | Yes | |
| Pictures of people | Yes | Yes | Yes |
| Keeps a Bitbucket token | Keychain | Keyring | Credential Manager |
| Updates itself | With Homebrew, or from a clone | Yes | |

## Why you might like it

**The agent is yours**

- **Uses the one you already have.** Claude, Codex, OpenCode, or a local model with Ollama. Sign in with your Claude or
  ChatGPT plan; no API key needed.
- **Follows your team's rules.** Give each repository its own review command, prompt or skill files, such as
  `/review-pr focus on security`.
- **Only reads.** It cannot edit your code or approve a pull request. Nothing is posted until you submit, unless you turn that on.
- **Turns a talk into a comment.** Ask it to post what you agreed on. It puts the comment on the right lines, and one click
  posts it.
- **Remembers.** Answers are saved with the code and reused until that code changes.

**It fits a busy day**

- **Several reviews at once.** Start one, read another. A Mac notification tells you when a review is done, when the agent
  answers, or when something could not be posted.
- **Nothing gets lost.** If a service does not answer or you are signed out, your comments stay in the draft.
- **Your way of reading.** One column or two, dark or light, and keys for what you do most.

**It stays on your computer**

- BReview has no server of its own. It talks to the services you connect and to the agent you pick.
- What you ask the agent is never posted unless you add the answer to your review.

## Get started

You need a Mac with Apple Silicon and macOS 15 or newer. On Linux, go to [Linux (preview)](#linux-preview).

### Install with Homebrew

    brew install raheelriax/tap/breview
    breview install

Homebrew only adds the `breview` command. `breview install` makes it an app you can open like any other:

- It puts BReview in the Applications folder of your home folder, `~/Applications`. Press Cmd+Space and type BReview.
- The first time, it downloads the Python packages the agent needs. They get a folder of their own, so your other Python
  projects are not touched.
- It remembers where your agent and tools such as `gh` and `glab` are installed, because apps opened from Spotlight do not
  know your terminal's `PATH`.

It needs no password. You can also skip it and start BReview by typing `breview` in a terminal.

BReview looks for a new version when it opens and every hour, and has Homebrew install it in the background. You get it the next time
BReview opens. To decide yourself, turn off "Update BReview automatically" under About in Settings and run `brew upgrade breview`. Versions up to
0.3.0 cannot update themselves, so run that once.

### Build from source

You need [Blood](https://blood-lang.org), Python 3.11 or newer, and `~/.local/bin` on your `PATH`.

    git clone https://github.com/raheelriax/breview.git
    mkdir -p ~/.local/bin
    ln -s "$PWD/breview/run.sh" ~/.local/bin/breview
    breview install

A clone on `main` without changes gets new versions like a Homebrew copy does, and builds them when you restart. BReview builds itself again when its code changed, so after a `git pull` you only open it again. If you move the folder, make the
link again and run `breview install`.

### Linux (preview)

It is checked on Ubuntu 24.04 with an Intel or AMD processor. An older version of Blood opened windows
without a title bar on GNOME with Wayland, which is Ubuntu's standard desktop. We have not checked if that is solved
([the report](https://github.com/anomalyco/blood/issues/13425)).

1. Install [Blood](https://blood-lang.org), Python 3.11 or newer with `venv`, and what Blood needs to draw a window:

       sudo apt install clang-19 lld-19 pkg-config python3-venv libwayland-dev libfreetype-dev libharfbuzz-dev \
         libfontconfig-dev libxkbcommon-dev libxkbcommon-x11-dev libxcb1-dev libxcb-randr0-dev mesa-vulkan-drivers

   Blood calls `clang`, so make that name lead to version 19. It also needs version 29 of
   [wgpu-native](https://github.com/gfx-rs/wgpu-native/releases), unpacked into `/usr/local`.
2. Install the tools BReview uses: `gh` or `glab` for your service, `xdg-utils` to open links and folders, `wl-clipboard` or `xclip`
   to copy, `zenity` or `kdialog` to choose folders, `libnotify-bin` 0.8 or newer for notifications, and `libsecret-tools` to keep a Bitbucket
   token. BReview leaves out what has no tool.
3. [Build from source](#build-from-source) like on a Mac. `breview install` adds BReview to your app menu.

BReview finds new versions itself. It moves your clone to the release and builds it when you restart, as long as the clone is on `main` and
has no changes. Otherwise, run `git pull` and open BReview again.

Releases after 0.5.0 get a ready-made archive for Intel and AMD processors, `breview-VERSION-linux-x86_64.tar.gz`. It needs Python and the
tools of step 2, but not Blood. Unpack it where it can stay, and run `./run.sh install` in it. It updates itself too: a restart puts the new
version in the same folder, and keeps the old one in `previous` until the next update. Keep no files of your own in that folder.

### First start

Open BReview from Spotlight or your app menu, or run `breview`. A guide asks three things:

1. **Your repositories.** Choose the folders you cloned, or add them by name. BReview reads where their pull requests are.
2. **Your accounts,** only for the services those repositories use.
3. **Your agent.**

The same steps are in [docs/setup.md](docs/setup.md).

Run `breview install` again if BReview can no longer find a tool you reinstalled.

### Add your repositories

To always list a repository, press "Add repository" in Settings. Choose one or more folders, clone it with an SSH address, or type
`OWNER/NAME` or its web address if you have no clone.

To look at one just now, start BReview inside its clone. It is listed until you close BReview:

    cd path/to/your/repo
    breview

You can also go straight to one pull request:

    breview OWNER/REPO#NUMBER

#### Share the agent's notes with your team

This is optional and works for repositories on GitHub. Run `breview init` inside a repository when your team wants to see each
other's agent notes:

    cd path/to/your/repo
    breview init

- It adds the repository to your list and turns on "Share notes with your team" for it.
- From then on, the agent's file summaries and findings are pushed after each review, and your teammates' are fetched when you
  open a pull request. Your questions, chats and unsent drafts are never shared.
- The notes are kept in the repository on GitHub, outside its branches, so they add no commits or pull requests. You need push
  access.
- Every teammate who wants to take part runs it once too. If BReview is open, restart it.

Anyone who can read the repository can read these notes. That is why a public one is refused unless you run
`breview init --public`. You can turn sharing off in Settings, but notes that were already shared stay there.

Everything else, from keys and settings to sharing notes, is in the [guide](docs/guide.md).

### Uninstall

Quit BReview, then choose what happens to your data:

| Command | What it does |
|---|---|
| `breview uninstall` | Removes the app and everything it downloaded. Keeps your settings, saved answers, chats and unsent comments for when you come back. |
| `breview uninstall --all` | Removes everything, including comments you have not submitted. |

Both list what they delete and ask before they start. With Homebrew, they also remove the package. Built from source? Delete the
folder and the link yourself afterwards.

Reviews you posted and notes you shared with your team stay where they are. `gh`, `glab`, Python and your agent are not touched.
A Bitbucket token stays in your Keychain or keyring; to delete it, remove the connection in Settings before you uninstall.

<details>
<summary>Where BReview keeps its files</summary>

| Folder or file | What is in it | Kept without `--all` |
|---|---|---|
| `~/Applications/BReview.app` | The app that Spotlight opens | |
| `~/Library/Application Support/breview` | Downloaded Python packages | |
| `~/Library/Logs/breview.log` | The log of the last start | |
| `~/.local/share/breview` | On Linux: the packages, the log and what the app menu opens | |
| `~/.local/share/applications/breview.desktop` | On Linux: BReview in the app menu | |
| `~/.cache/breview` | Copies of repositories, which can be downloaded again | |
| `~/.cache/breview` | Saved answers, chats, unsent comments and pictures | Yes |
| `~/.config/breview` | Settings | Yes |

</details>

## Develop

[Build from source](#build-from-source) first. The checks:

    (cd service && .venv/bin/python -m tests)
    (cd app && blood check && blood test)

`python -m tests review sharing` runs only those files. The app is written in Blood and the agent service in Python; how it is
laid out is in [docs/design.md](docs/design.md#layout).

Want to help? Read [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
