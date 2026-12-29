# Setting up breview

The app shows these steps the first time it opens and checks each one for you. To see them again, open Settings and
press Setup guide.

## 1. GitHub

    brew install gh
    gh auth login

breview reads and posts reviews through the GitHub CLI. It never sees your password.

## 2. One agent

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

## 3. Code index, optional

    npm install -g @colbymchenry/codegraph

Helps Claude and Ollama find what calls a piece of code. Codex and OpenCode search the files instead.

## What an agent can do

It can read and search the pull request's files and the skills you chose. It cannot change files, use the network or read
the rest of your disk. A pull request's own agent settings, plugins and instructions are not loaded.
