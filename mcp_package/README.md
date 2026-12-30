# link-mcp

<!-- mcp-name: io.github.gowtham0992/link -->

MCP server for [Link](https://github.com/gowtham0992/link), local personal memory for agents. Exposes memories and wiki context as MCP tools so agents can recall preferences, decisions, project context, sources, and graph neighborhoods without reading files directly.

Listed on the [official MCP Registry](https://registry.modelcontextprotocol.io) as `io.github.gowtham0992/link`.

Release notes: [CHANGELOG.md](https://github.com/gowtham0992/link/blob/main/CHANGELOG.md)

## What You Need

`link-mcp` is the MCP server. It needs a Link wiki to read from. The normal
wiki location is `~/link/wiki`, created by the main Link installers.

Recommended setup — two commands, agent-agnostic:

```bash
brew install gowtham0992/link/link
lnk setup
```

`lnk setup` detects every agent installed on your machine (Claude Code,
Codex, Cursor, Windsurf, Zed, Kiro, Gemini CLI), creates `~/link`, provisions
this MCP server, and writes session hooks for agents that support them. It is
idempotent — after any upgrade, run it again.

Without Homebrew, clone and use the same flow from source:

```bash
git clone https://github.com/gowtham0992/link.git
python3 link/link.py setup
```

If Link is already installed and you only need to wire MCP into one agent:

```bash
lnk connect codex ~/link --write
lnk verify-mcp ~/link
```

After install, ask your agent:

```text
is Link ready?
start with Link before we continue
query Link for what you know about this project
```

CLI-first agents and Link skills can run the same startup loop directly:

```bash
lnk start ~/link --task "working on Link release"
```

## MCP-Only Install

Use this when you already have a Link wiki and only need the MCP package.

```bash
python3 -m pip install --upgrade link-mcp
```

If macOS/Homebrew Python reports `externally-managed-environment`, use a
dedicated venv:

```bash
python3 -m venv ~/.link-mcp-venv
~/.link-mcp-venv/bin/python -m pip install --upgrade pip link-mcp
```

On Windows, use a venv and configure your MCP client with that Python:

```powershell
py -m venv .link-mcp-venv
.\.link-mcp-venv\Scripts\python -m pip install --upgrade pip link-mcp
```

Then add the server to your MCP client config. Use an absolute wiki path:

```json
{
  "mcpServers": {
    "link": {
      "command": "python3",
      "args": ["-m", "link_mcp", "--wiki", "/Users/YOU/link/wiki", "--surface", "slim"]
    }
  }
}
```

If you installed into the venv, use the venv Python:

```json
{
  "mcpServers": {
    "link": {
      "command": "/Users/YOU/.link-mcp-venv/bin/python",
      "args": ["-m", "link_mcp", "--wiki", "/Users/YOU/link/wiki", "--surface", "slim"]
    }
  }
}
```

Replace `/Users/YOU` with your absolute home path. The default wiki is
`~/link/wiki/`; override with `--wiki /path/to/wiki`. `--surface slim` is the
recommended LLM-native surface for most agents. Use `--surface full` only when
an older integration or a power-user workflow needs every individual tool.

## Agent Workflow

### Slim Surface

New MCP configs should expose Link through six model-facing tools:

1. `status(include_validation?)` checks readiness and safe next actions.
2. `recall(query, budget?, project?, mode?, limit?, as_of?, memory_type?)` is
   the one read tool for briefs, answer-ready context packets, wiki search,
   and graph context. `as_of` (YYYY-MM-DD) answers what was true on a past
   date, and a time phrase in the query ("last quarter", "in March") does the
   same. `memory_type` narrows recall to one kind of memory. Inside a git
   checkout, recalled memories carry `verified` (checked at a commit sha) or
   `stale_paths` (names something the repository no longer has).
3. `remember(text, ...)` writes only explicit user-approved durable memories,
   including `memory_type="procedure"` recipes with a `trigger` phrase that
   return from recall with their steps, situational memories scoped with
   `applies_when` conditions that recall demotes and labels out of context,
   and `supersedes` for replacing an outdated memory with archived lineage
   instead of a contradiction.
4. `ingest(action?, strict?)` checks or validates raw-source ingest work.
5. `review(action?, ...)` handles memory inbox, profile, audit, log, explain,
   archive, restore, forget, visibility, and read-only `consolidate` (backlog
   plan) review workflows.
6. `admin(action, arguments?)` is the escape hatch for backup, migrate,
   validate, graph export, pages, captures, rebuilds, and advanced updates.

Link also exposes MCP prompts `link_start`, `link_brief`, `link_remember`,
`link_session_end`, `link_ingest`, and `link_review`, plus resources
`link://instructions`, `link://health`, `link://brief`, `link://profile`, and
`link://project` for clients that support prompt/resource attachment.
`link_start` and `link://instructions` are the portable startup loop: check
readiness, run a brief recall once, then use bounded recall before broad context
reads. If recall finds no useful project context, agents can call
`admin(action="seed_project", arguments="{\"project_root\":\"/absolute/project/path\"}")`
or ask the user to run `lnk seed . ~/link` from the repo before retrying recall.
`link_session_end` is the matching proposal-only shutdown loop: capture
useful session notes, return memory candidates, and wait for user approval
before durable writes.

Slim agents should call:

1. `status(include_validation=true)` when connecting or troubleshooting.
2. `recall(query="", mode="brief")` once at the first substantive turn of a session.
3. `recall(query="<question>", budget="micro"|"small")` before broad file reads or asking the user to repeat durable context.
4. `admin(action="seed_project", arguments="{...}")` when startup recall has no useful project context and the project root is known.
5. `ingest(action="status")` when the user drops files into `raw/`.
6. `remember(...)` only when the user explicitly approves saving durable memory.
7. `admin(action="session_end", arguments="{...}")` at session end to propose memory without silently saving it.
8. `review(action="inbox"|"audit"|"profile"|"explain"|...)` for memory lifecycle review.
9. `review(action="consolidate")` when a brief reports a memory backlog: it returns a read-only plan; apply its actions only after the user approves each one.
10. `admin(action, arguments)` for backup, migrate, validate, graph export, captures, rebuilds, and compatibility actions.

Add `review_after` for memories that should return to the review inbox after a
date, or `expires_at` for temporary context that should leave default recall
after a date. Use `admin(action="propose_memories")` or
`admin(action="capture_session")` / `admin(action="session_end")` for
proposal-only review.
For local CLI setup checks, `link verify-mcp --json` returns structured
`issues` and `next_actions` that agents and scripts can consume without parsing
terminal text.
In the local web proposal picker, unreadable raw files are surfaced as
`Fix access` instead of being loaded as empty proposal text.

## Automatic Session Hooks

Agents with session-hook support (Claude Code, Cursor, Codex, Gemini CLI,
Antigravity, Copilot, Windsurf and Kiro) can run the memory loop
automatically: `lnk connect <agent> --hooks --write` (from a Link checkout or
installer) installs hooks that inject a bounded memory brief into every new
session where the agent has a start event, and on Claude Code and Cursor
store proposal-only session notes at session end. The same hooks check
reviewed memories' enforced rules before tool calls.
Sessions with nothing memory-worthy are skipped, duplicate end events are
deduplicated, and durable memory still requires explicit review. If hooks are
installed, agents should skip the manual startup brief call.

## Optional Semantic Recall (still fully local)

Lexical recall is the default and the fallback. Two optional local tiers add
paraphrase recall:

```bash
pip install "link-mcp[semantic]"          # fast tier: tiny static model
pip install "link-mcp[semantic-quality]"  # quality tier: contextual ONNX model
python3 -m link_mcp --semantic-setup --wiki ~/link/wiki   # explicit one-time model fetch
```

The models load offline-only at recall time (a query can never trigger a
download), embeddings live in plain JSON under `.link-cache/`, and there is no
vector database or service. Semantic-only matches are labeled
(`match: semantic`, capped confidence) so agents verify before trusting them.
Measured results: <https://github.com/gowtham0992/link/blob/main/benchmarks/RESULTS.md>.

## Benchmarks

Plain files with no LLM in the memory layer, measured against the systems
that have one everywhere:

- **LoCoMo end-to-end QA** (all 1,540 questions, under mem0's own open
  harness, measured on 7.0): **86.4%** with a budget model writing the
  answers and **91.6%** with Claude Sonnet 5.6, vs 83.2% for the GPT-5
  answers mem0 published for its cloud platform, under the same judge.
- **LongMemEval evidence retrieval**: the memory layer put the gold
  evidence in context for **98.7%** of the 470 questions that have any,
  measured on 7.0 (deterministic, no LLM judge).
- **Memory hygiene**: **0%** junk stored over a simulated multi-month
  session stream (CI-enforced); the same pipeline with governance off
  stores 35.7%.

Every number is published with its config, judge models, caveats, and the
experiments that lost:
[benchmarks/RESULTS.md](https://github.com/gowtham0992/link/blob/main/benchmarks/RESULTS.md).

## Privacy and Scale

- Local-first: `link-mcp` reads the wiki path you configure and does not call
  external APIs, send telemetry, or require API keys.
- Bounded by default: slim `recall` and `admin` graph/page actions are designed
  for agent context budgets so large wikis do not have to be dumped into a chat.
- Large-wiki search uses in-memory SQLite FTS when Python provides it, with a
  token-index fallback when FTS is unavailable.
- Use `admin(action="graph_summary")` before full graph export unless the user
  explicitly needs every node and edge.

## Tools

Recommended slim tool set:

| Tool | Description |
|------|-------------|
| `status(include_validation?)` | Readiness summary with package version, wiki path, content/page/memory counts, optional validation summary, warnings, and safe next actions. |
| `recall(query?, budget?, project?, mode?, limit?, as_of?, memory_type?)` | One read tool for startup briefs, focused memory recall, point-in-time and typed recall, answer-ready context packets, wiki search, graph context, token budgets, and follow-up actions. `context_packet` ranks references into `memory.items` and `wiki.pages`; `budget_report.packet_total` is the whole packet's size. |
| `remember(text, ...)` | Save explicit user-approved local memory with duplicate/conflict checks, provenance, review state, visibility, optional `review_after`, and optional `expires_at`. |
| `ingest(action?, strict?)` | Inspect pending raw sources, run validation, or rebuild ingest indexes/backlinks after source edits. |
| `review(action?, ...)` | Memory inbox, profile, audit, log, wins, explain, reviewed, archive, restore, and forget workflows. |
| `admin(action, arguments?)` | Escape hatch for backup, migrate, validate, operations, search, context, pages, graph, captures, rebuilds, proposals, updates, and compatibility actions. |

Full compatibility tool set available with `--surface full`:

| Tool | Description |
|------|-------------|
| `link_status(include_validation?)` | Readiness summary with package version, wiki path, content/page/memory counts, optional validation summary, warnings, and safe next actions. |
| `link_operations(limit?)` | Inspect pending, failed, or interrupted local Link write operations with safe next actions. |
| `starter_prompts(project?)` | First-run natural agent prompts plus local readiness/check commands. |
| `migrate_wiki()` | Apply safe, idempotent wiki schema migrations when `link_status` reports a missing or old schema marker. |
| `ingest_status()` | Raw source ingest state with pending files, graph health, raw safety/access diagnostics, the next agent prompt, guided plan, and follow-up checks. |
| `query_link(query, budget?, project?)` | Build a compact answer-ready packet from local memory, ranked wiki search, graph-neighborhood context, provenance, budget reports with estimated packet size, and follow-up actions. |
| `validate_wiki(strict?)` | Validate agent-generated wiki pages after ingest or large edits: frontmatter, type/directory alignment, required sections, dead links, and backlink freshness. |
| `backup_wiki(label?, include_raw?, list_only?)` | Create or list local `.link-backups/` archives before broad repairs or risky wiki edits; raw sources are excluded by default. |
| `memory_brief(query?, limit?, project?)` | Prime the agent before answering or coding with profile counts, relevant memories, review warnings, and safe memory rules. |
| `memory_audit(limit?, project?)` | Read-only health report for memory review backlog, saved raw captures, risk factors, and next actions. |
| `memory_profile(limit?, project?)` | Summarize what Link remembers by type, scope, status, recency, preferences, decisions, and project context. |
| `memory_inbox(limit?, include_archived?)` | List memories that need user review, cleanup, or stronger metadata with primary actions and tool-call hints. |
| `memory_log(limit?, include_captures?)` | List recent memory lifecycle changes from `wiki/log.md` without raw source or memory bodies. |
| `memory_wins(limit?, project?)` | Summarize local proof signals for what Link memory is carrying without telemetry. |
| `review_memory(identifier, note?)` | Mark a confirmed memory as reviewed. |
| `explain_memory(identifier)` | Explain provenance, lifecycle, graph links, review issues, and recall readiness for one memory. |
| `recall_memory(query, limit?, include_archived?, project?)` | Search durable local memories for preferences, decisions, and project context. |
| `remember_memory(memory, title?, memory_type?, scope?, tags?, source?, allow_duplicate?, allow_conflict?, project?, visibility?, review_after?, expires_at?)` | Save an explicit user-approved local memory under `wiki/memories/`; strong duplicates and likely conflicts require explicit override. `visibility` accepts `private`, `project`, or `team` sharing intent. `review_after` accepts `YYYY-MM-DD` for scheduled re-checks; `expires_at` accepts `YYYY-MM-DD` for temporary memories that should leave default recall. |
| `propose_memories(text, source?, limit?, project?)` | Propose durable memories from chat/session notes without writing them. |
| `capture_session(text, title?, source?, limit?, project?)` | Save long chat/session notes under `raw/memory-captures/` and return proposal-only memory candidates plus secret-looking content warnings. |
| `capture_inbox(limit?, project?)` | Review saved raw captures with redacted snippets, secret-warning labels, and accept/redact/delete commands. |
| `accept_capture(capture, index?, title?, memory_type?, scope?, visibility?, tags?, project?, allow_duplicate?, allow_conflict?)` | Accept one proposal from a saved raw capture using duplicate/conflict-safe memory writes. |
| `redact_capture(capture, replacement?)` | Redact secret-looking values from a saved raw capture after user approval. |
| `delete_capture(capture, confirm?)` | Delete a saved raw capture after explicit confirmation. |
| `update_memory(identifier, memory, source?, allow_conflict?, project?)` | Merge new information into an existing memory, blocking likely conflicts with other active memories by default. |
| `set_memory_visibility(identifier, visibility)` | Change a memory's sharing intent between `private`, `project`, and `team` after explicit user approval. |
| `archive_memory(identifier, reason?)` | Archive stale or wrong memory without deleting the Markdown page. |
| `restore_memory(identifier)` | Restore archived memory to active status. |
| `forget_memory(identifier, confirm?)` | Permanently delete a memory only after explicit user confirmation; prefer archive for reversible cleanup. |
| `search_wiki(query, limit?)` | Ranked search — title (20pts), alias (8pts), tag (5pts), fulltext (2pts). Returns scores + snippets. |
| `get_context(topic)` | **Primary tool.** Best matching page (full content) + inbound/forward graph links in one call. |
| `get_pages(category?, type?, maturity?, limit?, offset?, include_all?)` | Bounded page metadata list with filters and follow-up pagination actions; set `include_all=true` only for explicit full metadata export. |
| `get_backlinks(page_name, limit?, offset?, include_all?)` | Bounded inbound + forward links for a page, with total counts and follow-up pagination actions. |
| `get_graph_summary(topic?, limit?, depth?, max_edges?)` | Bounded graph overview or topic neighborhood for large wikis and agent context budgets. |
| `get_graph()` | Full graph export with all nodes + edges; prefer `get_graph_summary` first on large wikis. |
| `rebuild_index()` | Regenerate `wiki/index.md` from current pages so the human-readable catalog stays complete. |
| `rebuild_backlinks()` | Rebuild `_backlinks.json` after ingest or lint. |

Use the full compatibility surface only for older integrations or power-user workflows that need individual tools. New agents should prefer the slim six-tool surface above.
Web approval APIs keep the safe path only: duplicate/conflict overrides should
go through CLI or MCP after explicit human review.

## Wiki location

Default: `~/link/wiki/`. Override with `--wiki /path/to/wiki`.

## Requirements

- Python 3.10+
- A Link wiki (scaffolded by `install.sh`)
