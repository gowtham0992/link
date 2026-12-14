# Link for Claude Code

Memory you review. Claude Code starts each session with what you decided, ends by proposing what is worth keeping, and saves nothing until you say yes.

```
claude plugin marketplace add gowtham0992/link
claude plugin install link@link-memory
```

There is no account, API key or package to install. It needs `python3` (3.9 or newer, which macOS developer tools and most Linux systems include). On Windows, check that `python3 --version` works in a terminal: some Python installs only add `python`.

## Try it first

Run `/link:checkup`. It shows what your agents already remember about the repository you are in, and what is wrong with it: memory past the part of `MEMORY.md` Claude Code loads, lines about files that no longer exist, rules that contradict each other, how old it all is, and secret-looking values, including any in the tool output claude-mem records if you use it. It changes nothing.

Then `/link:review` goes through the memories waiting for your yes or no.

## What it runs

Every hook runs `python3` on a file in this plugin. The code is readable Python, with no dependencies.

| When | What happens |
| --- | --- |
| Session start | Adds a short brief of your approved memories to the session. The first time, it creates the workspace and tells you what a checkup found. |
| Your prompt | Adds a reminder when a rule you saved applies to the request. |
| Before a shell command or file access | Checks the rules you chose to enforce, and asks you before an agent approves, changes or deletes a memory. |
| After a file is read or edited | Adds memories you tied to that file. |
| Session end | Reads the session transcript on this machine and writes proposals from your own messages to an inbox. Secret-looking values are redacted first. This runs in a background process that ends by itself, because Claude Code allows a plugin only 1.5 seconds here. |

It also adds the `lnk` command to the session.

## Where your data goes

Nowhere. Hooks make no network call. Memories are Markdown files in `~/link` (set `LINK_WORKSPACE` to move them), along with a copy of Link's own code so the folder works by itself. If `~/link` exists and is not a Link workspace, the plugin leaves it alone and tells you.

The checkup reads `~/.claude/projects/*/memory`, `~/.claude/CLAUDE.md`, Codex's `MEMORY.md`, claude-mem's database (read-only, if it is installed) and the instruction files in your repository.

Some `lnk` commands do use the network, only when you run them: `lnk sync` and `lnk team-sync` talk to a git remote you choose, `lnk semantic --setup` downloads an optional local model, and `lnk setup` and `lnk onboard` install Link's MCP server from PyPI for your other agents.

## With your other agents

The same memory works in Codex, Cursor, Gemini CLI, Copilot and others: install Link itself (`brew install gowtham0992/link/link`) and run `lnk setup`. If that has already added Link's hooks to Claude Code, this plugin's hooks step aside, so nothing runs twice.

## Removing it

`claude plugin uninstall link@link-memory` removes the plugin. Your memories stay in `~/link`; delete that folder if you do not want them.

Source, documentation and issues: https://github.com/gowtham0992/link
