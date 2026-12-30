<div align="center">

<img src="assets/logo.png" alt="" width="112">

# BReview

**Your review and the agent's, side by side in one diff.**

A native Mac app for GitHub pull requests. The agent reads ahead and leaves notes on the lines.<br>
You read the code, question it, and decide what gets posted.

[![Latest release](https://img.shields.io/github/v/release/raheelriax/breview?label=release)](https://github.com/raheelriax/breview/releases/latest)
![Apple Silicon, macOS 15 or newer](https://img.shields.io/badge/macOS_15+-Apple_Silicon-555)
[![MIT license](https://img.shields.io/github/license/raheelriax/breview)](LICENSE)

`brew install raheelriax/tap/breview && breview install`

[Get started](#get-started) · [Guide](docs/guide.md) · [Setup](docs/setup.md) · [Design](docs/design.md)

</div>

![A pull request in BReview: the diff in the middle, an agent note under the line it is about, and the list of notes beside it](docs/images/notes.png)

## Two reviews, one screen

Reading a big pull request alone is slow, and it is easy to miss things. Handing it to an agent is fast, but then you have a
list of findings about code you never read. BReview puts both in the same place, so each covers for the other.

| | You | The agent |
|---|---|---|
| **Good at** | Judgement, intent, what the team agreed on | Reading every file, finding callers, checking the details |
| **In BReview** | Read the diff, comment, approve or request changes | Explains each file, flags bugs and concerns on the exact lines |
| **On GitHub** | You decide what is posted | Findings wait in your draft until you submit |

Agent notes, your questions, your comments and your teammates' GitHub comments sit in **one conversation under the lines they
are about**. No second window, no pasting code into a chat.

## How a review goes

1. **Open a pull request.** They are grouped by repository, author or ticket, and each one gets a tab.
2. **Press Start agent review.** The agent says what each file is for and pins notes to lines while you start reading.
3. **Ask about anything.** Start with the whole pull request: "what should I read first?". Or point at a line, press `A` and
   ask "what calls this?". It looks through the whole repository, not just the diff.
4. **Write your own comments.** Press `C`. The box has a Markdown toolbar and a preview, like GitHub's, and can suggest a
   change the author accepts in one click.
5. **Keep what is right.** Edit or delete the agent's findings, and add any answer to your review with one click.
6. **Submit once.** One GitHub review, with your summary and your verdict.

New commits? Start the review again and it only looks at the files that changed. Notes move with their code.

## A closer look

### Home: what needs you, and what you did

Reviews to submit, pull requests waiting for you, new commits since your last review and what the agent found while you were
away. The numbers count the pull requests you reviewed today, this week and this month.

![Home, with counts of reviews at the top and lists of pull requests that need attention](docs/images/home.png)

### Filter: only what you want to see

Combine repository, author, state, your own review, the agent's review and the last change. Each choice shows how many pull
requests it leaves. Then group and sort the list your way.

![The filter panel, with six groups of choices and a count beside each one](docs/images/filter.png)

### Chat: ask about the whole pull request

Every pull request has its own private chat. Answers link to the lines they are about.

![The chat beside the diff, answering what to read first with links to files and lines](docs/images/chat.png)

### Activity: see what the agent is doing

Follow a review while it runs: which files it reads, what it searches for and how far it is. Keep reading, or ask something, in
the meantime.

![The activity list of a running review, with each search and file and when it happened](docs/images/activity.png)

The shop in these pictures is made up. The agent's review and answer on its "Retry failed refunds" are real, including the bug.

## Why you might like it

- **Uses the agent you already have.** Claude, Codex, OpenCode, or a local model with Ollama. Sign in with your Claude or
  ChatGPT plan; no API key needed.
- **Follows your team's rules.** Give each repository its own review command, prompt or skill files, such as `/review-pr focus on security`.
  The agent then follows them step by step over the whole pull request. Whatever they say, nothing is posted until you submit, unless you
  turn that on.
- **Remembers.** Answers are saved with the code and reused until that code changes.
- **Shows if it can be merged.** Failed checks, conflicts, the review decision and labels are in the list and above the diff.
- **One column or two.** Read the diff unified or side by side.
- **Reviews several at once.** Start one, read another, and a green tick tells you when the first is done.
- **Private questions stay private.** What you ask the agent is never posted unless you add the answer to your review.
  Sharing notes with your team is off until you turn it on.
- **Turn a talk into a comment.** Ask the agent to post what you agreed on. It puts the comment on the right lines, and one click posts it.
- **The agent only reads.** It cannot edit your code or approve a pull request. Want its findings posted without a check?
  That is a setting, and it is off.

BReview has no server of its own. It runs on your Mac and talks to GitHub and to the agent you pick.

## Get started

You need a Mac with Apple Silicon and macOS 15 or newer.

### Install with Homebrew

    brew install raheelriax/tap/breview
    breview install

Homebrew only adds the `breview` command. `breview install` makes it an app you can open like any other:

- It puts BReview in the Applications folder of your home folder, `~/Applications`. Press Cmd+Space and type BReview.
- The first time, it downloads the Python packages the agent needs. They get a folder of their own, so your other Python
  projects are not touched.
- It remembers where `gh` and your agent are installed, because apps opened from Spotlight do not know your terminal's `PATH`.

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

BReview builds itself again when its code changed, so after a `git pull` you only open it again. If you move the folder, make the
link again and run `breview install`.

### First start

Open BReview from Spotlight, or run `breview`. It opens a guide for connecting GitHub and your agent. The same steps are in
[docs/setup.md](docs/setup.md).

Run `breview install` again if BReview can no longer find a tool you reinstalled.

### Use it in any repository

There is nothing to set up. Go to a clone of the repository and start BReview:

    cd path/to/your/repo
    breview

Its pull requests are listed until you close BReview. To always list a repository, also when you open BReview from Spotlight, add
it in Settings as `OWNER/NAME`; you do not need a clone for that. You can also go straight to one pull request:

    breview OWNER/REPO#NUMBER

#### Share the agent's notes with your team

`breview init` is optional. Run it inside a repository when your team wants to see each other's agent notes:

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

Reviews you posted and notes you shared with your team stay on GitHub. `gh`, Python and your agent are not touched.

<details>
<summary>Where BReview keeps its files</summary>

| Folder or file | What is in it | Kept without `--all` |
|---|---|---|
| `~/Applications/BReview.app` | The app that Spotlight opens | |
| `~/Library/Application Support/breview` | Downloaded Python packages | |
| `~/Library/Logs/breview.log` | The log of the last start | |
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
