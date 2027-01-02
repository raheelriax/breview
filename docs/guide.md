# Using BReview

Installing and connecting an agent is in [setup.md](setup.md).

## Home

Home shows what needs you: reviews ready to submit, reviews waiting for you, running and finished agent reviews, and new commits
on what you reviewed. It also counts the pull requests you reviewed today, this week and this month, including those reviewed on
the website. It opens with BReview; go back to it with the house button or Cmd+Shift+H.

## Finding things

Press / to search the pull requests by title, number, author, ticket, branch or repository, and T to search the files of the
open one. Arrow keys choose, Enter opens, Esc clears. While files are searched, the diff shows only those that match; the
viewed count, agent reviews and Submit review still cover every file.

Three buttons above the list decide what it shows. Pull requests with a tab are listed first.

- **Filter** by repository, author, state, your own review, the agent's review and the last change. Ticks in one group add up;
  the groups narrow each other. The number beside a choice is what the list would show with it. Arrow keys move, Space ticks,
  Esc closes. Filters are remembered, shown under the buttons and leave your tabs open. Home follows the repositories you chose.
- **Merged and closed** pull requests are not listed, unless one still has your pending comments or a tab. Tick Merged or Closed under
  State in the filter to see those that you opened in BReview.
- **Group** by repository, author, ticket or your own groups, and by a second one inside it.
- **Sort** by last update, creation date, size (lines added and removed) or title, in either order. Rows wait to move until the
  pointer leaves the list.

Drag the right edge of the list or of the file tree to make it wider or narrower. A double click on the edge brings the usual
width back. Both widths are remembered.

Click a folder in the file tree to fold it. The button beside the file count folds or unfolds all of them. Each tab remembers
its folds, and a search looks inside folded folders too.

## Overview

Overview is the first row of the file tree. It has the description, the comment threads in the code and the conversation on the
pull request in one place. A pull request opens there the first time, and after that where you left it. **O** goes between
Overview and the diff, which both keep their place. The page shows open threads first; choose Resolved or All for the others.
"Show in diff" goes to the line. Comments by bots are folded into one row, and "New" marks what came since your last visit.

Resolve closes a thread at once, for everyone, and is not part of your review. It is on every open thread that you may resolve,
on Overview and in the diff. The thread folds where it stands, and Reopen undoes it.

Reply opens an editor in the thread, on Overview and in the diff. "Add to review" keeps the reply on this Mac and posts it when you
submit. "Reply now" posts it at once, after a second click. "Resolve the thread with this reply" resolves it once the reply is
posted. The field at the end of Overview comments on the whole pull request. It posts at once and is not part of your review.

## Notes in the diff

"Start agent review" describes each changed file and pins notes to lines. After a push it only reviews files that changed.
Lock files are skipped, and the status line says so. Generated files and snapshots are reviewed last.

Notes, your saved answers and your team's comments sit in one conversation under the lines they are about. Long ones
are cut to a few lines until you open them, and resolved ones are folded. Marking a file as Viewed folds it.
On GitHub the marks are the same as on the website: BReview reads them when a pull request opens, and marks the file there when you tick it here.
Notes move with their code, and ones written for another pull request on the same file are labelled with its number.

## Unified or split

The button before Hide notes switches between one column and the old and new file side by side. Split needs a diff at least 720
wide; in a smaller window the diff shows in one column until there is room again.

## The agent panel

The button at the right end of the header, or the review status beside the file count, opens a panel next to the diff.

- **Chat** answers questions about the whole pull request: what it is about, where to start, what could break. It needs no
  review and starts none. The agent gets the description, commits, comments and changed files, and only reads. File names in an
  answer lead to the diff. A chat stays on this Mac and is never posted or shared.
- **Other pull requests** of the same repository are known to the agent, open ones and those merged last. Ask "Is this a duplicate?" or
  "Does another pull request undo this?". Agent reviews look for that too.
- **Pull requests in your other repositories** can be part of a question: write `owner/name#45`, `name#45` or paste the link. Claude and
  Ollama can also open one themselves when the question needs it. The repository must be in BReview. Agent reviews never read them.
- **Notes** lists every note of the review as it arrives. Click one to go to its line, add it to your review, or ask about it.
- **Activity** shows each step, and when: first the setup (checking out the pull request, indexing the code), then what the agent read and searched.

Notes also appear in the diff while the review runs. They never move the line you are reading; a button names the ones that
arrived out of sight. Stopping a review keeps its notes. Codex and OpenCode deliver their notes in batches.

## Ask about code

Click a line, shift-click to extend to a range, or click a file header. The comment box opens under it. Use the "Ask agent"
tab, type a question and press Cmd+Enter.
Answers are saved per line and reused while the code is unchanged. Blue line numbers have saved answers.

Drag over a message to select its text and press Cmd+C to copy it. An answer has a copy button, and so does every comment the
agent suggests in it: "Copy comment" copies that comment as Markdown, ready to paste.

## Comments

Comments and the review summary are written in Markdown, with a toolbar for headings, bold, italic, quotes, code, links and
lists. Cmd+B, Cmd+I, Cmd+E and Cmd+K do bold, italic, code and link. Enter continues a list. Preview shows how the text looks.

Every text box works the same way: drag, double-click or hold Shift to select, Cmd+C, X and V to copy, cut and paste, Cmd+Z and
Shift+Cmd+Z to undo and redo. Cmd+B, I, E and K make the selection bold, italic, code or a link, and the same key takes it off.
The tools work on every selected line.

"Suggest a change" (Cmd+G) copies the chosen lines into a block you can edit, which the author can accept on GitHub and GitLab. Type @ for
people and # for pull requests. Pasting a link over chosen text links it.

## Submit a review

Click a line, write a comment and press Cmd+Enter, or use "Add to review" on an agent note or answer. "Submit review" lists
every pending comment. Edit or remove them, write a summary, choose Comment, Approve or Request changes, then submit. It asks
once more before posting. If new commits arrived, it asks you to open the pull request again first.

Two settings decide what an agent review does:

- Skills: files or skill folders the agent follows while reviewing. It can only read, so steps that run commands or start
  other agents are skipped. Each file is cut at 40,000 characters.
- After an agent review: Notes only, Draft (the default), which also adds findings to your review, or Post, which sends them
  to the pull request without asking. Post only ever comments. It keeps a draft instead when the review is incomplete, or when
  your review already holds your own work or findings from an earlier run. With Post, or with shared notes, the
  agent reads skill files but cannot browse skill folders.

## Review prompt

In Settings, "Review prompt" says what to ask for in every review. Set one for all repositories, and a different one for any
repository that needs it. It can be plain text, or start with a command such as `/review-pr` with more details after it.
BReview looks for `.claude/commands/review-pr.md` or `.claude/skills/review-pr/SKILL.md` on the default branch of your copy
of the repository, as last fetched, then in your home folder. It never uses the checked-out files, which may belong to a pull
request. It works with every agent. The agent stays read-only, so it skips steps that run commands, start other agents or
post comments. After you change the prompt, the next review looks at every file again.

`{link}`, `{number}`, `{title}`, `{branch}` and `{base}` stand for the pull request being reviewed. "Start agent review"
shows the prompt first, so it can be changed for one review or saved for the repository. "Start an agent review when a tab
opens" does this by itself; it is off unless you turn it on.

## Tabs

Each pull request you open gets a tab. Click it, or use Cmd+1 to Cmd+9, Ctrl+Tab and Ctrl+Shift+Tab. Cmd+W closes the open
tab, and Shift+Cmd+W the window. A tab keeps your place in the diff and the comment you are typing.

"Start agent review" runs per pull request, so several can be reviewed at once while you read another. The tab and the list show
which ones are running, and a green tick marks one that finished while you were elsewhere. Closing a tab stops its
review; BReview asks first. All reviews together run at most six agents at a time. Tabs are not reopened after you quit.

## Keys

Point at a line or a conversation and press C to comment or A to ask the agent. Cmd+Enter saves the comment or asks, and Esc
cancels. With no line under the pointer, A opens the chat about the whole pull request. Tab moves between buttons. Cmd+Plus and
Cmd+Minus zoom, Cmd+0 goes back. With Reduce Motion on in macOS when BReview starts, nothing slides or pulses.

## Pictures

People show their GitHub or GitLab picture, the agent shows a rounded square. **Settings → Appearance** changes both: twelve built-in
icons, initials, or an image of your own (PNG, JPEG or HEIC up to 10 MB). A chosen agent icon replaces the sparkle
everywhere. The theme and the agent's colour are on the same page. Pictures are kept on this Mac, and only you see your choice.

## Settings

Everything is optional. "Settings" at the top left has a page for all repositories and one for each repository, whose own values
win. "Use default" removes a repository's own value. The file is `~/.config/breview/config.json`.

"Add repository" takes one or more folders on this Mac and reads their remotes to find where the pull requests are. It asks when a
folder has several remotes, when several of your accounts can read it, or when it does not know what runs on a server. "Clone with SSH"
gets the code first. "By name" is for a repository without a folder: type `OWNER/NAME` or paste its web address, and BReview keeps its
own copy of the code. When something could not be added, the rest still is, and "Try again" repeats only what failed.

A repository on a service that BReview does not support yet is added, but shows no pull requests. The page of a repository starts with
its folder, its remote and the account that reads it, and each can be changed there. BReview never trusts a new SSH server by itself.

- Appearance: the language (English, Spanish, French or German), dark or light theme, the agent's colour, your picture and the agent's.
  So far only this page and the list beside it are translated. Everything else is in English.
- Notes: save them or not, show them in the diff, include ones from other pull requests, share them with your team.
- Agent: what happens after a review, review prompt, skills to follow, model, reuse saved answers, index the code.
- Reviewing: ask before posting, fold viewed files, ticket pattern.

With saving off, new notes and answers are removed the next time the app starts. Pending comments are always kept.

## Shared notes

Off until you turn on "Share notes with your team" for a repository, or run `breview init` inside it.

File summaries and findings from "Start agent review" are pushed after each review and fetched when you open a pull request.
Teammates' notes are labelled with their name. Your questions, answers and unsent drafts are never shared.

They live on `refs/blood-review/notes`, which is not a branch, so there are no pull requests, merges or CI runs. Sharing
needs push access. Anyone who can read the repository can read the notes, and the history keeps removed ones. A public
repository can only be shared with `breview init --public`.
