<img src="assets/logo.png" alt="" width="96">

# breview

Desktop app for reviewing GitHub pull requests, with an agent to ask about the code. The design is in `docs/design.md`.

## Run

Needs a Mac with Apple Silicon, [Blood](https://blood-lang.org) and Python 3.11 or newer.

    git clone https://github.com/raheelriax/breview.git
    ln -s "$PWD/breview/run.sh" ~/.local/bin/breview

The first start sets up the rest and opens a guide for connecting GitHub and your agent: Claude, Codex, OpenCode or
Ollama. The same steps are in [docs/setup.md](docs/setup.md).

Then start it. No setup is needed for a repository: the one in the current folder is shown, and so is one you name.

    breview
    breview OWNER/REPO#NUMBER

To open it from Spotlight, run this once, then press Cmd+Space and type breview:

    breview install

Run it again if you move this folder, or if breview can no longer find a tool you reinstalled. Opened this way, it shows
the repositories added in Settings.

Add other repositories under Settings to see them every time.

## Review prompt

In Settings, "Review prompt" says what to ask for in every review. Set one for all repositories, and a different one for any
repository that needs it. It can be plain text, or start with a command such as `/review-pr` with more details after it. breview
looks for `.claude/commands/review-pr.md` or `.claude/skills/review-pr/SKILL.md` on the default branch of your copy of the
repository, as last fetched, then in your home folder. It never uses the checked-out files, which may belong to a pull request. It works with every agent. The agent stays read-only, so it skips steps that run
commands, start other agents or post comments. After you change the prompt, the next review looks at every file again.

`{link}`, `{number}`, `{title}`, `{branch}` and `{base}` stand for the pull request being reviewed. "Start agent review" shows the
prompt first, so it can be changed for one review or saved for the repository. "Start an agent review when a tab opens" does this
by itself; it is off unless you turn it on.

## Keys

Point at a line or a conversation and press C to comment or A to ask the agent. Cmd+Enter saves the comment or asks, and Esc
cancels. Tab moves between buttons. With Reduce Motion on in macOS when breview starts, nothing slides or pulses.

## Home

Home shows what needs you: reviews ready to submit, reviews waiting for you, running and finished agent reviews, and new commits
on what you reviewed. It also counts the pull requests you reviewed today, this week and this month, including those reviewed on
github.com. It opens with breview; go back to it with the house button or Cmd+Shift+H.

## Finding things

Press / to search the pull requests by title, number, author, ticket, branch or repository, and T to search the files of the
open one. Arrow keys choose, Enter opens, Esc clears. While files are searched, the diff shows only those that match; the
viewed count, agent reviews and Submit review still cover every file. The two buttons above the list choose which repositories
to show and how to group and sort. Pull requests with a tab are listed first.

## Unified or split

The button before Hide notes switches between one column and the old and new file side by side. Split needs a diff at least 720
wide; in a smaller window the diff shows in one column until there is room again.

## The agent panel

The button at the right end of the header, or the review status beside the file count, opens a panel next to the diff.

- **Chat** answers questions about the whole pull request: what it is about, where to start, what could break. It needs no
  review and starts none. The agent gets the description, commits, comments and changed files, and only reads. File names in an
  answer lead to the diff. A chat stays on this Mac and is never posted or shared.
- **Notes** lists every note of the review as it arrives. Click one to go to its line, add it to your review, or ask about it.
- **Activity** shows what the agent read and searched, and when.

Notes also appear in the diff while the review runs. They never move the line you are reading; a button names the ones that
arrived out of sight. Stopping a review keeps its notes. Codex and OpenCode deliver their notes in batches.

### Pictures

People show their GitHub picture, the agent shows a rounded square. **Settings → Appearance** changes both: twelve built-in icons,
initials, or an image of your own (PNG, JPEG or HEIC up to 10 MB). A chosen agent icon replaces the sparkle everywhere. The theme
is on the same page. Pictures are kept on this Mac, and only you see your choice.

## Comments

Comments and the review summary are written in Markdown, with a toolbar for headings, bold, italic, quotes, code, links and
lists. Cmd+B, Cmd+I, Cmd+E and Cmd+K do bold, italic, code and link. Enter continues a list. Preview shows how the text looks.

"Suggest a change" (Cmd+G) copies the chosen lines into a block you can edit, which the author can accept on GitHub. Type @ for
people and # for pull requests. Pasting a link over chosen text links it.

## Tabs

Each pull request you open gets a tab. Click it, or use Cmd+1 to Cmd+9, Ctrl+Tab and Ctrl+Shift+Tab. A tab keeps your place in
the diff and the comment you are typing.

"Start agent review" runs per pull request, so several can be reviewed at once while you read another. The tab and the list show
which ones are running, and a green tick marks one that finished while you were elsewhere. Closing a tab does not stop its
review. All reviews together run at most six agents at a time. Tabs are not reopened after you quit.

## Settings

Everything is optional. "Settings" at the top left has a page for all repositories and one for each repository, whose own values
win. "Use default" removes a repository's own value. The file is `~/.config/breview/config.json`.

- Appearance: dark or light theme.
- Notes: save them or not, show them in the diff, include ones from other pull requests, share them with your team.
- Agent: what happens after a review, skills to follow, model, reuse saved answers, index the code.
- Reviewing: ask before posting, fold viewed files, ticket pattern.

With saving off, new notes and answers are removed the next time the app starts. Pending comments are always kept.

## Shared notes

Off until you turn on "Share notes with your team" for a repository, or run `breview init` inside it.

File summaries and findings from "Start review" are pushed after each review and fetched when you open a pull request.
Teammates' notes are labelled with their name. Your questions, answers and unsent drafts are never shared.

They live on `refs/blood-review/notes`, which is not a branch, so there are no pull requests, merges or CI runs. Sharing
needs push access. Anyone who can read the repository can read the notes, and the history keeps removed ones. A public
repository can only be shared with `breview init --public`.

## Ask about code

Click a line, shift-click to extend to a range, or click a file header. The comment box opens under it. Use the "Ask agent"
tab, type a question and press Enter.
Answers are saved per line and reused while the code is unchanged. Blue line numbers have saved answers.

## Notes in the diff

"Start review" describes each changed file and pins notes to lines. After a push it only reviews files that changed.
Lock files are skipped, and the status line says so. Generated files and snapshots are reviewed last.

Notes, your saved answers and GitHub comments sit in one conversation under the lines they are about. Long ones
are cut to a few lines until you open them, and resolved ones are folded. Marking a file as Viewed folds it.
Notes move with their code, and ones written for another pull request on the same file are labelled with its number.

## Submit a review

Click a line, write a comment and press Cmd+Enter, or use "Add to review" on an agent note or answer. "Submit review" lists
every pending comment. Edit or remove them, write a summary, choose Comment, Approve or Request changes, then submit. It asks once more
before posting. If new commits arrived, it asks you to open the pull request again first.

Two settings decide what an agent review does:

- Skills: files or skill folders the agent follows while reviewing. It can only read, so steps that run commands or start
  other agents are skipped. Each file is cut at 40,000 characters.
- After an agent review: Notes only, Draft (the default), which also adds findings to your review, or Post, which sends them
  to GitHub without asking. Post only ever comments. It keeps a draft instead when the review is incomplete, or when
  your review already holds your own work or findings from an earlier run. With Post, or with shared notes, the
  agent reads skill files but cannot browse skill folders.

## Develop

    (cd service && .venv/bin/python -m tests)
    (cd app && blood check && blood test)

`python -m tests review sharing` runs only those files. How the code is laid out is in [docs/design.md](docs/design.md#layout).

## License

[MIT](LICENSE)
