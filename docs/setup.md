# Setting up BReview

The app shows these steps the first time it opens and checks each one for you. To see them again, open Settings and
press Setup guide.

## 1. Repositories

Choose the folders you cloned. BReview reads their remotes and asks only for the services they use.

## 2. Connections

GitHub, on github.com or your own GitHub Enterprise server:

    brew install gh        # on Linux: see https://cli.github.com
    gh auth login --hostname github.com --git-protocol ssh --skip-ssh-key --web

BReview reads and posts reviews through the GitHub CLI. It never sees your password, and your SSH keys stay as they are.
Every connection has its own page in Settings, under Connections. It shows the steps that are left, what works there and
which repositories use it. For a second account, press Use another account there. Your active account in Terminal stays the same.

GitLab, on gitlab.com or your own server:

    brew install glab
    glab auth login --hostname gitlab.com --git-protocol ssh --web

Bitbucket Cloud has no command line program of its own. Make an API token with the scopes that the guide shows, and type it there with
the email of your Atlassian account. BReview keeps it in your Mac's Keychain, or in your keyring on Linux.

When a service needs you to sign in again, Home says so and opens that connection. The other services go on, and your pending comments are kept.

Other services are listed as not supported yet. BReview can fetch their code but not review it.

## 3. One agent

Pick one in the guide, or later in Settings under Agent.

### Claude

    curl -fsSL https://claude.ai/install.sh | bash
    claude auth login

Uses your Pro, Max, Team or Enterprise plan. `ANTHROPIC_API_KEY` is ignored, so you are not billed for API use by accident.

### Codex

    npm install -g @openai/codex
    codex login

Choose Sign in with ChatGPT to use your plan. `OPENAI_API_KEY` is ignored for the same reason.

### OpenCode

    curl -fsSL https://opencode.ai/install | bash
    opencode auth login
    opencode models

Copy one of the listed models into Settings, for example `anthropic/claude-sonnet-5-6`. Free models may keep what you
send, so check their terms before using them on private code. OpenCode reviews one part of a pull request at a time, so
large reviews take longer.

### Ollama

    brew install --cask ollama-app
    ollama pull qwen3-coder

Open the Ollama app, then type the model's name in Settings. It must support tools; see the
[list](https://ollama.com/search?c=tools). Set the context length to 64k or more in Ollama's settings. Code stays on
your Mac unless the model's name contains `cloud`. The model above is a 19 GB download.

## 4. Notifications, optional

Turn on "Show Mac notifications" in the guide, or "Turn on" in the agent panel while a review runs. Your Mac asks once; choose Allow. You are told when a review finishes or fails, when the agent answers, and when something could not be posted. Untick what you do not want.

BReview sends them only while another app is in front, and nothing when you stop something yourself. They name the repository and the number, never code, titles or comments. A click opens the pull request. If none appear, use "Send a test", then check Focus and System Settings > Notifications > BReview.

## 5. Code index, optional

    npm install -g @colbymchenry/codegraph

Helps Claude and Ollama find what calls a piece of code. Codex and OpenCode search the files instead.

## What an agent can do

It can read and search the pull request's files and the skills you chose. It cannot change files, use the network or read
the rest of your disk. A pull request's own agent settings, plugins and instructions are not loaded.
