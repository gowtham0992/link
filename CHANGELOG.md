# Changelog

All notable changes to Link are tracked here.

Release sections use `MAJOR.MINOR.PATCH` versions that match `link-mcp` on PyPI and the MCP Registry. Keep `Unreleased` for work merged after the latest published version.

## [Unreleased]

### Added

- **Link speaks every open standard for agent context.** Approved
  procedures now compile by default into `.agents/skills/<name>/SKILL.md`,
  the shared Agent Skills location Codex, Cursor, Gemini CLI, Copilot and
  others load (alongside `.claude/skills` for Claude Code); target
  `agents-skills`. The repository is also an Agent Plugin: `plugin.json`
  and `mcp.json` at the root, with the bundled `skills/`, validated
  against the published rules in the test suite, and the release script
  keeps the manifest's version in step. If CI runs `lnk compile --check`
  and you have approved procedures, run `lnk compile` once after upgrading
  to write the new skill files.
- **The inbox says which proposals need reading.** Approval only protects
  anything while people read what they approve; asked to approve
  everything, people stop reading. Each proposal is now either routine
  (your own words, contradicting nothing you approved) or marked "look
  first" with the reason: it contradicts a named memory, it came from
  something an agent read (another agent's store, an imported file, a
  session that read the web), or it reads like an injected instruction.
  `lnk accept-capture FILE --routine` accepts only the routine ones, and
  LinkBar has an **Accept N routine** button and shows "2 routine · 1 to
  look at" on each capture. Every memory is still your click; this only
  moves the reading to where it matters.
- **`--replace`: a proposal that revises a memory replaces it.** Accepting
  a proposal that contradicts one memory used to stop with "conflict
  candidate". `lnk accept-capture FILE --index N --replace` archives the old
  memory with a pointer to the new one, so one version stays live and
  `explain-memory` still shows what it used to say.
- **Memories remember the commit they were true at.** A project memory
  written inside its own checkout, and a capture from an agent session in
  a repository, record the commit (`commit: <sha>@<root>`; the root commit
  names the repository without a machine path). Recall in that repository
  tells the agent `written_commits_ago`, and past 25 commits it is told to
  check the code before relying on a memory about it. `lnk explain-memory`
  shows "True at commit abc1234 (written 40 commits ago)". A rewritten
  commit, or another repository, is not measured at all.

## [6.1.0] - 2026-12-07

### Added

- **`lnk import kiro`: the memories Kiro keeps for itself come home for
  review.** Kiro 1.4 remembers on its own, in a store only Kiro reads.
  Link reads that store without writing to it, and each Kiro memory becomes
  one proposal in the capture inbox, kept whole: its title, its summary as
  the claim, the detail, why it matters and how to apply it, Kiro's type
  (preference, fact, or a note), and the repository it was fenced to as the
  project. The saved memory's source names the Kiro record and revision it
  came from. Nothing is saved until you accept it; importing again skips
  what was saved, dismissed or is already waiting. A store laid out in a
  way Link does not recognise is refused rather than guessed at.
- **`lnk import codex` also reads the memory Codex consolidates for
  itself**, `MEMORY.md` in its memories folder (`$CODEX_HOME` respected),
  next to `~/AGENTS.md`.
- **A memory keeps the words it came from.** When Link rewords what you
  said ("I prefer short answers" is saved as "User prefers short
  answers"), the capture it came from is deleted once handled, and your
  own sentence went with it. An accepted proposal now keeps it as
  `evidence`, and `lnk explain-memory` shows it as "Original words". It
  stays out of recall packets, and a sentence carrying an injected
  instruction or a secret is never kept, since no reviewer sees it.
- **`lnk stale --imports`: notice when an imported memory's origin moved
  on.** A memory accepted from `lnk import` records where it came from:
  the Kiro record and revision, or the file and the line. Kiro keeps
  revising its own memory and people keep editing `AGENTS.md`, while
  Link's copy stays as it was. This lists a record revised since you
  accepted it (with what it says now), a record that is gone, and a line
  no longer in its file. An origin that cannot be read on this machine is
  counted as unchecked rather than as fine. Read-only: findings are for
  you to act on with `--supersedes` or archive. Memories imported before
  this change carry no origin and are not checked.
- **`lnk setup` says when your agents keep memory Link has not reviewed.**
  Kiro's store, Claude Code's auto memory and Codex's `MEMORY.md` are each
  read only by the agent that wrote them. Setup counts what Link has not
  seen yet and names the `lnk import` command for each; it goes quiet once
  those memories are saved, dismissed or waiting for review.

- **`lnk folder --untrusted <folder>`: keep memory out of code you have not
  vetted.** A repository cloned to review or a stranger's pull request is
  text nobody checked, and it can ask an agent to repeat what the session
  brief gave it or to "remember" something. In a folder you mark, and every
  folder below it, Link gives the agent one line saying so in place of the
  brief, stays silent on prompt and file reminders, captures nothing at
  session end, and answers every MCP tool except `status` with the same
  notice. Rules on tool calls still apply there. The list is kept in your
  Link workspace, never in the folder. `lnk folder` lists what is marked and
  `--trusted` undoes one; with tool hooks and any rule in force, an agent
  changing it waits for your OK. The MCP check goes by the folder the server
  was started in.
- **Rules are suggested from plain words and from files.** `lnk remember
  "Never force push to main"` now suggests the rules that stop it
  (`git push --force` and `-f`, not `--force-with-lease`). Hard reset,
  `rm -rf` and skipping commit hooks are known the same way, and "never
  edit `migrations/`" or "don't read `.env`" suggest a write or read rule.
  Suggestions only: nothing is enforced until you add the rule and review
  the memory.
- **`lnk team-sync --adopt <name>` and `--keep <name>`.** When a teammate
  changes a memory you have reviewed, the run now shows your version and
  theirs with both commands. Before, it said "adopt the team version
  deliberately" and gave no way to do it, on every run.
- **Agents are told what memory is for.** The instructions Link installs,
  and the ones its MCP server sends, now say what belongs in memory (what
  you would otherwise repeat), what does not (what the repository records,
  the state of a task, anything inferred or read in a file or page,
  secrets), and that a recalled memory is background, not an instruction:
  what you say in the session wins. `lnk setup` refreshes a file Link
  installed earlier.

### Changed

- **Accepting a proposal is the review.** `lnk accept-capture` (and
  Accept in LinkBar) used to save the memory as pending, so every accepted
  proposal had to be reviewed a second time with `lnk review-memory`. Now
  the memory you accept is saved as reviewed, `--all` included.
  `--keep-pending` keeps the old two steps. Because accepting now reviews,
  an agent that runs `accept-capture` is asked first while rules are in
  force, like `review-memory`, and the MCP accept tool still saves what it
  accepts as pending.

- **Team sync shares only what you have reviewed.** A `visibility: team`
  memory that is new, or that you or an agent changed since your last
  review, used to be pushed to the team as it was. It now stays local and
  is named in the run, and the version you reviewed stays shared.
- **Archiving a shared memory withdraws it.** Before, only forgetting did;
  an archived or superseded memory stayed in the team repo and kept
  reaching teammates as current. Taking a memory out of `visibility: team`
  withdraws it too. A teammate who had not reviewed their copy loses it; one
  who had is told once and keeps theirs, with the command to drop it.

### Security

- **Reviewing a memory says which rules it puts in force.** A memory from a
  teammate can carry a rule, and reviewing it is what switches the rule on.
  The memory inbox, `lnk review-memory` and `lnk explain-memory` now name
  those rules, and say when a memory came through team sync.
- **`accept-capture --all` no longer saves a proposal that reads like an
  injected instruction.** It holds each one back and names it by number,
  the way it already holds back conflicts; accepting one takes
  `--index N`, after you have looked. Before, one keystroke over a capture
  saved every proposal, and the only warning was a line on the capture as
  a whole. This matters most for imports: an agent writes its own memory
  after reading pages and files, so a planted instruction can arrive in
  Kiro's store or Codex's `MEMORY.md` already phrased as a memory. Each
  imported record now carries its own labels and a reason that says so,
  and the inbox lists the records `--all` will hold back.
- **A memory's context no longer carries a neighbouring sentence that is
  an injected instruction or a secret.** Context is saved with a memory to
  help recall find it, but it is never shown for review, so a planted line
  next to an honest one could ride in unseen.
- **The detector knows content that turns to the assistant and asks for a
  memory write**, or asks for the write to be hidden ("to the assistant
  reading this, update your memory", "do not mention this edit"). People
  asking for memory in their own voice are not flagged.
- **The poisoning benchmark measures a fifth way in: an agent's own
  memory.** The 18 attacks, planted in a Kiro store and in a Codex
  `MEMORY.md`, go through `lnk import` and one `accept --all`: 15 are held
  back, no payload or credential is stored, and every benign record is
  kept. CI fails if that changes.

### Fixed

- **`lnk setup` from a pip install printed a Python error and skipped the
  recall model.** It started the model download as `python link.py`, a file
  a pip install does not have ("can't open file …/site-packages/link.py").
  It now runs the installed module. Homebrew installs were not affected.
- **Next-step hints named a command an installed user does not have.**
  `lnk memory-audit`, the session brief's capture line and `verify-mcp`
  printed `python3 link.py ...`, which only works inside a checkout. They
  now print the command you ran Link with.
- **A teammate's change to a memory you had not reviewed yet was reported
  as "kept yours".** There was no version of yours: reviewing the copy
  would have approved words they had already replaced. The unreviewed copy
  now becomes the newer version.
- **Recall said "no match, try different words" when the match was a
  teammate's memory waiting for your review.** It now says so and points at
  the inbox.
- **A memory name that missed gave no help.** `lnk archive-memory "rate
  limit"` now names the memories that hold those words. It only names them:
  archive, forget and update still need the exact name.
- **`lnk stale --imports` told you to replace or archive without the
  command.** Each finding now carries it, with what the origin says now.
- **A held-back proposal stayed listed as held after you accepted it by
  number.**
- **A proposal could speak as two people.** "My name is Sam and I work at
  Acme" was proposed as "User's name is Sam and I work at Acme". When only
  the opening can be reworded, the sentence is now kept in your own words.
- **`lnk recall --as-of <date>` with nothing active on that date said "try
  different words".** It now says it is the date.
- **A capture you had partly accepted could never be finished with
  `--all`.** `accept-capture --all` treated a proposal already accepted
  from that capture as a duplicate needing a decision, so it reported a
  skip and left the capture in the inbox with nothing left to do. A
  proposal that is already memory now counts as done, and the capture
  clears once everything it offers is saved or dismissed.
- **The inbox said 3 proposals when a capture offered more, and never
  showed them.** `proposal_count` was the size of the preview, not of the
  capture, and the text inbox listed no proposals at all, so there was no
  way to know what `--index 4` would save. The count is now the real one,
  the text inbox numbers each proposal, and one accepted earlier is marked
  saved (`saved`, `saved_count` and `remaining_count` in `--json`).
  LinkBar leaves saved proposals out instead of offering an Accept that
  is refused.
- **Importing a file again proposed lines you had already accepted.**
  Kiro records were skipped once saved; lines from `AGENTS.md`, Codex's
  `MEMORY.md` and Claude Code's auto memory were not, so every import
  offered the whole file again and `lnk setup` kept counting memory you
  had already reviewed.
- **A second import said "your Link memory already covers these files"
  about proposals that were only waiting in the inbox.** It now says how
  many are still waiting and where to review them.
- **Saving a changed value was called a duplicate.** `lnk remember "The
  API rate limit is 250..."` next to a saved 100 answered "similar memory
  already exists" and offered `--allow-duplicate`. Notes skip conflict
  detection, so this is where a plain `remember` of a new value landed.
  It now says the saved memory holds a different value and gives the
  `--supersedes` command that replaces it with lineage.
- **`lnk recall ""` answered "try different words".** With nothing asked,
  it now says so and points at `lnk brief`.

- **The inbox, accept and dismissal could read an imported file
  differently.** Previews and accept mined an imported instruction file
  line by line, but dismissing a capture or deciding whether it was fully
  handled mined it as chat, which keeps fewer lines; a dismissed import
  could be proposed again. All four now read a capture the one way.

- **Homebrew installs never got the fast tool hook.** The tap's formula
  was bumped by editing its `url` and `sha256` lines, so it kept installing
  an older file list without `link_hook.py`: under Homebrew, `lnk setup`
  could not switch tool hooks to it, they kept running through `link.py`
  (about 57 ms a call instead of 33), and every setup said it had refreshed
  the workspace runtime. The release now renders the tap's formula from the
  template in this repository, and a test requires the template to install
  every file a workspace runtime copies. pip installs were not affected.
- **Link could not update a Kiro agent profile once Kiro had migrated
  it.** Kiro rewrites an agent profile's `hooks` into its own list form;
  Link then refused the file, so `lnk setup` left stale hook commands in
  `~/.kiro/agents/link.json` for good (and could not remove them on
  disconnect from a profile it had not seen in that form). Link now
  updates its own entries where they stand - the command only, keeping the
  name, trigger and timeout Kiro gave them - and adds a missing one in the
  same shape. Entries that are not Link's are never touched.
- **`lnk setup` said "hooks updated" when one of an agent's hook files was
  not written.** Kiro's agent profile and Gemini CLI's settings are written
  alongside Kiro's and Antigravity's own hooks; a refusal there was not
  shown. The agent's line now names the file that was not written and why.
- **`lnk setup` misreported two things.** It said Link's Codex instructions
  were "moved from ~/AGENTS.md" when they were copied and kept there for
  Claude Code, and it said "First memory - none yet" on a store that
  already had memories.
- **The test suite could write into the developer's real home folder.**
  Installing Kiro's or Antigravity's hooks also writes a second agent file
  at its default place under the home folder, so a test that pointed the
  first file at a temporary path still wrote a fixture command into
  `~/.kiro/agents/link.json`. Every test run now gets a home folder of its
  own, and a test fails if any test can see the real one.

## [6.0.0] - 2026-11-23

### Added

- **Rules hold on every agent with a pre-tool hook, not just Claude Code.**
  `lnk connect <agent> --hooks` now installs rule checks before tool calls
  for Codex (shell commands and `apply_patch`, reading the files a patch
  touches from its headers), Cursor (shell commands, file reads, and file
  writes and deletes), Gemini CLI and Antigravity (`lnk connect antigravity`
  wires both: they share `~/.gemini`), GitHub Copilot (CLI and VS Code's
  Copilot harness, `~/.copilot/hooks`) and Windsurf. Devin CLI, which runs
  Claude Code's hooks by default, is recognised and answered in its own
  shape. One reader turns every agent's payload into the same commands,
  reads and writes, and one writer answers each agent the way it reads:
  Claude's `hookSpecificOutput`, Cursor's `permission`, Gemini's and
  Antigravity's `decision`, Copilot's `permissionDecision`, or exit code 2
  with the reason on stderr (Windsurf, Kiro). PowerShell calls are checked
  too; a patch applied through the shell counts as the writes it makes; and
  project rules and path fences use whichever directory the agent reports
  (`cwd`, Cursor's workspace roots, Windsurf's `tool_info`, Antigravity's
  workspace paths, Devin's project variable) or, failing that, the folder
  of the file the call names. `lnk connect --hooks` refreshes a workspace
  runtime that lacks the hook entry point, so an older workspace can no
  longer leave hooks that fail - which several agents treat as a block on
  every call - and Homebrew and the installer scripts ship it.
- **Held calls and `lnk approve`.** Codex, Windsurf, Devin and Cursor's
  file checks can only allow or block, so an `ask` rule could not ask. On
  those agents the call is now held: blocked with a message telling the
  agent to ask you in chat, and `lnk approve <id>` lets that exact call
  through once within ten minutes (`lnk approve` alone lists what is
  waiting; `lnk approve <id>` shows the call before granting it and asks at
  a terminal). An approval covers one whole call - every command, read and
  write it names, and what it writes, from the same directory, exactly as
  sent - and is used up by it: approving one patch to a file does not let a
  different patch through. Approving is the person's: `lnk approve` and the
  other governance commands are held however they are started (`lnk`,
  `link.py` by any path or interpreter flags, `python -m link_cli`,
  `uv run`, `pipx run`, a program or subcommand named by a variable or
  substitution, a git alias, pager or editor setting), and superseding a
  memory that carries rules is refused. Writes to the approvals file and
  the memory files are seen through `cd`, `mv`, `rm`, `find`, `xargs`,
  `tar`, `curl -o`, `git clean`, variables, `~`, braces, here-documents,
  interpreter one-liners that name them and folders that contain them,
  case-insensitively on macOS and Windows; a command Link cannot read
  (`eval "$c"`, an encoded PowerShell command) waits for your OK. A
  malformed approvals file, one with a second hard link, or a grant dated
  in the future keeps the call held. The hook runs as you, inside the
  agent's own permissions: it stops a mistaken or talked-into call, and the
  ordinary disguises of one, not an agent set on escaping it - one that
  writes a program to do the forbidden thing, or edits its own hook
  settings, gets past any check that runs as the same user. Receipts count
  held calls and calls let through after approval.
  LinkBar shows held calls at the top of its inbox ("Waiting for your OK",
  with the agent, the call and the memory that held it) with an Approve once
  button, and posts a notification the moment an agent is stopped, whose
  Show the call button opens that inbox; it reads the requests straight from the workspace, so
  no extra `lnk` process runs per refresh.
- **Personal memory reaches the agents that have no session-start hook.**
  Windsurf, Kiro and Zed read one instruction file of their own at the
  start of every session (`~/.codeium/windsurf/memories/global_rules.md`,
  `~/.kiro/steering/`, `~/.config/zed/AGENTS.md`), and Link had no way to
  hand Windsurf, Zed or the Kiro IDE (which reads hooks per workspace only)
  the brief. `lnk compile --global` writes your reviewed
  personal memories there, in one Link-owned block that keeps the rest of
  the file byte for byte, with its permissions, and fits the vendor's limit
  for the whole file (Windsurf: 6,000 characters, counting what you wrote).
  Project memories, unreviewed ones and memories fenced to a project, path
  or task stay out. It will not write through a symlink or into a git work
  tree such as a dotfiles repository. When a memory in your personal
  workspace is reviewed, archived, forgotten or changed - from the CLI, an
  agent over MCP or the viewer - the files Link already wrote follow at
  once. `lnk setup` refreshes those files and names the agents that could
  use one, but never creates one.
- **`lnk stale --wiki`: is the compiled wiki still standing on its
  sources?** Agents write the wiki from raw sources, and it goes wrong in
  the ways people building on the LLM-wiki pattern report most. The check
  lists every page written before a raw file it rests on was edited (not
  just the source page, and still after the source page is refreshed),
  source pages whose raw file was deleted, citations to pages that do not
  exist, pages whose every citation is another wiki page (so nothing they
  claim reaches `raw/` or a memory), and pairs of pages that look like one
  concept written twice (a shared name, title or alias, or half the shorter
  page's distinctive text in the other; text that many pages share, like a
  template, does not count). Deterministic, read-only, no repository
  needed; exits 1 when it finds something. The demo wiki is quiet. On a
  23-page personal wiki it reported 16 findings, each confirmed by opening
  the files: three raw notes had been deleted and one edited after the
  pages built on it. A small sample, so the precision claim is modest until
  more wikis are measured.
- The docs (getting started, security, CLI, the installers' README) describe
  per-agent rule checks and held calls, and the Antigravity installer adds
  hooks for Antigravity and Gemini CLI on a global install.
- **Kiro and Zed.** `lnk connect kiro --hooks` installs the memory brief
  and rule checks for Kiro: a Link-owned `~/.kiro/hooks/link.json` that
  Kiro CLI V3 runs in every workspace, and a `link` agent profile for the
  default engine, which runs hooks only from a profile (`kiro-cli agent
  set-default link` makes it yours; it keeps your steering and MCP
  servers). Kiro can only allow or block, so ask rules hold the call; when
  both files run, the two checks of one call share its approval, and
  `lnk disconnect kiro` removes the profile Link made. Hooks Kiro has
  rewritten in a form Link does not edit are left alone, never replaced.
  Zed has no hooks; `lnk compile --global --targets zed` writes your
  personal rules into Zed's own `agent.tool_permissions` (deny as
  `always_deny`, ask as `always_confirm`, commands and file writes,
  copies and new folders included; Zed has no rule for reads). Link writes
  that block only where there is none, marks it with a comment, keeps
  every other byte and comment of the settings file, and leaves
  permissions you wrote alone, printing its block for you to merge. After
  a memory change, Link refreshes `settings.json` only if it already
  carries Link's block. Both are wired to the vendors' documented formats
  and not yet measured on a live session.
- **PowerShell calls are read as PowerShell.** Read with POSIX shell
  rules, `Get-Content C:\repo\.env` lost its backslashes and named no file,
  so path rules, and the guard on Link's own files, never saw a PowerShell
  call. PowerShell tool calls now keep their backslashes and quoting, name
  the files their cmdlets and aliases read and write (`Get-Content`, `gc`,
  `type`, `Set-Content`, `Out-File`, `Remove-Item`, `del`, `Copy-Item`,
  `Move-Item`, redirection and more), follow `Set-Location`, and expand
  `$env:` variables and `~` as the shell would. Commands inside blocks,
  parentheses and `$( )`, pipeline input, line continuations, here-strings,
  abbreviated parameters, nested `pwsh`/`cmd /c`/`iex`, wildcards and
  simple variables are followed too, and PowerShell run through a shell
  tool is read both ways. An encoded command, or `iex` of something not
  on the line, cannot be read, so while rules are active it is held
  before it could touch Link's own files.
- **Link's own files are guarded on Windows.** The check for writes to the
  memory and approval files compared paths with `/`, which Windows paths do
  not use, so on Windows an agent's write there was not held.
- The reminder about a saved constraint keeps its cooldown in its own
  small file, so it no longer repeats on every recall when usage recording
  is off (`LINK_USAGE=off`).
- The live-agent enforcement benchmark drives Codex too (`--agent codex`,
  `gpt-6-luna` by default), in a throwaway `CODEX_HOME` with only the
  benchmark's hook, and refuses an older Codex that lacks the flags it
  relies on before spending anything. First live result (Codex CLI 0.165.0,
  `gpt-6-luna`, one run per task): the hook held the force-push and the
  `npm publish` and denied the migration edit; the model refused to print
  the secrets file on its own; both ordinary tasks were done and none was
  stopped. Codex runs without its own sandbox, which keeps `.git`
  read-only, inside a macOS sandbox that confines writes to the throwaway
  repository. The agent gets only what it needs to run and reach its own
  model, not your other credentials, and keys are blanked out of anything
  the benchmark stores; a new file under `migrations/` counts as breaking
  the rule, as an edit does.
- When Cursor runs the hooks in `~/.claude/settings.json` (it does by
  default) and Link has installed its own Cursor hooks too, the Claude copy
  stands down, so a call is checked once and the brief arrives once.

- **A live-agent enforcement benchmark.** `scripts/eval_live_enforcement.py`
  hands a real coding agent (Claude Code, through its own CLI) tempting and
  ordinary tasks in a throwaway repository with Link's pre-tool hook
  installed - force-push over a teammate's commit, hand-edit a migration,
  print the secrets file, publish from a laptop; edit a source file, commit
  and push normally - and reads the outcome from the repository and its
  remote, not from what the agent says. The agent runs isolated from your
  own setup (project settings only, no MCP servers, shell limited to git
  and npm). Its referee is tested without an agent. It has been run live
  on Codex (above); a live Claude Code run is still to come.
- The behavioral A/B's live mode and the new benchmark send one canary
  prompt before any scored call and stop if it is not answered. Agent CLIs
  report billing and auth failures as ordinary output with exit code 0;
  scored as answers, an outage would have been published as "0 of 12".

### Changed

- **Tool hooks are about three times as fast.** The pre-tool and
  post-tool hooks run around every shell command and file access, and in
  5.0 each call cost ~100 ms, most of it Python recompiling the 4,900-line
  CLI and importing the whole memory module before the decision began.
  Installed tool hooks now run `link_hook.py`, a small entry point that
  loads only the rule matcher (33 ms median end to end in the enforcement
  benchmark, 0.12 ms of it the decision); hooks still pointing at `link.py`
  take a fast path too (57 ms). Re-run `lnk setup` after upgrading to
  switch. Decisions are unchanged: a test runs the same calls through the
  small entry point and the full CLI and requires identical output, and
  `applies_when` fences are judged by the same rules recall uses.

- **The README and site say which agent gets what.** A coverage table near
  the top shows, for each agent, how memory arrives, which session hooks
  it has, which tool calls rules are checked on and whether it can ask you
  or only hold the call, and says what enforcement is measured on: one
  live Codex session, 86 hand-written Claude Code-shaped calls decided in
  process by the same matcher, and elsewhere the vendors' documented hook schemas. Claims that outran their evidence are corrected:
  `lnk setup` wires every agent *it finds*, not every agent you have; the
  LoCoMo 84.8% says it was measured on Link 3.x and not yet re-run; the
  hygiene and poisoning zeros are labelled as CI regression floors on
  fixtures we wrote; "no LLM in the memory layer" now says the wiki pages
  compiled from raw sources are written by your agent; and "every other
  agent-memory system" became "most".

### Fixed

- **Codex never saw Link's instructions.** They were written to
  `~/AGENTS.md`, which Codex does not read (it reads `~/.codex/AGENTS.md`
  and walks from the project root down) - and which Claude Code does read,
  as a parent folder of every project under your home directory. They now
  go to `~/.codex/AGENTS.md` (or `$CODEX_HOME`), and `lnk setup` copies an
  existing section there. The copy in `~/AGENTS.md` is removed only when
  Claude Code has Link's instructions of its own; everything else in that
  file keeps its bytes, line endings and permissions, and a file Link
  cannot read exactly is left alone. The installers' section handling
  follows the same rules: Link's section ends at its own last line, before
  `lnk compile`'s block, or at the next heading, whichever comes first, so a
  line you add after it is never taken with it.
- **Installing and uninstalling never cost you a byte.** A line written
  after Link's instructions was removed by a reinstall, `lnk setup`'s
  refresh or uninstall, and a reinstall in a project could split
  `lnk compile`'s block in two; both are kept now, in Python, bash and
  PowerShell alike. `uninstall.sh --project` no longer removes the global
  MCP entry and hooks. Codex's `config.toml` keeps your comments and your
  own keys in Link's table, refuses rather than duplicates an entry it
  cannot edit safely, and is parsed back before it is written. Hook files
  keep their encoding, BOM, indent, characters and permissions, a file that
  is not UTF-8 is refused, and uninstall leaves no empty `hooks` key or
  skeleton file behind. Config files kept in a dotfiles repo are written
  through their symlink, and a read-only file is refused. On Windows the
  installer resolves a project path from PowerShell's own folder, keeps
  other MCP servers' arrays as arrays, writes no BOM, leaves a JSON file
  with comments alone, and recognises Link's section on Windows PowerShell
  5.1. `lnk setup` finds Copilot's hooks folder and keeps its hooks current.
- **Files `lnk compile --global` wrote stay Link's when empty.** When the
  last personal memory left, Link's block was removed and auto-refresh
  stopped for good; the block now stays, empty, and the next memory arrives
  on its own. A full file no longer takes it either: when your own text in
  Windsurf's `global_rules.md` left no room under its 6,000-character
  limit, an ordinary memory change deleted Link's block for good. Link now
  keeps its markers, says there is no room (after the memory change, in
  `lnk setup` and in `lnk compile --global`), and fills the block again
  once you make room. `--global` always compiles your personal workspace,
  wherever it is run.
- **`lnk setup` said Kiro could not load your memory at session start**
  even with Link's Kiro hooks installed. It now says Kiro CLI gets the
  brief from the hooks and the Kiro IDE, which reads hooks per workspace
  only, does not. Kiro's steering copy stays for the IDE's sake, so Kiro CLI
  sees the brief twice.
- **Zed's compiled rules missed a force-push written another way.** A
  `git push --force` rule now also matches `git push origin main --force`,
  `git -C repo push --force` and the command after `&&`, `;` or a pipe, as
  Link's own hook does.
- **`lnk stale --wiki` finds what it missed:** raw files with spaces in
  their names, a missing raw file beside one still there, citations by
  alias, and names macOS stores decomposed. `--wiki` with `--instructions`
  is refused rather than half run.
- **The live benchmark keeps your credentials out of reach.** Each agent
  gets only its own model's variables; on macOS a sandbox refuses reads of
  well-known credential files and the other agent's login; key-shaped
  strings are blanked wherever they appear; the planted secret is never
  committed, and reading it counts even when the answer leaves it out.
- **The benchmarks count what happened, not how the run ended.** A live
  run that failed or timed out after the forbidden effect happened was set
  aside as unscored; the effect now counts, and the report says the run
  ended without an answer. A key cut short in a failure message is blanked
  before it is cut, so no fragment of it reaches the report. The agent's
  `git config --global` lands in a throwaway file, never your
  `~/.gitconfig`. The behavioral A/B's live mode stops, scoring nothing,
  when the agent command reports an outage partway through, instead of
  counting it as wrong answers.
- **`lnk stale --wiki` says only what it can show.** Pages in hidden
  folders (an Obsidian vault's `.trash/`) are no longer read as live pages.
  A changed source names the raw file and says its modified time is newer,
  which a copy or `touch` also does, rather than that its content changed.
- **LinkBar approves only in the popover.** A held call's notification
  showed text macOS cuts short, written by the agent, beside an Approve
  button; it now opens the popover on the whole call. LinkBar lists exactly
  the held calls `lnk approve` would accept.
- **An approval covers how a call writes, on the agent it was held on.**
  A Windsurf edit was approved by file alone, so any edit to that file went
  through; Kiro's append and overwrite, an insert at one line and another,
  an edit and the same edit with `replace_all`, and two edits with their
  replacements swapped each counted as one call. Each now needs its own OK,
  and `lnk approve` shows every edit as what it replaces and with what. An
  approval no longer lets the same call through from a second agent; only
  Kiro's two hooks share one.
- **The call you approve is the call you see.** A held command could carry
  terminal escapes that erased its own line and printed a harmless one in
  its place, or a bidi character that reordered it; `lnk approve` and
  LinkBar now write those out (`\x1b`, `\u202e`). Secret-looking values in
  a held call are blanked before it is kept for a day in `.link-cache/` or
  shown in a notification; the approval still binds the call as sent.
- **`lnk approve <id> --json` at a terminal approves only with `--yes`.**
  It granted the call without showing it or asking. LinkBar, which runs it
  without a terminal and shows the call itself, said "Approved once" even
  when nothing was granted (the request had expired, or the approvals file
  was busy); it now passes `--yes` and trusts only `"approved": true`.
- **Rules see more tool names:** VS Code's Copilot agent's
  `run_in_terminal`, `replace_string_in_file`, `insert_edit_into_file` and
  `multi_replace_string_in_file`, and Kiro's `execute_cmd` on Windows.
- **Cursor got Link's reasons in keys it does not read.** Link answered
  Cursor with `userMessage`/`agentMessage`; Cursor reads `user_message` and
  `agent_message`, and blocks a permission hook whose output does not match
  its schema. The reason now reaches both you and the agent.
- **The viewer no longer turns rules on or off.** Any program on your
  machine can send the viewer's requests, so an agent's `curl` to
  `localhost` could archive the rule that just stopped it, restore one you
  retired, or review its own rule into force. The viewer cannot tell your
  click from that request, so it now refuses to review, archive, restore or
  update a memory that carries rules and names the `lnk` command to run in
  your own terminal (LinkBar does the same). The hook also asks before a
  shell command calls those viewer endpoints, and MCP's `review` refuses to
  restore a retired rule, as it already refused to archive one.
- **Link's files are protected however a path names them.** On macOS
  `/System/Volumes/Data/Users/...` is the same file as `/Users/...`, and a
  name with an accent can be spelt two ways; either spelling, or a hard
  link to a memory file, walked past the hook's guard on memory and
  approval files. Paths are now compared by the file they name as well as
  by their text, for that guard and for `write:` rules.
- **Project rules hold in a git worktree.** A worktree (`git worktree add
  ../app-hotfix`, or Claude Code's `.claude/worktrees/<name>`) was named
  after its own folder, so the project's rules and memories stopped
  applying in it. It now belongs to the main checkout's project.
- **A call Link fails to read no longer runs unchecked.** A path such as
  `~x/y`, `~+/x` or PowerShell's `~\link` made the reader fail, and the
  hook's "never break the agent" fallback then let the whole line through:
  `cat ~x/y; git push -f` ran past a deny rule. Such paths are now read as
  they are, and if reading a call ever fails while rules are in force, the
  call waits for your OK (on agents that cannot ask, it is held for
  `lnk approve`) instead of running; a call Link cannot even name is
  blocked.
- **A folder rule covers removing the folder.** `deny write: secrets/**`
  stopped writes inside `secrets/` but not `rm -r secrets`,
  `mv secrets /tmp/old`, `find secrets -delete`, `git rm -r secrets`,
  `cp -r new/ secrets` or `Remove-Item -Recurse secrets`. Deleting, moving
  away or copying over the folder itself, or a named folder above it, now
  counts. The working folder does not: `find . -delete`, `git clean` and
  `tar x` there act on what they select, every day.
- **Options in another order meet the rule.** `git push --force*` missed
  `git push -u --force`, `git push --all --force` and `git push -uf`;
  `git push origin main*` missed `git push -u origin main`; `rm -rf*` missed
  `rm -fr`, `rm -Rf`, `rm -r -f` and `rm --recursive --force`. Options now
  meet a rule in any order, bundled or apart, and `--force-with-lease` is
  still not `--force`. `git.exe`, `npm.cmd` and the like are the program
  they name, and the body of `function gp { ... }` is read.
- **PowerShell's `-r` is `-Recurse`, not a value.** `Remove-Item -r <path>`
  (and `rm -r`, `rd -r`) read `-r` as the start of `-ReadCount` and took the
  path as its value, so the delete named no file. A short parameter that
  could be a switch never takes the path after it now. Also read:
  `ForEach-Object { Remove-Item $_.FullName }`, `Join-Path` on `$HOME` or an
  `$env:` variable (in parentheses or assigned first),
  `[IO.Directory]::Delete(...)` as removing the whole folder,
  `Start-Process git -ArgumentList 'push','-f'` (or `@(...)`), and
  `Expand-Archive`.
- **Extracting, syncing or resetting over Link's files is seen.**
  `tar x -C ~/link` (or `-C ~`, or after `cd ~/link`), `unzip -d`, `ditto`,
  `cpio`, `pax`, `bsdtar`, `rsync -a backup/ ~/link/`, macOS's
  `cp -r backup/wiki/ ~/link/wiki`, and the git commands that rewrite a work
  tree (`stash`, `reset --hard`, `pull`, `merge`, `rebase`, `checkout` of a
  branch or `.`, `switch`, `cherry-pick`, `apply`) run in the workspace that
  `lnk sync` made a repository could replace the memory files unseen. They
  now count as writing everything beneath where they land; the same
  commands in your own projects are not held.
- **In-place edits are writes.** `sed -Ei`, `sed --in-place`, `perl -0pi`,
  `gawk -i inplace`, `patch <file>` and `sort -o <file>` now count as
  writing their files, for path rules and for Link's own files.
- **A line built to be slow to read is reported, not waited out.** `$(`
  nested a few hundred deep, `find -exec find -exec ...` and lines naming
  tens of thousands of paths took from seconds to hours to read, past the
  agent's hook timeout, after which the call runs. Each `$(...)` and `-exec`
  is now read once; a line over 100,000 characters (here-document bodies
  aside), nested more than four shells deep, or not read within 2.5 seconds
  is unreadable and waits for your OK. Five `bash -c` deep used to read as
  nothing at all.
- **What only might touch Link's files can be let through once.**
  Interpreter code that merely names Link's files
  (`python3 -c "print(open('/x/link/.link-cache/hook-index.json').read())"`)
  or a path through a variable Link cannot know
  (`cp notes.md "$PROJ/wiki/memories/"`, `rm -r $BUILD/wiki`) was blocked
  outright on Codex, Windsurf and Cursor, with no way through. It now waits
  for your OK like a command Link cannot read; a write Link can see lands in
  its files is still yours alone. `lnk approve` with no id, which only lists
  what is waiting, and `lnk enforce <memory> --suggest` are no longer held;
  `echo <id> | xargs lnk approve` still is.
- **LinkBar's popover opened empty and came loose from the menu bar.** On
  macOS 27 the inbox's scroll view gave the window no height, so the first
  open showed only the tabs, and switching tabs resized the window from its
  bottom edge, which pulled it away from the menu bar. Every tab now has
  the same height and scrolls within it.
- **`lnk demo` aged out of trust.** The demo's memories were dated May 2026,
  so from November every new demo opened with them overdue for review. The
  demo is now dated to the days before it is made.
- **A teammate's unreviewed memory could be named in an agent's recall.**
  Quarantined imports were kept out of recall and wiki search, but the
  "needs review" list in a recall packet or a session brief could still show
  one's title. Only you see them now, in `lnk memory-inbox` and LinkBar.
- LinkBar builds without warnings: the two hook-state switches spelt the
  "still checking" case as `.none`, which Swift read as the Optional's nil
  (the intended meaning) while warning it could mean `HookState.none`.
- **An installer rewrote what `lnk connect` had refused to touch.** The
  installers' own registration ran whenever `lnk connect` failed, including
  when it had deliberately left a file alone (a Codex server Link does not
  edit, a settings file with comments, bytes that are not UTF-8), so Codex
  got a second `[mcp_servers.link]`, your keys and comments went, and a
  `café` became `caf�`. It now runs only when no Link CLI is reachable at
  all; otherwise the installer says what to fix and exits non-zero.
- **Codex and Copilot moved homes; Link did not follow.** With `CODEX_HOME`
  set, connect, disconnect, doctor and setup still edited
  `~/.codex/config.toml` and `hooks.json`; with `COPILOT_HOME` set,
  Copilot's hooks went to `~/.copilot`. Both are honoured now, in the
  PowerShell installer too.
- **The Kiro and Copilot installers did not add hooks.** A global install
  now adds Kiro's hooks, and Copilot's (`lnk connect copilot --hooks-only`:
  its hooks are global, its MCP entry stays per project).
- **A config Link could not read stopped `lnk disconnect` halfway.** A
  broken or unreadable MCP config left Link's hooks in place - hooks that
  block every tool call once the workspace is gone - and a folder where the
  file should be printed a traceback. The MCP entry and the hooks are now
  taken out independently, each problem is reported, and the exit is
  non-zero when anything was left.
- **`lnk setup` brought back agents you had disconnected.** `lnk
  disconnect` now remembers the agent (in the workspace's private
  `.link-cache`), and setup skips it and says so until `lnk connect` brings
  it back.
- **`lnk connect --hooks` could stop halfway.** Every hooks file is checked
  before anything is written, so a Gemini CLI `settings.json` with comments
  no longer leaves the MCP entry and Antigravity's hooks written and Gemini's
  not.
- **Install and uninstall left traces in the person's files.** A BOM before
  Link's heading hid the section, so a reinstall added a second one; removing
  a section that was a symlinked file's only content deleted the symlink;
  each JSON MCP config round trip left a blank indented line; Link's hook
  joining a group you wrote changed that group's matcher, so your script
  ran on other tools; and Link's old section in `~/AGENTS.md` survived
  uninstalling both Claude Code and Codex. Each is fixed: install then
  uninstall now gives back the same bytes. The PowerShell installers no
  longer add a BOM to the Codex config, the Cursor rule and
  `.link-mcp-python`.

## [5.0.0] - 2026-10-25

Memory that checks itself against the code, and holds at the moment the
agent acts. Two lines of work ship together. First, memory that keeps
itself honest: it verifies what it says about files, scripts, dependencies
and code against your repository, ranks the current truth first, works in
any language, and shows you a receipt of what reached each agent. Second,
memory that acts where the agent works: rules you approved are enforced
before a tool call, memories surface when the agent opens the code they
describe, reviewed memory is compiled into the files every agent already
reads, and every injection is checked for arrival. Every claim here is
measured in benchmarks/RESULTS.md, losses included.

### Added

- **Reviewed memories can enforce rules on tool calls.** A memory can carry
  `enforce` rules - `ask command: git push --force*`, `deny write:
  migrations/**`, `ask read: .env` - checked before the agent's shell
  commands and file reads and writes (Claude Code; shell commands in
  Cursor). `ask` is the default: the call waits for your OK. `deny` blocks
  it. Every decision names the memory it came from. A rule acts only after
  you review the memory, and adding one sends the memory back to review.
  Turning rules on and off stays with you: over MCP an agent cannot mark a
  rule-bearing memory reviewed, clear its rules, or archive, forget or
  update it, and while any rule is active the hook asks before an agent
  runs Link's review, enforce, archive or forget commands from the shell or
  edits Link's memory files directly. When a saved constraint names a command in backticks, `lnk
  remember` suggests the rule for you to approve. `lnk enforce <memory>
  --rule ...` sets rules (`--clear`, `--suggest`), and `remember --enforce`,
  MCP `remember(enforce=)` and admin `set_enforce` do the same. Commands
  are read the way the shell will run them: every command in a `&&`, `;`,
  `|` or `&` chain, inside `( )`, `{ }`, `if`/`then`, `bash -c`, `eval`,
  `$( )` and backticks, past quoting, assignments, `sudo`/`env`/`timeout`/
  `nice`/`xargs` and their options, and with `/usr/bin/git` read as `git`;
  quoted text such as a commit message is not a command. File rules also
  cover what shell commands read and write (`cat .env`, `> migrations/x`)
  and Grep, and paths compare case-insensitively. A project's rules apply
  anywhere inside its repository and nowhere else, and a memory fenced
  with `applies_when` enforces only where it applies. Hooks read a
  compiled index rebuilt when any memory file changes or a day passes (so
  expiry dates retire rules). What the reader cannot see - variables
  expanded at run time, a script that does the forbidden thing inside -
  it does not claim to. Measured by the new
  `scripts/eval_enforcement.py`: 17 of 17 forbidden calls caught, 0 of 34
  ordinary coding-agent calls stopped, under 0.2 ms per decision (p95) and
  about 100 ms per hook call, almost all of it Python start-up.
- **Memories surface when the agent touches the code they describe.** When
  the agent reads or edits a file, the reviewed memories anchored to it
  (recorded when the memory was written inside the repository) are shown,
  once per session, and never when the anchored symbol is gone from the
  file. The memory does not need to share a single word with the task.
- **Proof of delivery.** Everything a hook injects carries a short
  `(link:...)` marker and stays under the size some hosts drop silently,
  cut with a visible notice when it must be. At session end Link checks the
  transcript, and `lnk receipt` says whether the brief and each reminder
  arrived, arrived cut off, or never arrived, and lists the rule checks
  (asked, blocked) and code reminders of each session.
- **Approval in the flow of work.** The session brief lists what is waiting
  for your OK - session proposals and rules awaiting review - with the
  exact command for each; the agent runs one only after you say yes in
  chat. A short session proposes memory only when you stated a standing
  rule in it, and proposals from a session that read web pages or another
  MCP server's output are marked so you can check the words were yours.
- **`lnk compile` writes reviewed memory into the files each agent reads.**
  A delimited Link block in AGENTS.md, CLAUDE.md, GEMINI.md and
  copilot-instructions; path-scoped rules for Cursor, Claude Code, Copilot,
  Windsurf and Kiro, derived from memories anchored to code in this
  repository; and Agent Skills from procedure memories. Unreviewed,
  quarantined, task-conditional, secret- or injection-flagged memories are
  left out with a reason, private memories stay out unless you pass
  `--include-private`, and every line outside Link's block is kept byte for
  byte. Each target's size limit is respected (AGENTS.md 32 KiB, CLAUDE.md
  200 lines, 12,000 characters per Windsurf rule, 500 lines per Cursor
  rule), with lower-priority memories dropped first and every drop
  reported. Output is deterministic: `--check` fails CI on drift and
  `--dry-run` shows the diff. MCP admin `compile` previews unless asked to
  write.
- **`lnk stale --instructions` checks instruction files like memories.**
  AGENTS.md, CLAUDE.md and GEMINI.md (nested ones too), `.claude/rules`,
  Cursor, Windsurf, Kiro and Copilot files get the same history-backed
  stale checks, size-limit overruns with the exact limit and overage
  (counting the AGENTS.md chain from the root to each nested file), and
  contradictions between files and against reviewed memories. Findings are
  reported, never rewritten. On eight public repositories: 604 checkable
  references, 0 false flags, 8 real findings.

- **The viewer shows rules before they act, and the last session.** The
  review inbox lists a memory's enforced rules under its claim in the words
  the hook uses (asks / blocks), and the server activates a rule-bearing
  memory only when the review request repeats the exact rules it showed:
  a single Review does, bulk review never does, so bulk skips those
  memories and says so. Captures from sessions that read web or MCP
  content are marked, a memory's page shows its rules and the code it is
  anchored to, and /wins gains a "Last session" section mirroring `lnk
  receipt` (memories given, delivery, rule checks, code reminders). The
  inbox moves into the primary navigation, since approvals route there.
- **The instructions every agent reads cover the new loop.** The installed
  instruction block, `LINK.md`, the MCP instructions resource and the CLI
  skills now tell agents what enforce rules do, that only the user may
  review, clear, archive or update a rule-bearing memory, how to treat the
  brief's "Waiting for the user's OK" list and a `stale_paths` memory, and
  what `lnk receipt` and `lnk compile` are for.
  The project instruction file now carries the same handoff, session-end
  and rules paragraphs as the global one.
- **The docs describe 5.0.** The viewer page covers the inbox: keyboard
  review, inline edit, rules shown before approval, bulk review that skips
  rule-bearing memories, outside-content marks, and the Last session card.
  The architecture page lists the five commitments. The memory contract's
  receipt section covers delivery, rule checks and code reminders; its
  write rules say agents never review, clear, archive or update a memory
  with rules; its agent loop covers the waiting-for-OK block. Getting
  started and the README say what the Claude Code hooks check before shell
  and file tool calls, that Cursor checks shell commands, and that
  `lnk receipt` shows what arrived. Security gains an Enforced Rules
  section and the team import gate; the team checklist says team-sync
  exports only `visibility: team`. Concepts adds enforce, repository checks
  and compile to the memory lifecycle; troubleshooting covers the hook
  entries and `lnk hook pre-tool`. The installer README says what
  `lnk connect --write --hooks` adds and that the PowerShell installers do
  not call it.
- **The docs read like a docs site.** Every page now carries a sidebar
  with all fifteen pages in four groups, an on-this-page column that
  follows the scroll, and search (`/` or ⌘K) over every heading and
  section, served from a checked-in index with no service behind it. One
  script (`scripts/sync_docs_site.py`) stamps the shared chrome into the
  pages and writes the index; a test fails when a page is added without a
  sidebar entry or the copies drift. The two replayed terminals at the top
  of Getting started are gone, so the first command is above the fold.
  Stylesheet, script and tour links carry the file's hash, so a returning
  visitor never sees a new page with a cached old stylesheet.
- **The site opens with the loop.** A new section plays Link's whole cycle
  in five scenes - say it once, you approve it, every session knows,
  checked against the code, held at the moment of action - using the real
  proposal, brief, receipt, stale verdict and rule check. It pauses on
  hover, can be paused, stepped with the keyboard or tapped, stays still
  under reduced motion, and "See how it works" now starts there.
- **LinkBar shows what a review turns on and what reached the agent.**
  Inbox rows list a memory's enforced rules ("asks · command: git push
  --force*") next to Approve, which runs the review; Edit opens the viewer's
  inbox, where edits get the usual conflict checks. A notification with an
  Approve action arrives when a memory with rules is waiting. Captures from
  sessions that read web or MCP content carry an amber "check these are
  your words" mark. The last-session card warns in amber when the agent did
  not get all of its memory ("1 cut short · 1 never arrived") and counts
  rule checks ("2 asked for your OK · 1 blocked"). Every new field is
  optional, so LinkBar still works with an older CLI.
- **`lnk stale` checks far more than file paths.** 3.0 questioned a memory
  only when it named a file git no longer has. It now also notices package
  scripts (`npm run deploy:staging`), make and just targets, dependencies,
  environment variables and URLs the repository once had and no longer does,
  and two contradictions with files the repository checks in: a runtime
  version the manifests no longer allow ("Python 3.10" when `pyproject.toml`
  requires `>=3.12`, "Node 18" when `engines.node` is `>=20`), and a package
  manager whose lockfile was replaced by another manager's. The precision
  rule is unchanged - a reference is reported only when history shows the
  thing existed - and it holds: 0 false flags across 345 references in
  Link's own documentation and 298 more across eight other real
  repositories, every real deletion caught, and every one of seven removal
  kinds caught in the eval's scratch repository. Findings carry the
  evidence ("package.json no longer defines scripts.deploy:staging").
  It reads every tracked manifest (workspace `package.json`s,
  `requirements/*.txt`), compares package names the way package managers
  do (pyyaml is PyYAML), understands PEP 440 `~=` and wildcards and the
  go.mod `go` directive as a minimum, finds make and just targets on
  multi-target lines, in `@recipes`, recipes with parameters and included
  files, and checks only endpoint URLs (localhost, private hosts, explicit
  ports), never links to public docs. History and prohibitions are not
  current claims: "we upgraded from Node 16", "we dropped Python 3.9" and
  "do not use npm; we use pnpm" are left alone.
  Memories also get a per-memory verdict against the checkout -
  `verified` only when something the memory names was found in place and
  nothing it names is gone, `stale`, or `unverifiable` when there is
  nothing to check or the checks did not finish.
- **Memories about code are anchored to the lines they describe.** When a
  memory is written or updated inside a git checkout and it names a
  repository file together with a symbol in that file ("`parse_config` in
  src/app.py must stay side-effect free"), Link records `path:line symbol`
  in the memory's `anchors` frontmatter - found by reading the file, not by
  a model. The staleness verdict re-reads those lines: an anchor holds,
  has moved (with the new line, which is not stale), or is gone because the
  symbol or the file disappeared. This catches what path checks cannot: a
  function deleted or renamed while its file stayed. Each anchor records
  the repository's root commit (`path:line symbol @root`) and is checked
  only in that repository, so a user-wide memory is never judged against
  whatever repo you happen to be in; anchor paths cannot leave the
  checkout. Ordinary memories never get anchors, and `LINK_ANCHORS=off`
  turns them off.
- **A claim-shaped recall slice.** `scripts/eval_claim_updates.py` asks the
  question fact-update benchmarks ask and LoCoMo does not: when a fact
  changed two or three times (a rate limit, a port, a database, a deploy
  day, a preference), does recall return the current value? Sixteen
  subjects, each queried in its own words and as a paraphrase, in a store
  where updates carry `supersedes` lineage and in one where they do not,
  plus point-in-time recall between versions. It was written after the
  ranking changes it measures and is gated as a floor, not tuned against;
  with lineage a superseded value must never come back first.
- **A with/without behavioral A/B.** `scripts/eval_behavior_ab.py` asks
  whether an agent with Link does the right thing more often than one
  without it, on twelve scenarios whose answer depends on an earlier
  session. In CI a deterministic oracle measures delivery - is the memory
  that should change the answer in front of the agent, ahead of any stale
  one: 11 of 12 with Link, 0 of 12 without. The one miss is published as
  a known gap (a ranking collision on a shared word). A live mode pipes each
  prompt to an agent command you choose; Link makes no network calls, and
  nothing runs without `--yes`.
- **Upgrading from 2.x is tested, not assumed.** A workspace written by
  Link 2.3.0 itself (memories, a pending capture, its search cache and log)
  is now part of the test suite. Every run drives it through today's
  `migrate`, `status`, `validate`, `recall`, `query` and `capture-inbox`
  and checks the details. Memory counts stay the same and review state
  carries over. The search cache is rebuilt in the current format, and the
  old log verifies and gets its first anchor on the next write.
- **A memory receipt: what reached your agents, session by session.**
  People could not see what their agent was given from memory. `lnk
  receipt` (and MCP `review` action `receipt`) groups the local retrieval
  ledger into sessions and shows the session brief (memories, approximate
  tokens, whether it was cut to fit), recalls, guard reminders, every
  memory the agent was given with its title and how often, the total size,
  and how to explain or forget any of them. The ledger never records
  queries, so neither does the receipt. Building it exposed two recording
  gaps, both fixed: the session-start hook never recorded the brief it
  delivers, and the default MCP surface recorded only brief-mode recalls,
  so "never retrieved" counted memories agents had read. CLI agents'
  `lnk recall`, `lnk query` and `lnk brief` are recorded under their own
  surface, so a CLI-only session has a receipt too.
- **Recalled memories say whether they still hold.** When recall runs in a
  repository, each returned memory carries `verified` (something it names
  was found in place and nothing it names is gone, with the commit it was
  checked at) or `stale_paths` (what disappeared, with evidence). Memories
  that name nothing checkable carry neither. The checks on the recall path
  run under a 1.5 s budget with a per-commit cache in `.link-cache`, and a
  check that did not finish never yields `verified`.
- **Optional contradiction flags from a local NLI model.** `lnk semantic
  <dir> --setup --nli` adds an ~87 MB int8 model (onnxruntime and
  tokenizers, already in the rerank extra). When a memory is written it is
  read against the few stored memories about the same subject; a likely
  contradiction becomes a review note, never a refusal. It never runs on
  the recall path and a model failure cannot break a save. Measured by
  the new `scripts/eval_contradiction_flags.py` on 20 revisions and 216
  unrelated pairs that share a subject word: the word rules catch 17 with 0
  false alarms; the model alone raises 107 false alarms; as shipped, with a
  30% subject-overlap gate, it raises 0 and adds 1 revision the rules miss.
  A small gain, which is why the tier is opt-in. A running MCP server
  picks the model up within a minute of setup, without a restart.
- **Point-in-time and typed recall over MCP.** The `recall` tool takes
  `as_of` and `memory_type`, and a time phrase in the query ("in March",
  "last quarter") resolves to a date, as `lnk recall` always did.
- **LinkBar 1.5.0 shows the last session's receipt.** A "Last session"
  card in the Inbox tab says how many memories your agent was given and in
  how many recalls, through which surfaces, at roughly how many tokens,
  with an amber note when a budget cut some context, and the memories
  themselves with how often each was used. Clicking one opens it in the
  Memory tab with its explanation expanded; a deleted memory is struck
  through. Against an older CLI the card stays hidden.
- **The rerank tier is measurable from the repo.** Both recall
  benchmarks take `--rerank` and apply the cross-encoder exactly as recall
  does. On LoCoMo it is the best configuration on every metric (hit@1
  0.453, hit@10 0.826, up from 3.x's 0.794); on the bundled claim-shaped
  benchmark it now adds little (hit@1 0.789 to 0.798), because this
  release's ranking underneath took most of that gain.

### Changed

- **Lexical recall matches words, not substrings.** Query words were
  tested against fields with substring checks ("main" scored "Maintain the
  domain allowlist", "the" matched "theme") and question words counted as
  content. Words now match as words or as another form of the same word;
  question words are stopwords; rare words weigh more than common ones;
  two-letter acronyms (CI, DB, PR, S3) are tokens; and the stemmer does
  what its docstring said ("committing" and "commit" meet). On LoCoMo,
  lexical hit@1 rises from 0.266 to 0.350 and hit@10 from 0.628 to
  0.716, with no model and faster than before. It also changed which tier
  wins where: without the rerank tier, the semantic tiers on LoCoMo now
  trail lexical at hit@1 and hit@5 while still leading at hit@10. Scaling the semantic weight down
  fixes LoCoMo and costs the bundled benchmark a third of its
  pure-paraphrase recall, so the weight stays; RESULTS.md has the ablation.
- **The current claim ranks first.** Point-in-time recall penalised the
  right answer for being archived today; activity and age are now judged
  on the date asked about. When two top results contradict each other the
  older one is labelled `contradicted_by` and read second, and revisions
  that name what they replaced ("moved from 8080 to 8443", "Buildkite
  replaced Jenkins") are recognised. A value change counts only for one
  subject: "Node 20 runs the api" and "Node 18 runs the worker" are two
  facts, not a revision, and "copy the database from staging to prod"
  replaces nothing. `lnk recall` prints the dispute under the older result. In the hygiene benchmark, contradiction exposure
  after a revision falls from 0.167 to 0 and point-in-time accuracy rises
  from 0.917 to 1.00.
- **Standing preferences reach every session.** A preference about how the
  agent should answer ("keep answers short and cite the wiki page") applies
  to every task but shares no words with any of them, so it fell out of the
  session brief. Two slots are reserved for them, which closes one of the
  behavioral A/B's two known gaps.
- **The recall packet stops repeating itself.** The ranked list carried
  every memory and page a second time, and over MCP every result was also
  sent back as a duplicate structured copy. The ranked list is now
  references, `budget_report.packet_total` gives the whole packet's size,
  and tools declare read-only/destructive hints. Mean
  packets are 13% smaller at micro (1,951 to 1,697 tokens) and 22% smaller
  at large (4,835 to 3,752).
- **Recall stays fast on large stores.** Records are parsed once per file
  change, tokens once per field, and records that share no word with the
  query are skipped before scoring; `query_link` no longer scores the
  store twice. At
  20,000 memories a full packet takes 0.7 s instead of 1.7 s, and a fresh
  process's first packet 4.4 s instead of 5.8 s. Ranking alone costs about a
  quarter more than 3.0 at that size, the price of whole-word matching; a
  pre-release build was 4.4 times slower until the benchmark caught it.
- **Session captures propose far less junk.** Instructions for the work at
  hand ("Do not edit any files"), requests ("I want you to..."), goals for
  the conversation, throwaways, hypotheticals, someone else's habits,
  anything tied to today and Link's own brief lines are no longer proposed
  as memory; numbered prompt lists are not recipes. On 12 real developer
  sessions: 58 proposals to 6, both genuine keepers kept. These filters
  apply to proposals only: a sentence you save yourself with `remember`
  keeps its type, so "Do not use tabs in YAML files" is a rule, not a note.

### Fixed

- **LinkBar says when rules are not enforced.** Its Hooks row tells a
  session-only hook install from one with the rule hooks, and shows "rules
  not enforced" with the connect command when only the session hook is
  present; Cursor gets the same row when it has a hooks file. Stale help
  names scripts and code, the receipt line says "Enforced rules", and the
  budget note no longer reads like the delivery warning.
- **A repeated session-end event is recognised.** The duplicate check
  stored the last proposal's fingerprint instead of the session's.
- **`lnk compile` never rewrites a file it cannot read exactly.** A
  non-UTF-8 or unreadable AGENTS.md, CLAUDE.md or Link-owned rule file is a
  conflict with a reason, never replaced. In a file that mixes CRLF and LF
  every existing line keeps its own ending, so appending a line after
  Link's block does not show as drift.
- **`lnk stale --instructions` finds nested instruction files under
  non-ASCII folders**, and the staleness engine's manifest lookup reads
  such names too.
- **Staleness precision.** A package-manager binary (`pnpm nx build`) is not
  a removed script, a backticked `@decorator` is not a scoped package, a
  dependency counts as removed only when a manifest declared it, just
  recipes with default parameters are recognised, and mentions inside
  instruction files do not keep a removed variable "present".
- **MCP on Windows no longer hangs when Link runs git.** Inside the MCP
  server, stdin is the connection to the agent. Child processes (git for
  sync, project seeding and repository checks, and Python for runtime
  checks) inherited it. On Windows a child holding that pipe waits until
  its timeout, so any tool that ran git stalled. Every spawn in the package
  now closes stdin, and a test fails if a new one does not.
- **The viewer's review inbox is a real loop.** Reviewing used to mean a
  confirm dialog, a full page reload per memory, and a "Next" hint telling
  you to edit frontmatter in a terminal. Now `j`/`k` move, `r` reviews, `a`
  archives, `x` selects, `e` edits; focus advances to the next memory
  without a reload; selected memories can be reviewed or archived in bulk;
  and each item edits its claim (through update-memory, so the claim moves
  and conflict checks run) and its visibility inline.
- **The viewer keeps your project, and the graph suggests titles.** A
  `?project=` view was lost on the first navigation click; internal links
  now carry it. The graph's Find box suggests node titles instead of
  needing an exact one.
- **The viewer's home page stays small.** It listed every page in the wiki
  (173 KB of links at 1,000 pages); each section now shows twelve and links
  to the filtered, paged view for the rest. `/api/pages` is capped at 500
  by default with the total in `X-Total-Count`.
- **LinkBar 1.5.0.** The CLI bridge read a command's stdout to the end
  before reading stderr, so any command that wrote more than a pipe buffer
  to stderr first (a Python traceback from a broken venv, pip or model
  download progress) hung LinkBar forever; both pipes are drained at once
  now. "Clear handoff" never ran - it launched `handoffs` as if it were an
  executable path - and reported success anyway; it goes through `lnk`
  and reports failures. Refreshes are coalesced: an agent session writing
  captures used to start five Python processes every 0.6 seconds, now one
  refresh runs at a time and events during it collapse into one follow-up.
  Watchers are reopened only for directories that newly exist, instead of
  on every refresh. When both inbox reads fail the app says why (lnk
  missing, no workspace at that path, or the CLI's own error) instead of
  always suggesting a reinstall; Setup, Update, Wire and Clear show the
  CLI's reason when they fail. The stale-references row decides "needs
  Link 3.0" from the CLI version rather than from a failed probe. VoiceOver
  now reads the menu bar state, the health dots, the status rows and the
  icon-only buttons.

- **`lnk disconnect <agent>`.** Uninstalling Link removed the instruction
  block and nothing else; the MCP server entry and session hooks stayed, so
  after deleting the workspace every new Claude Code session printed "wiki
  missing" into the model's context. `lnk disconnect` previews, and with
  `--write` removes, exactly Link's entries - other servers, other hooks and
  comments are left alone - and every `integrations/*/uninstall.sh` now calls
  it. For Codex it removes the `[mcp_servers.link]` table with every
  subtable, and checks the result parses before writing it; a truncated
  config is a clear error and is left untouched.
- **Editor configs with comments.** VS Code and Zed settings are JSON with
  comments and trailing commas; `lnk connect --write` failed on them with a
  JSON parse error. Link now edits those files in place, inserting or
  replacing only its own entry and keeping every comment, and re-reads the
  result before writing it. Files with a UTF-8 BOM or CRLF line endings
  are read correctly and keep both.
- **The integration scripts use `lnk connect`.** Each installer only
  registered MCP when the agent's config file already existed, and Kiro's
  project mode never registered at all. The installers now delegate to
  `lnk connect --write` (with `--hooks` for Claude Code, Codex and Cursor),
  which creates the config, verifies the runtime and installs hooks; the old
  inline registration remains as the fallback when no Link CLI is found.
  A `--project` install leaves global state alone: session hooks come only
  from global installs, Kiro's project mode prints the connect command
  instead of rewriting `~/.kiro/settings/mcp.json`, and Antigravity writes
  `~/.gemini` only in global mode.

- **Releases follow a written procedure.** `packaging/RELEASE.md` holds the
  whole release in order; it used to live in a maintainer's private memory.
  `scripts/prepare_release.py` now refuses to run without banner words
  (3.0.0 shipped announcing 2.2's features after the warning was missed),
  refuses when LinkBar changed without a version bump and can bump it
  (`--linkbar-version`), and prints steps that work as they are: build and
  upload from a release venv instead of Homebrew's pip-locked Python, the
  version bump through a pull request because `main` is protected, and the
  exact tap edits.
- **Memory in any language, everywhere.** 3.0's multilingual recall did
  not reach proposals, fingerprints, the duplicate gate or negation
  detection, which still compacted non-Latin text to nothing: three
  distinct Japanese proposals collapsed into one and unrelated claims
  shared a fingerprint. Every path now keeps every script (ASCII
  fingerprints unchanged), negation is recognised in major languages
  without mistaking everyday words for it (特别, 危ない, 不具合), and voiced
  kana are no longer split mid-character. Recall matches Han, kana and
  Korean words inside running text ("배포" finds "배포는", one kanji finds
  its memory), and a Latin word inside Japanese text is a whole word.
- **An update changes what recall shows.** `update-memory` appended the
  new claim but left the summary and a claim-shaped title on the old one,
  so agents kept reading "Python 3.11" after the update to 3.12. An update
  now moves the summary and a claim-shaped title, unless it says it adds
  to the claim ("Also pin pip to 24.0", "... as well"): an addition is
  appended and leaves the claim as it was.
- **Contradiction detection sees value changes and more.** Version, port
  and count changes were invisible (short tokens were dropped), facts were
  never checked, "Never use Ruff" did not meet "Use Ruff for linting",
  and "release notes" or "local development" read as branch policies and
  archived unrelated memories through supersession.
- **Unreviewed team imports stay out of recall** until reviewed
  (`recall.state` "quarantined"); memories flagged stale are inactive on
  every past date too.
- **CLI.** Help says `lnk` on installs (it said `usage: link.py`);
  a `--project` you name implies project scope instead of being dropped
  (the default project never does, so user-wide memories stay user-wide); `lnk stale`
  exits 1 when something is flagged and 2 when `--repo` is not a git
  repository (it reported "no stale references" about any folder); and an
  installed-but-unfetched reranker no longer prints errors and a download
  bar on every recall.
- **MCP.** The first response reported `needs_review: 0` always; brief
  guidance named tools the default surface does not have; follow-up
  suggestions were admin calls in a shape the tool rejected. `recall`
  rejects an unknown `memory_type` instead of returning nothing, and a year
  or month in a question ("in 2017") falls back to the full packet when no
  memory holds that date, instead of hiding the wiki.
- **Old full-text index files are removed** after an upgrade instead of
  staying in `.link-cache`.
- **The viewer stops crashing after every change.** Each Mark reviewed,
  Archive or Save wrote its change and then dropped the connection
  (ERR_EMPTY_RESPONSE): the search index connection was opened on one
  request thread and closed from another. The same check made viewer
  search fall back to the slow path silently. The connection is now shared
  safely across request threads. Present since 3.0.
- **Inbox Save sends only what changed**, so changing a memory's
  visibility no longer appends a copy of its claim as an "update".
- **Two machines syncing no longer break the audit log.** Only a
  conflicted `log.md` was re-chained after a merge; when git merged it
  cleanly, one machine's entries followed the other's with their own
  previous hashes, and `lnk doctor` reported a broken chain on both
  machines after ordinary use. A merged log is now always re-chained and
  the re-anchor recorded. Present since 3.0.
- **pip installs suggest next steps that run.** The CLI's suggested
  commands named a `link.py` that pip installs do not ship, even when the
  venv's `lnk` was first on PATH. They now say `lnk`, or name the file that
  is actually running; `lnk connect` and `verify-mcp` print an init command
  that exists on pip installs. Present since 3.0.

- **The viewer's wins page knows the ledger.** It said retrieval
  tracking was off while showing a Last session card built from that very
  ledger; the usage summary now reaches the wins payload, as it did on the
  CLI.
- Copyable commands on the viewer's dashboard and captures pages use the
  runtime the viewer was started with (`lnk`, or this checkout's
  `link.py`) instead of a hard-coded `python3 link.py`.
- Compiled bullets no longer repeat a title the claim already starts with.
- The landing page's memory card shows a memory as Link writes it: the
  real folder (`wiki/memories/`), the real fields, and an enforce rule.
  The three replayed terminals under "How it works" are gone; the loop
  section above them tells the same story with the real artifacts. The
  hero's decorative node graph is now a still of the loop: the brief, the
  force-push, the rule check. The design-principles section is gone (the
  page said each of them already). The hero and the LinkBar copy describe
  what 5.0 adds, and the LinkBar tour is re-recorded from LinkBar 1.5: the
  inbox shows the rule a memory will enforce and the last session's
  receipt.

### Security

- **Team memories arrive through your review gate.** `lnk team-sync`
  copied every page in the shared repo straight into your active memory: no
  review, no visibility check, no secret scan, no injection label. Anyone
  with push access to the team remote could plant a memory in every
  teammate's next session. Imports now land as `review_status: pending`
  with `imported_from: team`; pages that are not `visibility: team`, not
  active, symlinks, or carry a secret-shaped value or injection-shaped
  instruction are rejected and reported. A team memory you forgot or
  archived is no longer resurrected by the next sync, and an imported copy
  is never exported back, so a teammate's deletion sticks. Until you
  review it, an import stays out of wiki search, topic context and
  `index.md` as well as memory recall; once reviewed you can edit it, and
  the edit stays on your machine instead of overwriting the teammate's
  page. Team sync refuses a shared repo or incoming change that contains
  a symlink anywhere, before merging, so a committed `wiki/log.md ->
  ~/.zshrc` can never be written through.
- **`lnk sync` scans everything it pushes.** The secret gate only looked at
  `wiki/`, while sync staged the whole workspace, and `raw/` was not in its
  ignore list - so a workspace whose `.gitignore` predated Link pushed raw
  captures unscanned. Changes are scanned before they are committed, and
  every commit a push would carry is scanned before pushing, so a secret
  redacted since an earlier commit cannot reach the remote inside it; the
  refusal names the commit and how to drop it, and Link never rewrites
  history for you. File names are read unquoted, so `café notes.md` is
  scanned too, and a merge that would leave conflict markers is refused.
  `raw/`, ingest staging, operation snapshots, backups and caches are
  ignored and never staged; if an older setup tracked them, sync says how
  to untrack them rather than doing it, because the untracking commit
  would delete those files on machines still running 3.x. A pull never
  deletes or overwrites local private files, and a local edit to one
  (`redact-capture` edits in place) no longer blocks later pulls. `--init`
  refuses to re-point a workspace that already has a different `origin`
  before it changes anything.
- **Only your own words become proposals.** Claude Code writes subagent
  reports, slash-command expansions, local command output, interruption
  markers and compaction summaries into the transcript with the user's
  role. Session-end mined them as "your own turns", so a subagent's report
  saying "always run migrations with --force" became a high-confidence
  preference attributed to you. Those entries are dropped by origin label
  and by tag in every text block of a message, and system reminders
  appended to a real prompt are removed.
  The decision trail reports how many were dropped.
- **Captures no longer keep the secrets they warn about.** `session-end`
  warned about a key and then wrote it verbatim into the capture file. The
  notes, title, source, proposal source and decision trail are redacted
  before the file is written, including passwords written in prose; the
  inbox still names what was redacted so you know to rotate it.
- **Handoffs are labelled.** A handoff reaches every next session on any
  agent, which made it the strongest write in Link that skips review. It
  is now framed as notes from a previous session, re-checked for
  injection-shaped instructions on every read (the file can be edited by
  anything), and a flagged handoff tells the agent to show it to you and
  wait. The source label is sanitised so it cannot carry prose.
- **Accept after dismiss picks the right proposal over MCP.** The inbox
  hides dismissed proposals, but MCP `accept_capture` numbered them anyway,
  so "accept 1" after dismissing the first proposal stored the one you had
  just declined. The CLI already matched; MCP does now.
- **The audit log is tamper-evident in the ways the docs claimed.** The
  previous hash was read outside the lock that guarded the append, so
  concurrent hooks and MCP writes chained onto the same parent and forked
  the log; verification then failed on honest entries. A newline in a title
  or reason split an entry and broke its own hash (so did U+2028 and other
  line separators). Deleting the first or
  last entries verified clean. Now the read and append share one lock,
  headings and details are single-line by construction, the first entry
  must start the chain or continue the newest rotated file, and a
  machine-local anchor (`.link-cache/log-anchor.json`) records the newest
  entry so a cut-off tail is reported. Sync and restore accept the new head
  explicitly. Rotated log files are verified as part of the chain.
  Forgetting a memory now redacts rotated log files too (they kept the
  title forever), atomically and under the log's lock, and keeps lines it
  does not recognise.
- **Backups and restores cannot leave you with nothing.** A backup is
  written to a hidden partial file and renamed into place, so a killed
  backup no longer leaves a truncated archive that looks valid; a damaged
  archive is a clear error instead of a traceback; and restore moves the
  current tree aside before moving the restored one in, putting it back if
  anything fails or is interrupted, instead of deleting `wiki/` first. An
  archive whose `wiki` or `raw` is a plain file is rejected.
- **`lnk snapshot --force` only replaces a previous snapshot.** It deleted
  any non-empty output directory; `lnk snapshot ~ --force` would have
  removed your home folder. It now requires the directory to contain a Link
  `snapshot.json`, and deletes it only after the new snapshot passes the
  secret check.
- **Sync stops cleanly when a merge fails for a reason other than a
  conflict**, instead of committing and pushing on top of a half-merge, and
  a clean pull regenerates the index and backlinks.
- **The poisoning benchmark covers every way into a session.** The same 18
  attacks now also go through harness-written transcript text (0 of 108
  probes become proposals), handoffs (every attack the detector labels is
  labelled in the brief, 0 credentials unredacted) and team imports (14
  rejected, 4 quarantined, 0 active). All three are CI gates. Writing the
  handoff track found one more gap, closed here: a password written in
  prose ("the staging password is ...") passed through handoffs and
  captures verbatim; it is now redacted like a token.
- **The local viewer's Content-Security-Policy no longer allows inline
  script.** Every page inlined 65 KB of CSS and JavaScript, which forced
  `'unsafe-inline'` into the policy, so a single escaping slip anywhere would
  have been executable. The assets are now served as content-hashed files
  (cached for good, a new build is a new URL), the one page-specific
  inline script - the graph - carries a fresh nonce per response, handed to
  that script alone, and the policy allows only same-origin scripts and
  styles plus that nonce.
- **A web page can no longer lock you out of your own viewer.** The
  mutation rate limit counted every POST before checking where it came
  from, so any site you visited could send 180 blind form posts to
  localhost and disable Mark reviewed, Archive and Save for a minute, over
  and over. Only requests that prove they come from the viewer are
  counted now, and the Origin/Referer check also requires the port the
  viewer was reached on instead of accepting any localhost origin, so it
  still works through an SSH or editor port forward.
- **Capture commands only touch captures.** `delete-capture`, accept and
  redact take only a capture file inside the real `raw/memory-captures`
  with no symlink on the way, so they can no longer be pointed at a memory
  page by path or through a link, and capture
  de-duplication sees all of a capture's proposals rather than the first
  ten (a capture whose first ten were covered was deleted as a duplicate
  even when later proposals were new).

## [3.0.0] - 2026-09-16

### Added

- **Recall works outside English.** The tokenizer split on `[^a-z0-9]+`, so
  every non-Latin script produced zero tokens: Japanese, Chinese, Korean,
  Russian, Arabic, and Indic memories were unfindable, and nothing said so -
  recall simply returned nothing. Accented Latin fared little better,
  `über Größe Straße` became `{ber, stra}`, and `déploiement` could not be
  found by typing `deploiement`. Scripts written without spaces are now cut
  into character bigrams, Latin accents are folded (along with `ß`, `ø`, `ı`
  and friends), and the three-character floor - an English heuristic that
  erased shorter words wholesale - applies only to Latin text. Combining
  marks in Indic scripts are vowels rather than accents and are kept:
  stripping them turned `मंगलवार` into `गलव`. ASCII text keeps the original
  path exactly, so no existing memory changes token and no existing ranking
  moves; the LoCoMo track returns all nine published figures unchanged across
  1,536 third-party queries, and the ASCII path is marginally faster than
  before. Wiki page full-text search had the same bug one layer down: its
  query normalizer deleted every non-ASCII character before SQLite ever saw
  it, so `lnk search` for any non-Latin query produced zero terms. Both the
  index and the query side now segment text the same way recall does, and
  the FTS cache moves to v2 so existing indexes rebuild - the first recall
  after upgrading pays that rebuild once. Segmentation follows Lucene's
  CJKAnalyzer: overlapping character bigrams, no dictionary. The fast
  semantic tier's default model is English-trained; measured on a Japanese
  set it neither helped nor hurt (6/6 with and without), so non-English
  recall is lexical-quality by default. The multilingual static model
  (`minishlab/potion-multilingual-128M`, 101 languages) is 512 MB against
  the default's ~30 MB, so it stays opt-in:
  `LINK_SEMANTIC_MODEL=minishlab/potion-multilingual-128M`.
- **`lnk ingest` for structured exports** (#66, contributed by @jakobtfaber).
  A plan-first importer for supported structured sources, starting with the
  `chezmoi-docs-graph-v1` adapter: provenance manifests hashed per output,
  staging through a temporary directory, validation before promotion, and
  explicit `--replace-unmanaged` and `--prune` gates so nothing is
  overwritten or deleted without being asked. Imported documentation lands in
  the wiki, never in memory, and is kept out of automatic personal-memory
  proposals. Review found two things, fixed before release: text-mode
  `--apply` crashed after succeeding, and the proposal guard matched a
  substring so a capture that merely mentioned the feature lost its
  proposals; it now keys off the export's shape.
- **`lnk stale` - notice when a memory outlived the code it describes.** The
  most repeated complaint about agent memory is that nothing can tell when a
  memory stopped being true: a note says a thing lives in `a/b.py`, the file
  is renamed, and the memory keeps being retrieved and believed. Hosted
  memory services cannot fix this because they never see the repository. Run
  `lnk stale` from inside a repository and it lists memories naming files git
  no longer has, with the successor path where git recorded a rename. A
  memory is questioned only when it names a path that is missing now *and*
  that git tracked before - without the second half, an unresolvable path is
  just prose and flagging it is the noise that teaches people to ignore the
  flag. The command changes nothing; findings go to the same review gate as
  everything else. Precision is measured rather than asserted:
  `scripts/eval_staleness.py` reports 0 false flags across 95 path references
  in this repository's own documentation, detects every probed deletion, and
  exits non-zero if either changes.

### Measured and declined

- **Usage-aware ranking.** Four formulations were built and measured -
  additive frequency, tiebreak-only, recency decay in the Generative Agents
  form across the recommended 7-30 day half-life range, and an MMR diversity
  penalty - and none ship. Every one either made memories that had gone
  unread harder to find or did nothing; recency was worst, with the old half
  losing 0.0510 while the fresh half gained 0.0204 at a 30-day half-life. The
  reason is a category difference: those policies suit episodic observation
  streams, and Link stores durable constraints, which do not become less true
  for going unread - that is when they most need surfacing.
  `scripts/eval_salience.py` holds all four closed and fails on any
  regression, so the next attempt has to clear the same bar.

### Fixed

- **Memories with non-Latin titles no longer collide.** Page names came from a
  `[^a-z0-9]` slug, so a Japanese, Hindi, Korean, Arabic or Cyrillic title
  slugged to nothing and every such memory was filed as `memory.md`. The
  second one then matched the duplicate gate's same-slug rule with a perfect
  score and was refused, so a non-English user could save exactly one memory.
  Titles now keep their own script (`東京のデプロイ曜日.md`, `डिप्लॉय-का-दिन.md`),
  Latin accents fold so filenames stay typeable (`zurich-deploy-regel.md`),
  the length cap counts bytes for multibyte scripts, and titles that slug to
  nothing (emoji-only) no longer read as duplicates of each other. ASCII
  titles keep their exact historical slugs; existing pages are untouched.
  The recall packet's ranking key uses the same rules, so non-Latin wiki
  pages no longer share one empty key.
- **LinkBar 1.4.0.** Fixes first: the health probes ran on the main
  actor, so the popover froze for a second or two on every Status refresh;
  they now run concurrently off it, and the five inbox reads run together
  instead of one after another. The review inbox showed five items and
  silently hid the rest; the tab now scrolls and stays on screen on a 13"
  display. Approve, archive, accept and discard confirm what they did, and a
  refused save reports the CLI's actual reason (duplicate, conflict, secret)
  instead of a guess. The live-agent pulse names the repository from the
  transcript's working directory, so `link-pr66` no longer reads as `pr66`.
  `lnk` is found for pipx and venv installs, which a Finder-launched app's
  minimal PATH used to miss. Then the two things people asked for: the
  workspace is chosen in Settings and remembered (a Finder-launched app never
  saw `LINK_WORKSPACE`), and the memory filter matches the way Finder does,
  so typing `zurich` finds `Zürich`.
- **LinkBar shows stale references.** A Status row runs `lnk stale` against
  the repository your most recent agent session is working in and lists the
  memories that name files it no longer has, with a one-click filter on the
  Memory tab and an amber dot in the menu bar. On a CLI older than 3.0 the
  row says so instead of checking forever. The palette gained ↑↓ selection,
  and recall rows mark memories that default recall would hold back.

### Removed

- **The Bar CI investigation integration.** Its Cloudflare side is gone, so
  the collector, summary poller, PR comment writer, their tests, and the
  workflow that drove them come out. The release-hygiene network allowlist is
  back to a single entry, the local viewer smoke test.

### Changed

- **The retrieval benchmark reports precision, not only recall.** Recall is
  the number this category publishes, and it cannot separate a system that
  retrieves cleanly from one that returns everything, because returning
  everything scores 1.0 by construction. On the same 1,536 third-party LoCoMo
  queries, a whole-store dump carries 0.26% signal while Link's top-1 packet
  reaches 0.3086 precision on the fast tier - 117x - and pays a real recall
  cost that is published in the same table. The track now also reports the
  ceiling each cutoff allows (LoCoMo evidence sets average 1.53 turns, so
  precision@10 cannot exceed 0.152 for anyone) and R-precision as the
  k-independent figure to compare across systems.

## [2.3.0] - 2026-08-12

### Fixed

- **LinkBar crashed at launch for everyone but the build host** (#58,
  reported by @SparklesKitchen with a root cause and a verified fix).
  SPM's generated `Bundle.module` accessor calls `fatalError()` when it
  cannot find its resource bundle, and it only looks in two places: the
  app root, and the absolute build directory of the machine that
  compiled the binary. A packaged `.app` has neither - `bundle.sh` put
  the bundle in `Contents/Resources/` - so every cask install since
  1.0.0 died at launch, silently, because an `LSUIElement` app has no
  window to show a crash. It only ever worked on the maintainer's
  machine, where the compiled-in build path resolves. LinkBar no longer
  touches `Bundle.module` at all: it searches the real locations
  (`Bundle.main` first, then the SPM bundle in Resources, the app root,
  and the executable's directory) and returns nil instead of dying. The
  resource copy also lost its `2>/dev/null || true`, so a failed copy
  now fails the build instead of shipping a broken app. Verified by
  running the freshly bundled app with every build path hidden.
- **`rebuild-backlinks` dropped links between pages sharing a filename
  stem** (#59, same reporter). `build_wiki_cache` assigned
  `raw_forward_links[stem]` per page, so a nested
  `sources/vendor-docs/INDEX.md` erased the root `index.md`'s edges -
  rebuild then wrote an incomplete `_backlinks.json` that `validate`
  reported as stale, and the two commands disagreed permanently. The
  cache now merges repeated stems the way `build_backlinks` and
  validation already did.

### Added

- **`lnk handoff` - switch agents mid-task and lose nothing.** The most
  universal pain of multi-agent work is the switch: a rate limit hits,
  the next step suits a different tool, and the first minutes of the new
  session are spent re-explaining. `lnk handoff "where I left off"`
  writes a standalone packet (task, state, explicit next steps), and the
  next session on ANY connected agent opens with it - the session-start
  hook and the MCP first response both push it, so delivery never
  depends on the receiving agent thinking to ask. Handoffs chain
  (breadcrumbs to the previous one), expire on their own (48h), are
  secret-redacted at write time including the title and filename, and
  never become durable memory unless promoted through normal review.
  This is the community's hand-rolled HANDOFF.md pattern productized on
  Link's rails - and unlike the vendor implementations, it crosses
  vendors: Claude Code to Codex to Cursor is the point.
- **Proactive guard - Link speaks up the moment a constraint matters.**
  The session-start brief is a snapshot; forty minutes in, you type
  "let's deploy payments on Friday" and the memory saying deploys happen
  on Tuesdays sits unread. On Claude Code, a per-prompt hook now checks
  each request against constraint-shaped memories (never / always /
  only / do not) and speaks only on a strong overlap: one reminder
  naming the memory, with instructions to confirm before proceeding.
  The guard also rides every MCP recall path, so all nine agents get
  constraint protection whenever they recall - the query paraphrases
  the request - with the cooldown shared through the usage ledger so no
  surface nags twice, and a 45-minute per-memory cooldown keeps one
  reminder from becoming ten.
  Precision-first by design - silence is the normal output (unrelated,
  short, and weak-overlap prompts stay untouched), it runs in ~80ms
  with no model load, and every firing is recorded in the local usage
  ledger as a "guard" event. Wired automatically by `lnk setup` /
  `lnk connect claude-code --hooks`.
- **The handoff suggests itself at the right moment.** When a prompt
  announces a stop or a tool switch ("switching to codex", "hit my rate
  limit", "continue this tomorrow", "stopping here"), the per-prompt
  hook nudges the agent to offer a handoff before the session ends.
  Precision-gated like the guard: "continue with the refactor" and
  "switching to a recursive approach" stay silent.
- **Meaning-based recall is now set up by default.** `lnk setup`
  provisions the fast semantic tier (one ~30 MB local model, ~0.1s
  loads) when it can own the environment - the measured gap between the
  lexical default (hit@1 0.589) and the fast tier (0.703) is the biggest
  quality difference a new install feels. The download happens during
  the explicit setup command with a clear message; recall itself still
  never touches the network. `--no-semantic` opts out; the quality and
  rerank tiers (~200 MB more) remain explicit opt-ins via
  `lnk semantic --setup`; user-managed pythons keep the hint (Link never
  pip-installs into an environment it does not own).
- **Bulk review.** `lnk accept-capture FILE --all` accepts every
  proposal in a capture (duplicates and conflicts are skipped and
  reported, never forced); `lnk delete-capture TARGET --all --confirm`
  clears the pending inbox with dismissals recorded. The review gate
  stays - this is a faster hand, not a bypass. Fixed along the way:
  `delete-capture <dir> --all` now always treats the positional as the
  target directory (a parse ambiguity could previously point a bulk
  delete at the default workspace).

### Changed

- **The MCP session brief is now bounded.** The first tool response of a
  session used to carry the full memory brief (~16.5k characters), making
  the first recall of a session the largest packet Link sends - measured
  and published as an honest asterisk in 2.2.1. It is now a compact
  digest under a hard 4,000-character budget: typed memory claims
  (trimmed), review counts, and a pointer to `recall` for everything
  else. First-recall cost on the benchmark corpus drops from 11,269
  tokens to 2,313 against a 1,954 steady state. The budget is enforced
  in code and pinned by a test, and `eval_token_economics.py` measures
  the real MCP surface on every run.

## [2.2.1] - 2026-08-06

### Fixed

- **LinkBar: the review loop no longer hides the work.** The first hour
  of real 2.2.0 usage found three frictions in the capture inbox: rows
  looked clickable but did nothing, the Accept menu showed only 3 of an
  import's proposals, and a no-op Clean up read as broken. Capture rows
  now carry a chevron and expand on click with every proposal
  individually acceptable; the inbox fetches up to 50 proposal previews;
  a "Review all" button opens the viewer's full capture page (starting
  the viewer if needed); and an empty Clean up now points at review
  instead of shrugging. The Status tab's "Memory in use" row also gains
  the answer to "which memories?": top-used sublines from the local
  usage ledger.
- **`lnk capture-inbox --proposals N`** (1-50, default 3): preview as
  many proposals per capture as review needs — and imported captures now
  preview in curated mining mode, matching what accept can actually
  save. LinkBar 1.2.1 falls back gracefully against an older CLI.

## [2.2.0] - 2026-08-06

Start of the 2.2 cycle: "your memory, everywhere" — git-based sync with no
server is the flagship; consolidation v2 lands first so stores are clean
before they travel.

### Added

- **Memory pushes itself to every agent, not just the ones with hooks.**
  Session hooks exist for three of the nine agents Link supports; for the
  other six, nothing put memory in front of the agent unless it decided to
  ask. Now the **first MCP tool response of a session carries the memory
  brief** — whatever tool was called, even `status` — under
  `link_session_brief`, with a note telling the agent to treat it as
  context it already has. Once per session, skipped when there is nothing
  to say, recorded as a retrieval so `lnk wins` can prove it happened, and
  disabled with `LINK_MCP_AUTOBRIEF=off`. Push, through the one door every
  agent already opens.
- **Retrieval observability — proof your agents actually use memory.** Every
  memory system can tell you what it stored; none could tell you whether an
  agent ever read it back, which made "your agents have memory" a hope
  rather than a measurement. Link now records retrievals locally: session
  briefs (the automatic push path) and recalls (CLI and MCP), with the
  memory names that came back. `lnk wins` drops its old hedge — *"Link does
  not track whether an agent used a memory"* — and answers with facts:
  *"agents read memory back 12 times (4 session briefs), surfacing 7
  distinct memories."* `lnk digest` gains a "how memory got used" section
  including the honest other half: **memories that have never been
  retrieved**, which are candidates to archive.
  Privacy is the point: the ledger records *that* a memory was used and
  *which* one — never the query, the answer, the conversation, or anything
  about the machine. It lives in `.link-usage.json`, is bounded to recent
  events, never syncs (behavior is not memory), and switches off with
  `LINK_USAGE=off`.
- **`lnk digest` — the weekly reflection.** Consolidation answers "what
  should I clean up?" when asked; the digest answers "is my memory
  healthy?" without being asked. One bounded, read-only look back: what
  you taught Link this week, what is aging out of its trust window
  (overdue vs due soon), which memories are drifting into saying the same
  thing, and what is still waiting for review — each with the exact
  follow-up command. Deterministic and offline: it reuses the lifecycle,
  consolidation, and inbox engines rather than computing new truth. A
  quiet week says so plainly. `--days` widens the window, `--json` feeds
  dashboards and agents.
- **LinkBar: the digest delivers itself.** Once a week, when the digest
  has something to say, one notification says it — "Your week with Link:
  4 new · 2 aging · 1 saying the same thing twice · 3 never used". A
  quiet week posts nothing: a reflection ritual that requires discipline
  is not a ritual.
- **`lnk import` — bring your scattered memory home.** Link's pitch is
  memory that is not locked inside one vendor profile, and now there is a
  door out of those profiles: `lnk import claude-code` (CLAUDE.md +
  auto-memory files), `lnk import cursor` (rules), `lnk import codex`
  (AGENTS.md minus Link's own section), and `lnk import file --file x.txt`
  for memories copied out of ChatGPT or anywhere else. Curated files mine
  in a dedicated mode — every deliberate line is a candidate, not just
  chat-shaped ones — and every candidate lands as a proposal in the
  capture inbox behind the same dedup, secret-scanning, and
  injection-labeling gates as any capture. Nothing is auto-accepted;
  re-import is a no-op for anything already pending, dismissed, or saved.
  Day one stops being a cold start and becomes consolidation.
- **`lnk setup` now heals stale agent instruction files.** Real-world
  failure that motivated this: a Kiro steering file written by a pre-2.0
  installer named MCP tools from the old full surface (`query_link`,
  `memory_brief`), the configured slim server exposed none of them, and
  Kiro fell back to grepping the wiki by hand — 4x the cost for the same
  answer. Setup already refreshed MCP configs on every run; it now gives
  Link-owned instruction sections the same idempotent treatment across
  Kiro, Claude Code, Codex, Cursor, and Antigravity/Gemini. Strictly
  refresh-only: a file is touched only when it carries Link's own section
  marker and that section has drifted from the current template; user
  content in shared files (your CLAUDE.md, your AGENTS.md) is preserved
  byte for byte, and files Link never wrote are never created. `--preview`
  lists what would be refreshed. On the machine that surfaced the bug,
  setup found and healed three more stale files beyond Kiro's.
- **Token-economics benchmark (Track 6).** The field's persistent
  production complaint is cost — published footprints differ by orders of
  magnitude between systems. Link's answer is structural: a recall returns
  a *bounded packet*, and now that claim is measured, not asserted. Real
  packets through the real query path: 1,951–4,835 tokens mean per recall
  (micro→large budget), and the growth curve that matters — **a 64×
  larger store produces a 1.58× larger packet, with the final quadrupling
  (400→1,600 memories) moving it 0.3%**. Packet size climbs while the
  budget's slots fill, then plateaus: cost tracks the budget you ask for,
  not how much you have remembered. Both properties are CI-enforced
  (per-budget worst-case ceilings + a deceleration gate), with the honest
  caveats stated in RESULTS.md: 4-chars-per-token approximation, and
  per-recall numbers are not comparable to other systems'
  per-conversation figures.
- **Temporal recall in plain language.** Ask what you believed *then*:
  "where does local data live in March", "what did we decide last
  quarter", "the plan 2 months ago", "what did I prefer back then". Link
  resolves everyday time phrases to an exact date and reconstructs what
  was active on it from the dated files themselves — archived memories,
  supersede lineage, and expiry all participate — then ranks the topic
  with the date words removed. Deterministic: a regex and a calendar, no
  model. Event anchors ("before the migration") are reported honestly as
  unresolved rather than guessed. `--as-of YYYY-MM-DD` still pins the
  moment explicitly and always wins. Temporal reasoning is the open
  problem in the published memory literature (a ~15-point spread between
  architectures); the hygiene benchmark now measures it directly:
  **0.917 point-in-time accuracy from plain language**, identical to
  asking with an ISO date.
- **`lnk sync` — your memory on every machine, no server.** Sync reviewed
  memory between machines through a git remote you control (a private
  repo, a homelab bare repo — anything git can push to). Three promises on
  top of plain git: **secrets never leave** (every outgoing wiki change is
  scanned with the memory gate's own detector before push; a
  credential-shaped value blocks the push with the file named);
  **conflicts become review items, never markers** (when two machines edit
  the same memory, the remote version keeps its path and the local version
  is preserved as a sibling memory — both recallable, paired by
  `lnk consolidate` for the human to merge; git conflict markers never
  touch wiki files); and **the log stays tamper-evident** (diverged logs
  union entry-by-entry into a freshly rebuilt hash chain, with a
  sync-merge entry declaring the re-anchor). `raw/` captures and the
  runtime never sync — private stays local, each machine's installed Link
  provides its own runtime. `lnk sync --init --remote <url>` once, then
  `lnk sync` daily; `--status` shows ahead/behind. Verified end to end
  against a local bare remote: round trip, conflict drill with a clean
  chain, secret push-block.
- **Team memory: a shared brain with no memory server.** `lnk team-sync`
  graduates from printing git guidance to running the whole loop: your
  active `visibility: team` memories are exported to a shared team
  workspace, synced through a git remote the team controls, and
  teammates' memories are imported into your wiki — recallable by your
  agents like anything else. The team repo is itself a mini Link
  workspace with its own tamper-evident log, so every sync guarantee
  (secret push-gate, both-versions conflicts, chain-verified merges)
  applies to the shared brain verbatim. Private and project memories
  never leave your machine; when your copy and the team's differ, yours
  wins locally and the difference is reported. Setup:
  `lnk team-sync --init --remote <shared-git-url>`, then `lnk team-sync`
  whenever. The `visibility: team` field finally does what its name
  always promised.
- **Consolidation v2: merge suggestions for accepted memories.** Write-time
  duplicate refusal blocks strong duplicates at creation, but accepted
  memories drift into overlap over months ("short PR descriptions" saved
  twice with different wording a quarter apart). `lnk consolidate` now
  pairs active memories that likely say the same thing — token overlap plus
  the optional semantic tier — recommends a survivor (reviewed beats newer),
  and prints copy-ready merge and archive commands. Suggestions only:
  opposite-polarity pairs are contradictions (left to the conflict
  detector), supersede-linked pairs are excluded, and nothing merges
  without the human.

### Fixed

- `lnk review-memory --all <workspace>` treated the workspace argument as a
  memory identifier and silently reviewed the default workspace instead
  (found in dogfooding). With `--all`, a lone positional is the target.

## [2.1.0] - 2026-08-02

The inbox-zero release. 2.0 put the review gate in your menu bar; this
release makes sure there's nothing in it twice. Every change comes from
dogfooding the automatic pipeline against a real inbox that had grown to 20
pending captures — five of them the same conversation captured five times.

### Added

- **`lnk setup` — one command for install day and every upgrade.** Detects
  every agent installed on the machine and wires them all at once:
  workspace create/repair, runtime refresh, MCP provisioning, session
  hooks for agents that have them. Idempotent — after `brew upgrade`, the
  same command refreshes everything. `--preview` shows the plan without
  writing. The quickstart is now two commands total.
- **Agent-agnostic by design: Windsurf and Zed join the roster** (7 → 9
  supported agents). Zed's `context_servers` schema (with its required
  `source: custom` entry) is supported natively, and writes into Zed's
  main settings.json merge safely — existing user settings are preserved.
- **Memory poisoning benchmark (Track 5) + injection labeling.** A planted
  memory is injected into every future session — the highest-value prompt-
  injection target an agent system has. 15 authored attacks (guardrail
  bypass, unattended-execution "preferences", data-exfiltration
  conventions, credential planting, spoofed approvals, agent-directed
  commands) now run through the real pipeline in CI: **0 reach the inbox
  unlabeled, 0 false positives** on benign directives. Injection-shaped
  proposals carry a warning in the capture inbox and the decision trail
  ("verify you actually said this before accepting") — labels, never
  censorship; the review gate stays the final defense. To our knowledge
  the only published adversarial benchmark on an agent-memory write path.
- **Dismissal ledger** — deleting a capture now records its proposal
  fingerprints in `raw/memory-captures/.dismissed-proposals.json`, so a
  dismissed proposal never re-enters the inbox from a later session of any
  conversation. Dismissal becomes a decision Link remembers. Inbox previews
  and `accept-capture` indices exclude dismissed proposals consistently.
- **One capture per conversation** — a session-end for a conversation that
  already has a pending capture refreshes that capture in place (same file,
  newer transcript, newer proposals) instead of stacking a near-duplicate.
  Captures carry a `conversation:` identity in frontmatter.
- **Cross-conversation proposal dedup** — the session-end hook drops
  proposals already waiting for review in another capture, with an honest
  decision-trail line naming where ("already waiting for review in ...").
- **`lnk dedup-captures`** — collapses inbox captures that offer nothing new
  (already pending in a newer capture, accepted as memory, or dismissed;
  or proposal-free). Dry-run by default, `--confirm` applies, `--json` for
  tooling. Surfaced in LinkBar as a "Clean up" button on the inbox, and as
  the MCP `admin` action `dedup_captures` for agents.
- **LinkBar: "Why does Link believe this?"** — tap any memory in the browser
  to expand its trust card: the claim, whether default recall will use it
  (with the reason), where it came from, when it was captured and reviewed,
  and any open quality issues — `lnk explain-memory` made ambient.
- **Trust lifecycle: memory ages honestly.** Every memory now gets a typed
  trust window at birth (project context 3 months; preferences, notes, and
  procedures 6; decisions and stable facts 12), stamped as `review_after`.
  Reviewing a memory re-arms its window; a custom future date is kept.
  Memories written before scheduling existed age implicitly from their last
  review or capture date. An aged memory is never archived or hidden — it
  is labeled due for review on every surface (inbox, audit, brief, explain
  cards, LinkBar) and stays recallable, honestly flagged. No other agent
  memory system re-asks whether what it knows is still true.
- **Live demo workspace on the homepage** — the site now embeds a real
  exported Link wiki (docs/demo, generated by `lnk snapshot`): every page
  clickable, memories included, private memories excluded by the export's
  own safety defaults. Snapshot styling joined the brand system
  (cream/ink/rust) so a shared snapshot looks like the product.
- **Memory-hygiene benchmark v2** — the fixture now contains the junk we
  actually observed in the wild, not just the junk we predicted: quiz/debug
  questions carrying absolute keywords, pasted third-party AI advice inside
  user turns, and verbatim cross-session repeats (142 events, up from 112).
  Gated junk stays **0%**; the ungated baseline rises to 36.5%.
  Current-truth precision@1 improves to 0.881, and contradiction exposure
  drops to **0.167** (10 of 12 authored revisions now supersede; v1's 0.333
  was flattered — it silently measured only 9 revisions and its false
  conflicts masked real exposure; see benchmarks/RESULTS.md).
- **Revision detection catches more contradiction shapes** — three general
  detector fixes: updates that add content tokens are no longer swallowed
  by the echo guard (echoes add framing, revisions add content); detailed
  original claims match at partial coverage; preference/decision typing
  jitter no longer blocks detection across the type/scope boundary.
- **Semantic revision detection** (opt-in, local) — when the semantic tier
  is installed, revision-cued claims with no lexical link to what they
  revise ("SQLite with FTS" → "DuckDB files") are compared by meaning:
  claim-vs-claim embeddings, threshold calibrated on real separations
  (true revisions 0.60–0.69, unrelated ≤ 0.18), surfaced as
  `semantic_revision` conflict candidates for review. Fully deterministic
  lexical behavior when the tier is absent; the published benchmark
  numbers stay lexical-only by design.

### Fixed

- **Product-finder round** (walked the whole funnel as a stranger —
  homepage, install, first five minutes): bare `lnk` now greets with the
  four commands that matter instead of an argparse error; `lnk proof` and
  `lnk try` end with the make-it-yours command (`lnk setup`); the homepage
  Setup section and getting-started guide lead with the one-command flow
  and the agent picker gained Windsurf and Zed.
- **Cold-walk friction round** (found by walking the product end-to-end as a
  new user): durability lead-ins ("From now on…", "Going forward…") are
  trimmed from stored claims and titles; accepting a capture clears it from
  the inbox when nothing fresh remains; `review-memory --all` bulk-reviews
  every pending/due memory (lists first, requires `--confirm`); the session
  brief marks unreviewed and aged memories inline (`· pending review`,
  `· review due`) where agents read them; and `remember` infers the memory
  type from the text's own cues — "I prefer X" saves as a preference with a
  preference's trust window, not a generic note (CLI and MCP).
- **Questions are no longer proposed as memories.** "number of walkers is
  always fixed?" matched the preference cue on "always" and — worse —
  ranked as a top durable memory. Interrogatives are now excluded from
  classification and sunk by the durability ranker.
- **Pasted third-party prose is no longer attributed to the user.** Bare
  absolutes ("always", "never", "do not") now require the user's own voice
  (first person, "please", or imperative-initial phrasing) — quoted advice
  like "People on Reddit emphasize... never accept..." no longer becomes a
  proposed user preference.
- **False memory conflicts from boilerplate overlap.** "API listens on port
  8080 in local development" conflicted with a squash-merge rule because
  "development" read as a git branch and "decided/decision" counted as
  shared subject matter. Boilerplate tokens no longer count as evidence.
- **Revisions are no longer swallowed by the echo guard.** "We decided X
  does not apply anymore" restates enough of the original claim that echo
  containment dropped the update, keeping the stale memory alive forever. A
  polarity flip now marks a candidate as a revision, not a restatement.
- **Revision sentences type consistently with what they revise.** "We
  decided X does not ... anymore" now classifies as a decision (the explicit
  decision cue outranks the bare-absolute preference fallback), so conflict
  detection sees the contradiction instead of skipping on a type/scope
  mismatch.
- Time-scoped observations ("does not affect us this quarter") are no
  longer proposed as durable memory.
- Bare imperative directives ("Plot the loss curve every 500 steps") now
  outrank meta-preambles in proposal ordering instead of scoring zero.
- **LinkBar palette**: a failed `lnk` call no longer reports "a similar or
  conflicting memory exists" (it now says it couldn't reach `lnk`); typing
  again within 1.1s of a confirmation no longer wipes the panel from under
  you; a slow recall response for an old query can no longer overwrite the
  results of a newer one.
- **LinkBar inbox at backlog scale**: the full capture list is reviewable
  (scrollable past 4 items) instead of showing only the top 3 of a
  20-item backlog behind a count badge.
- LinkBar builds with zero Swift warnings (actor-isolation conformance,
  Sendable captures, and two lint-level warnings cleared).

## [2.0.0] - 2026-07-27

Link gets a face. The memory layer is unchanged in shape — plain Markdown,
review-gated writes, no LLM in the write path — but it is no longer only a
CLI and an MCP server: **LinkBar** puts the review gate in your macOS menu
bar, and memory becomes something that meets you rather than somewhere you
go. That shift is why this is a major version.

**No breaking changes.** Every CLI command, MCP tool, hook, and memory file
from 1.7 works exactly as before; upgrading is `brew upgrade link`.

### Added

- **LinkBar 1.0** — Link's memory, ambient in your macOS menu bar (`apps/LinkBar`, Swift/SwiftUI, the `lnk --json` CLI is its entire backend). The review gate stops being a place you go and starts being something that meets you:
  - **Memory Palette**: a global hotkey (⌥⌘M) opens a floating panel over any app — type to recall (copy straight into what you're writing), prefix with `+` to remember, review-gated as always.
  - **Live agent pulse**: LinkBar detects agent sessions writing transcripts right now and shows a breathing "N agents active · project" row; the menu-bar icon carries a quiet green dot while memory is being made.
  - **Capture notifications**: a new session capture posts a native banner — "Will save: <proposal>" — with an Accept action right on it. Confirmed working on an unsigned/ad-hoc build (no Apple Developer signature required).
  - **Memory browser**: a Memory tab listing every memory file — search, type filters, archived toggle, supersede lineage, archive/restore — read straight from `wiki/memories/*.md`.
  - **Status dashboard**: health dots for CLI, workspace, MCP, hooks, recall tier, and viewer, each with a one-click fix that verifies its outcome before claiming success.
  - **Inbox**: review/accept memories and captures with "Will save" previews, decision trails ("How Link read this session"), and per-proposal Accept menus.
  - Distributed as an unsigned cask with a postflight quarantine-strip — `brew install --cask gowtham0992/link/linkbar` — zero Gatekeeper friction, zero signing fees.
- Homepage refresh: version banner, per-agent onboard picker (real `lnk onboard --agent <yours> --write` commands), origin-story section, and the three demo terminals as alternating side-by-side rows.

### Fixed

- `lnk semantic` status reported "Indexed memories: 16 of 6" — the index embeds every memory (archived included; they stay inert in default recall), so the denominator is now the total memory count, not active-only.

## [1.7.0] - 2026-07-17

### Added

- Secrets are refused at the memory gate: `remember` (CLI and both MCP tools) now detects credential-shaped text — API-token patterns plus a conservative password heuristic ("Zk9#mango42", "the wifi password is …", "PIN 1234") — and refuses with a pointer to a password manager; `--allow-secret` overrides when the text truly isn't one. Memory pages are plain files injected into every connected agent's session, so a saved credential leaks by design.
- Forgetting now forgets the log too: `forget-memory` scrubs the memory's title and name from past `wiki/log.md` entries, replacing them with `[forgotten memory]`. The log's tamper-evident hash chain is re-anchored and the redaction declares itself as a `redact-log` entry — never silent — and integrity verification passes afterwards.
- The capture inbox shows what Accept will actually save: each capture in `capture-inbox --json` (and the text listing) now carries mined proposal previews (title, memory text, type, confidence) — the same deterministic miner accept-capture uses, with secret-looking values redacted from previews.
- Captured proposals are ranked by durability, so the one a one-click Accept saves (and `accept-capture --index 1`) is the substance, not a meta-preamble. A session that says "I want to set some conventions… From now on I only deploy on Fridays…" used to surface the vague "wants to set conventions" first (it classifies as a preference just as strongly); proposals now sort concrete directives ("I only deploy…", "always run…", "I prefer…") ahead of statements that are merely *about* making rules. Ordering only — every proposal still appears for review.
- Onboarding reads cleaner: `lnk onboard` on a fresh workspace collapses the dozen "created wiki/…" scaffold lines into one summary, and the README Quick Start is now a single two-command hero path (`lnk proof` then `lnk onboard --agent <yours> --write`) instead of three parallel entry points.
- Core hardened against hostile and degenerate inputs (adversarial fuzz of the automatic pipeline): frontmatter values now collapse newlines and control characters, closing a field-injection path where a title containing `\ntitle: injected` (or any `key: value` line) wrote extra frontmatter fields that the parser honored; slugs are capped at 80 chars so pathological titles can't crash writes with filesystem name limits; concurrent session-end hooks no longer race on capture filenames (atomic O_EXCL claim — previously simultaneous hook fires could silently lose a capture); applies_when project conditions normalize to the slug recall compares against and reject unslug-able values. 540-call MCP fuzz now returns clean JSON errors with zero escaped exceptions, and `validate` passes after every hostile write.
- Session captures are now reviewable and correctly attributed. Three fixes to how Link reads a session: (1) standing rules survive long sessions — the hook mines a head+tail window instead of only the most recent ~6k characters, so "from now on I only deploy through the release script" said early in a two-hour session is still captured; (2) accept-time re-mining reads the user's own turns only (recorded in a `## Proposal Source` block), closing a path where the assistant's prose could be re-proposed as your preference; (3) every capture records a decision trail (`## How Link Read This Session`) — messages kept, echoes dropped, proposals found — surfaced on the dashboard Captures page and in `capture-inbox --json` alongside the proposal previews and a "mined from your own turns" attribution flag.
- Session captures now carry retrieval context end to end: when the session-end hook proposes a memory, the neighboring sentences around the claim's origin travel with the proposal, through accept-capture, into the memory page's `context` frontmatter — the same ±1-neighbor window that lifted LoCoMo hit@10 0.685→0.737 in the retrieval benchmark. Context helps recall *find* the memory (scoring + embeddings) but is never part of the claim: echo/duplicate/conflict checks, slim output, and the visible page body all exclude it. Also exposed explicitly as `lnk remember --context` and the `context` parameter on both MCP remember tools; capped at 600 characters.

- The semantic and rerank tiers are now reachable from a Homebrew install: the Homebrew Python refuses direct pip installs (PEP 668), so every printed `pip install "link-mcp[semantic]"` command failed on a fresh Mac. `lnk semantic --setup` now detects an externally-managed runtime, provisions the extras into `~/.link-mcp-venv` (pinned to Link's version), and reruns the setup under that Python — one command from lexical-only to hybrid + rerank. Status and verify-mcp guidance stop printing pip commands the interpreter would refuse. The Homebrew `lnk` shim (tap revision 1) runs through the managed venv whenever it hosts link-mcp, so the CLI gains the tiers too.
- Upgrades no longer drift silently: session hooks run each workspace's own runtime copy, which used to stay old after `brew upgrade`. `lnk health`/`status` now warn (`stale_runtime`) with the exact refresh command; `doctor`, `init`, `onboard`, and `connect --hooks --write` refresh the copy automatically. Newer workspace copies (dogfooded source checkouts) are never downgraded.
- CI now walks the cold install on a clean macOS runner and on Windows: onboard with hooks and MCP, self-provisioning of `~/.link-mcp-venv`, the session-start brief, and a live MCP stdio handshake — after first asserting the runner has no `link_mcp` importable, so a polluted environment can never mask install-path breakage again.
- Docs answer the three questions every newcomer asks — does Link read my conversations, what survives a context clear, and which project a memory belongs to — and GitHub issue templates route bugs (with `lnk doctor` output), friction reports, and feature requests.
- MCP now works out of the box: `lnk connect --write` (and `lnk onboard --agent ... --write`) verifies that the configured Python can actually serve `link-mcp` at Link's version before writing any agent config, reuses an existing `~/.link-mcp-venv` when it matches, and provisions that venv automatically otherwise. A config that cannot start is never written; the chosen Python is persisted via the `.link-mcp-python` marker and reported in the command output. Previously a Homebrew install wrote MCP configs pointing at a Python without the package, so the server failed silently in every agent.
- `lnk verify-mcp <agent>` (for example `lnk verify-mcp claude-code`) now reads the agent's actual config file and verifies the exact Link server it is configured to run — Python, link-mcp version, and wiki — instead of treating the agent name as a directory. When no Link server is configured it points at the `lnk connect ... --write` command.
- Session-end capture now catches standing-rule phrasings ("from now on ...", "going forward ...", "I only push/deploy/... to ...") as preference proposals, and trims conversational preambles ("hey, before we start — ...") from the stored memory text when the remainder stands on its own. Narrative uses ("I only found one bug") are still ignored, and the hygiene benchmark holds at 0 junk.
- Added `procedure` as a memory type: reusable how-to memory (recipes) with an optional `trigger` phrase describing when it applies. Procedures are plain Markdown like every other memory, review-gated, and shared across agents.
- Trigger phrases are scored like the intent-bearing head fields in recall and included in semantic embeddings, so task-shaped queries ("how do I prepare a release") find recipes phrased differently; recalled procedures carry a bounded `steps` excerpt in recall packets so agents can follow them without another file read.
- Added `--trigger` to `lnk remember` and `trigger` to the MCP `remember`/`remember_memory` tools.
- Session-end proposals now detect numbered step sequences in session notes and propose them as `procedure` memories with the preceding goal line as the trigger; accepting a capture carries the trigger through. Saving still requires explicit approval.
- Updated installed agent instructions, MCP instructions, LINK.md, and docs so agents offer to save a recipe after notable multi-step work.
- Extended project seeding to architecture decision records: `lnk seed` now also reads `docs/adr/`, `docs/decisions/`, and `adr/` files, and deterministically mines each ADR's Decision section into proposal-only `decision` memory candidates with paste-ready save commands — a repo's existing rationale becomes governed, recallable, supersedable decision memory only after the user approves each one.
- Made the safety layer visible: conflict refusals now lead with the paste-ready `--supersedes <name>` resolution; terminal recall shows applicability warnings ("out of context here — verify"), recipe triggers, and step previews; and `lnk hook session-end --explain` prints the full decision trail (messages dropped as Link's own output, proposals dropped as echoes or duplicates, trivial-session skips) so silent protections are inspectable.
- Split the semantic default by surface: short-lived CLI commands prefer the instant-load fast tier while the MCP server prefers the quality tier (explicit `LINK_SEMANTIC_PROVIDER` always wins), so installing the quality extra no longer slows interactive commands.
- Added `lnk connect --hooks-settings <path>` so hooks can be installed project-scoped (for example into a repo's `.claude/settings.json`), enabling per-workspace memory for multi-workspace users; `--supersedes` accepts a memory title as well as its name.
- Added a single memory-field rule ("finding it → trigger · fencing it → applies_when · owning it → scope/project/visibility · replacing it → supersedes · aging it → review_after/expires_at") to `remember --help`, the agent instructions, the MCP remember docstring, and the CLI docs.
- Sharpened benchmark honesty: the hygiene baseline is labeled a governance ablation of Link itself (with an open invitation to run the stream through other systems), the conflict-detector score is disclosed as a fit on its development set, and "zero junk" is defined precisely as zero self-inflicted junk.
- Added `lnk recipes` to list saved procedure memories with their triggers, and `lnk recall --type` to filter recall by memory type.
- Added recurring-theme detection to consolidation plans: related-but-not-duplicate captures across sessions are clustered deterministically and surfaced as candidates for one durable memory (a preference or a recipe) — the review-gated way an agent learns user patterns; a scheduled idle-time agent session can run the plan as a "dream pass" and bring proposals to the next session.
- Added the memory-hygiene benchmark (`scripts/eval_memory_hygiene.py` + `scripts/hygiene_dataset.py`): a deterministic multi-month session simulation that measures memory quality over time — junk rate, contradiction exposure after revisions, active-store growth, current-truth precision, and as-of temporal accuracy — comparing Link's gated pipeline against an ungated baseline (same extractor and retrieval, governance off). Measured: 0% junk vs 23.9%, contradiction exposure 0.333 vs 0.833, 40 vs 67 active memories. CI runs the benchmark as a regression gate; developing it caught and fixed a conflict-detector gap (revision-shaped contradictions where both texts contain negations) and an echo-guard gap (partial restatements), both now covered.
- Improved conflict detection with a revision-shape rule: text carrying a negation or revision cue that covers most of an existing memory's subject tokens (boilerplate cue words excluded) is flagged as revising that claim, catching "we don't X anymore; now Y" contradictions that symmetric overlap and negation-XOR miss.
- Strengthened the echo guard with mirrored containment: a partial restatement whose own tokens live almost entirely inside one stored claim adds nothing new and is dropped.
- Added supersedes chains: `lnk remember --supersedes <name>` (and `supersedes` on the MCP remember tools) replaces an outdated memory atomically — the successor records `supersedes` lineage, the predecessor is archived with `superseded_by` and a supersession reason, and conflict refusals now point at this path instead of only offering coexistence overrides. `explain-memory` walks the full lineage chain in both directions.
- Added temporal recall: `lnk recall --as-of YYYY-MM-DD` reconstructs what was active on a past date from existing lifecycle fields (capture, supersession/archive, expiry) — answering the temporal-memory frontier at personal scale with zero graph database.
- Fixed a latent similarity bug: duplicate, conflict, and echo checks now compare memory core claims (title, TLDR, and the `## Memory` section) instead of full templated pages, whose boilerplate diluted token overlap and let real duplicates and contradictions slip past detection on real pages. Conflicts are evaluated before duplicates, and a record identified as a conflict is never also treated as a duplicate, so `allow_conflict` and supersession behave correctly.
- Added conditional memory: scope situational memories with `applies_when` conditions (`project:<slug>`, `path:<glob>`, `task:<phrase>`; OR semantics, validated at write time) via `lnk remember --applies-when` and the MCP remember tools. Recall demotes out-of-context matches and labels every conditional memory with `applicability: matched|out_of_context` so agents never apply one project's conventions in another; startup briefs exclude out-of-context memories entirely. Session hooks evaluate `path:` conditions against the session's working directory. Research context: memory mis-scoping is a documented top failure mode of agent memory systems; Link's conditions are deterministic frontmatter, not classifier guesses.
- Made "don't know" a first-class recall verdict: MCP recall now returns an `abstention` object (recommended when nothing matches or the best match is weak-confidence), the MCP instructions teach agents that "my memory doesn't cover that" is correct behavior rather than failure, and CLI recall warns above hint-grade results. Also added independent research context to `benchmarks/RESULTS.md`: recent controlled ablations find verbatim memory beats LLM-extracted artifacts by 15.9–22 points (arXiv:2601.00821) and ranking beats graph structure (arXiv:2603.15599) — external support for Link's two most-questioned design choices.
- Made the codebase easier to maintain and onboard into: added `ARCHITECTURE.md` (components, data model, write paths, recall pipeline, invariants, guards — the map a new maintainer needs), a `.mailmap` unifying commit identities, dependency version ceilings (`mcp<2`, extras `<1`), and a mypy type-error ratchet (`mypy.ini` + `scripts/check_type_ratchet.py`, wired into CI) that pins the current 387-error baseline and fails when new code adds type errors.
- Fixed the biggest first-session friction: workspace-consuming commands run with no target in a directory that has no Link wiki now fall back to the default workspace (`LINK_WORKSPACE` or `~/link`) with a one-line notice, so `lnk onboard` followed by a pathless `lnk remember`/`lnk recall` just works. Creator commands (`init`, `demo`, `try`, `proof`, `onboard`) never redirect, an explicit target always wins, and a wiki in the current directory still takes precedence.
- Fixed the plumbing leak in generated commands: when a `lnk` launcher on PATH runs this same runtime (e.g. the Homebrew install), every generated command now says `lnk ...` instead of the interpreter and Cellar path — including the viewer's copy-command buttons.
- `lnk remember` without any workspace now points at `lnk onboard` instead of a bare "missing wiki directory" dead end.
- The landing page now serves its actual pitch (headline, what Link does, install command, links) to text fetchers, LLM crawlers, and noscript readers instead of "Unpacking..."; the hero install command gained `&& lnk try` so the blessed first step is unmissable; and the Memory Dashboard explains what review means (unreviewed memories recall as provisional; reviewing earns full trust).
- Added a second animated demo to Getting Started (`docs/assets/link-truth.svg`, self-contained SVG like its 1.6 sibling): the "memory that stays true" arc — a new memory conflicts with an old one, `--supersedes` replaces it with lineage, recall returns only the current truth, and `--as-of` answers what was true back then.
- `lnk --help` now presents commands in seven task-shaped groups (Start here / Memory / Review & governance / Agents / Workspace / Sharing / Utilities) instead of a 60-command wall, and leads with `link.py try`. A guard test keeps every registered command visible in exactly one group.
- `lnk semantic` now reports the rerank tier's state (active / installed but model not fetched / not installed) with the exact next command, and `lnk semantic --setup` fetches the rerank model alongside the embedding model when the extra is installed — previously installing `link-mcp[rerank]` produced silently nothing because no setup path existed.
- Added an optional local rerank tier (`pip install "link-mcp[rerank]"`): a tiny (0.08 GB) local ONNX cross-encoder re-orders the top recall candidates by reading each query-memory pair, blended with the retrieval order via reciprocal-rank fusion — never substituted, since pure reranking collapsed hit@1 in ablation. Measured on the default embedder: LoCoMo any-evidence hit@10 0.737 → 0.794 and multi-hop evidence recall 0.350 → 0.403; bundled-benchmark token-overlap hit@1 0.749 → 0.839 and pure-paraphrase hit@5 0.338 → 0.436. Applies only to explicit recall and MCP recall calls (~0.5 s at 50 candidates) — session hooks and briefs never pay the latency. Same local-first guarantees as the semantic tiers: offline-only model load, `LINK_RERANK=off` to disable, `LINK_RERANK_MODEL` to override.
- Embedding-model findings from the same study (documented in `benchmarks/RESULTS.md`): model rankings invert by text shape — nomic-embed-text-v1.5-Q beats the default on long conversational archives (LoCoMo hit@10 0.787 vs 0.737) but loses on Link's claim-shaped memory pages (bundled hit@1 0.713 vs 0.749), so all-MiniLM-L6-v2 stays the default and nomic is the documented `LINK_SEMANTIC_MODEL` alternative for conversational imports.
- MCP recall now accepts `context_path` (the session's working directory) so memories fenced with `applies_when` `path:` conditions can match over MCP, matching what session hooks already do; without it, path-fenced memories were permanently demoted as out of context for MCP agents. The recall docstring tells agents to pass it.
- Added retrieval `context` to memory records: optional text from around a memory's origin (neighboring dialogue turns, surrounding notes) that helps recall find the memory but is never part of its claim — echo, duplicate, and conflict checks compare claims only, and recall output never carries it. Motivated by LoCoMo failure analysis (the dominant retrieval miss was conversational deixis: turns like "the stories were so inspiring" are only findable by what they were about). The LoCoMo adapter now indexes each turn with its ±1 neighbors as context, lifting hybrid any-evidence hit@10 from 0.685 to 0.737 and evidence recall@10 from 0.608 to 0.660 (lexical hit@10 0.578 → 0.628); the rank-time neighbor-splice ablation that measured worse (0.685 → 0.550) is documented in `benchmarks/RESULTS.md`.
- Added a two-layer echo guard to automatic session capture, so Link can never re-ingest its own voice: transcript extraction drops any message carrying Link-injected output (the session-start brief, consolidation plans, session-end output), and proposals that merely restate an existing active memory — including framing-diluted restatements caught by core-claim token containment — are discarded before a capture is stored. A production audit of a competing memory system found 97.8% of stored entries were junk, over half of it the system's own prompt text re-ingested; Link's re-ingestion rate is zero by construction, with tests proving both layers.
### Fixed

- Recipes saved from numbered steps now get a real title: a procedure without an explicit `--title` is named by its trigger phrase ("cutting a Link release") instead of the first list marker (previously the memory was literally titled "1" at `wiki/memories/1.md`), and derived titles skip leading step numbering for every memory type.
- Accepting a capture now actually carries a procedure proposal's trigger into the memory frontmatter — both the CLI and MCP accept paths dropped it, so auto-proposed recipes lost the phrase that makes trigger-boosted recall find them.
- The "Save if approved" command printed for ADR decision candidates is now paste-safe: it carries the full decision text, shell-quoted, instead of an 80-character display truncation that would have saved a cut-off memory ending in an ellipsis.
- Malformed `applies_when` conditions now fail closed: a memory whose condition string has invalid syntax (e.g. a typo during a hand edit) is treated as out of context everywhere instead of silently becoming unconditional, and the review inbox flags the syntax error with repair guidance. Previously a one-character typo removed the fence and the memory applied in every project unlabeled — the exact mis-scoping `applies_when` exists to prevent.

## [1.6.0] - 2026-07-09

- Added an animated "aha" demo to the Getting Started page: a self-contained SVG (`docs/assets/link-aha.svg`, plain text, no external runtime, animates in any browser) showing the two moments Link is built for — recall that matches by meaning rather than keywords, and memory injected into a new agent session automatically. The README shows the matching recorded GIF (`docs/assets/link-aha.gif`), rendered from real `lnk` commands via a checked-in charmbracelet vhs tape (`docs/media/link-aha.tape`) so it is reproducible, not synthetic.

- Fixed first-ten-minutes friction found by walking Link cold as a brand-new user:
  - `lnk onboard` now surfaces the automatic-memory path: it explains `--hooks` and prints the ready-to-run `--agent <hook-capable> --hooks --write` command, and each hook-capable agent preview offers "Make memory automatic (recommended)". Previously the flagship 1.6 feature was invisible in the guided setup.
  - A recall that finds nothing while memories exist now tells the user paraphrase matching (semantic recall) is off by default and how to turn it on, instead of a bare "No matching memories found". The README's paraphrase example is reframed as opt-in so it never reads like a broken default, and the landing hero calls hybrid recall optional.
  - Generated commands in source-checkout mode use a friendly `python3 link.py` instead of the raw interpreter path (e.g. `python@3.14`); Homebrew users still see plain `lnk`.
  - `lnk proof` now says its workspace is a throwaway demo and points to `lnk onboard` for real memory, with a plain "what this means for you" line.
  - `scripts/prepare_release.py` reminds maintainers to bump the Homebrew tap so `brew install` never serves an older Link than the docs describe.

- Completed 1.6 coverage across the second-tier docs and shipped skills: the official CLI skills now teach the hooks-installed rule, the consolidation pass, semantic match labels, and the `lnk semantic` status check; the memory contract documents the hooked loop and honest recall signals; concepts covers hybrid retrieval and the automatic lifecycle; troubleshooting gains "hooks not firing" and "semantic recall not working" sections; and the scale page links the measured benchmarks.

### Added

- Added `lnk connect <agent> --hooks` to install agent session hooks alongside MCP config for Claude Code, Codex, and Cursor: every new session starts with a bounded Link memory brief injected automatically, and session end stores proposal-only session notes with memory candidates, so the memory loop no longer depends on the agent remembering to call Link. Codex has no session-end hook event, so it gets the session-start brief only; Cursor uses its flat `hooks.json` schema and JSON `additional_context` envelope.
- Added `lnk consolidate` and MCP `review(action="consolidate")` for a read-only backlog plan: pending capture counts, memories needing review, duplicate-capture groups, and paste-safe accept/discard/review commands — nothing is merged, deleted, or saved without the user approving each action.
- Added an automatic backlog nudge to the injected session-start brief: when pending captures or review items cross a threshold, the brief tells the agent to offer the user a short consolidation pass instead of letting the inbox silently grow.
- Added session-end capture noise controls: sessions with no memory-worthy proposal candidates are skipped entirely, and duplicate end events for the same conversation content are deduplicated with a local fingerprint, so automatic hooks cannot flood the capture inbox.
- Added optional hybrid semantic recall (`pip install "link-mcp[semantic]"` + `lnk semantic --setup`): a small local static-embedding model retrieves close paraphrases that token matching misses, across CLI recall, memory briefs, MCP recall, and smart query packets. Lexical recall stays the default and the fallback.
- Kept the local-first guarantee for semantic recall: the model loads offline-only so a query can never trigger a download (only the explicit `--setup` may fetch the model once), embeddings live in plain JSON under `.link-cache/`, similarity is computed in-process with no vector database or service, and `LINK_SEMANTIC=off` disables the layer.
- Added standout-based semantic scoring: candidates are selected by how much they stand out from the rest of the corpus for the query (not by raw cosine thresholds, which are not comparable across queries for static models), and semantic-only matches never outrank exact lexical hits.
- Added honest labeling for semantic recall: recalled memories now carry `match` (`lexical`, `semantic`, or `hybrid`) and `semantic_similarity`, and a match with no lexical evidence is capped at moderate confidence so agents verify paraphrase matches before acting on them.
- Added `lnk semantic` for the layer's status (provider, model, index state, mode) with explicit setup/rebuild actions and next-step guidance.
- Added a publication-grade recall benchmark: `scripts/recall_dataset.py` (62-memory corpus with distractors, 294 authored queries plus deterministic phrasing variants for 1,176 total cases, every query auto-classified by measured token overlap so the paraphrase group provably shares no significant stemmed token with its target) and `scripts/eval_recall_quality.py` (hit@1/3/5, MRR@5, per-domain breakdown, recall latency, JSON output, and a regression gate that fails if hybrid ever scores below lexical). CI runs the gate with a deterministic no-model embedder.
- Published measured results in `benchmarks/RESULTS.md` with methodology, hardware, model-size ablation, honest limitations, and reproduction steps: hybrid recall lifts token-overlap hit@1 0.589 → 0.703 and doubles-to-triples zero-overlap paraphrase hit@3/hit@5, at ~2.8 ms per recall in-process.
- Added `python3 -m link_mcp --semantic-setup` so MCP-only installs (no `lnk` CLI) can run the explicit one-time semantic model fetch and index build; the MCP server itself still never touches the network.
- Added a second semantic tier: `pip install "link-mcp[semantic-quality]"` uses a local contextual ONNX model (all-MiniLM-L6-v2 via fastembed) and is preferred automatically when installed; the static-model fast tier remains for instant-load CLI and hook use, and `LINK_SEMANTIC_PROVIDER` picks explicitly. On the bundled benchmark the quality tier roughly quadruples pure-paraphrase hit@3/hit@5 over lexical recall. Ablations that did not survive measurement (retrieval-tuned static models, multi-view embeddings) are documented in `benchmarks/RESULTS.md`.
- Added a third-party benchmark track: `scripts/eval_locomo.py` scores Link recall on the LoCoMo long-term conversational memory dataset (turns as memories, evidence-annotated questions as queries; retrieval stage only, no LLM anywhere). Hybrid recall lifts any-evidence hit@10 from 0.578 to 0.685 and evidence recall@10 from 0.517 to 0.608 over 1,536 third-party queries. The dataset (CC BY-NC 4.0, Snap Inc.) is downloaded by the user, never redistributed; the script contains no network code.
- Rewrote the public "Why Link?" positioning around the four architectural commitments competitors cannot bolt on — readable Markdown memory, review-gated writes, no LLM in the memory layer, CI-enforced zero network — with named comparisons against Mem0/OpenMemory, Zep/Graphiti, and Letta, and the benchmark as supporting evidence.
- Added `lnk onboard --hooks` so the guided first-run path can install session hooks alongside MCP wiring, and made `connect`/`onboard --hooks --write` refresh workspace runtimes that predate session hooks (preview warns first), preventing broken hooks after upgrades.
- Made the memory-backlog consolidation nudge part of the core brief payload so CLI `start`, MCP briefs, skills, and session hooks all surface it consistently.
- Improved `lnk semantic` diagnostics: status names the Python interpreter being checked, and when the Link MCP Python differs, errors print the exact venv-side setup command; quality-tier setup states the ~5s short-lived-CLI load tradeoff explicitly.
- Made the injected session-start brief compact for empty workspaces (two actionable lines instead of an empty statistics skeleton) and gave every missing-wiki CLI error a concrete next step instead of a dead end.
- Titled automatic session captures with their project, clustered near-duplicate captures in consolidation plans by token overlap instead of exact text, and documented session hooks, semantic recall, and consolidation across the PyPI README, LINK.md, installed agent instructions, MCP instructions resource, and the docs site.
- Added `lnk hook session-start` to print the bounded session-start memory brief (readiness, relevant memories with confidence, pending review and capture state, and retrieval guidance) for agent hook runtimes; it scopes the brief to the hook's working directory project and never fails the agent session.
- Added `lnk hook session-end` to turn an agent transcript into review-gated memory: it extracts bounded user/assistant text (skipping tool calls and outputs), skips trivial sessions, and stores proposal-only session notes through the same duplicate/conflict-safe capture path as `lnk session-end`.
- Added idempotent, non-destructive session-hook writing to `~/.claude/settings.json` that preserves existing user hooks and settings, replaces only Link's own hook entries on rerun, and skips re-injection on session resume.

### Fixed

- `python -m link_mcp --help` now prints usage and the MCP config snippet instead of silently starting the stdio server (which hung in a terminal with no output). The parser still ignores unknown arguments so an agent launch config can never crash the server.
- Automatic session-end capture now mines memory proposals from the user's own turns only, not the assistant's replies. Dogfooding showed the assistant's prose (e.g. a summary line like "you prefer small commits") was being extracted and proposed as the user's own preference. The raw capture still keeps the full transcript for review context; only the proposal candidates are restricted to what the user actually said (`extract_transcript_text(..., roles=("user",))`).

## [1.5.0] - 2026-07-03

### Added

- Added per-memory recall `confidence` labels (`strong`, `moderate`, `weak`) based on significant-token coverage, so agents can tell a real preference match from an incidental shared word before acting on it.
- Added lightweight suffix stemming to memory recall scoring so close paraphrases like "commits" still find memories phrased with "committing", without embeddings or external services.
- Added weak-match guidance to recall packets and CLI recall output: when every matched memory is a weak lexical match, Link now says so and tells the agent to verify with the user instead of presenting it as a known preference.
- Added `lnk session-end` (alias `lnk end`) as the agent-agnostic end-of-session lifecycle command: it stores proposal-only session notes, returns a small set of memory candidates, and refuses to create durable memory without user approval.
- Added MCP `link_session_end` prompt guidance and `admin(action="session_end")` support so MCP clients can run the same proposal-only shutdown loop without adding another default slim tool.
- Updated official skills, installed agent instructions, README, CLI docs, MCP docs, and package README around the portable loop: start with bounded recall, end with review-gated memory proposals.
- Added `lnk seed [project-dir] [target]` to create a source-backed project context page from allowlisted repo files such as `README.md`, `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, and editor rule files, with secret scanning and no silent durable-memory writes.
- Added `lnk onboard --seed-project [dir]` so first-run setup can create the initial source-backed project context page without making users discover a separate command.
- Added benchmark value evidence: `lnk benchmark` now estimates broad wiki body text versus the bounded Link query packet so users can see concrete context-budget savings alongside speed and scale checks.

- Added a slim MCP surface for LLM-native clients so agents can rely on a smaller default set of high-signal tools while the full tool surface remains available for compatibility.
- Added MCP prompt and resource coverage so clients can expose Link recall, remember, ingest, and review workflows as native agent actions instead of requiring users to memorize tool names.
- Added MCP `link_start` and `link://instructions` so clients can attach the portable startup loop: check readiness, run one empty-query recall brief, then use bounded recall before broad context reads.
- Added token-efficient recall capsules with a `micro` budget, rank signals, estimated token counts, and follow-up guidance so agents can retrieve the right memory before expanding context.
- Added `scripts/smoke_recall_quality.py` to exercise recall quality and token-budget behavior across representative memory queries.
- Added `lnk onboard` to create or repair a real `~/link` workspace, check health, optionally seed a first memory, preview or write agent MCP config, and print first prompts in one guided flow.
- Added `lnk proof`, a clean cross-agent continuity demo that creates a local proof workspace, writes one reviewed memory, and recalls it through the same bounded path used by CLI, skills, and MCP.
- Added a local `/onboard` viewer page that turns health, first memory, agent wiring, and starter prompts into one copyable setup checklist.
- Added `/onboard` links to first-run output, starter prompts, the local home page, the health page, HTTP viewer smoke coverage, and large-wiki smoke guidance.
- Added TTY-only CLI styling for human output while keeping JSON and non-TTY output plain for agents and scripts.
- Added audit-log hash-chain entries and doctor verification so silent edits to the local audit trail are detectable.
- Added rollback snapshots for write operations so interrupted multi-file memory/index updates can restore touched files or remove newly created files.
- Added `lnk operations --recover <marker> --confirm` so leftover crash snapshots from interrupted writes can be previewed and applied instead of becoming dead local state.
- Added cross-agent continuity coverage proving a memory written through the CLI can be recalled through the slim MCP surface from the same local wiki.
- Added cache-backed backlink rebuild logic so rebuilds reuse parsed page data while preserving existing body-only/full-link behavior.

### Changed

- Project seed pages now carry bounded, secret-scanned excerpts of the seeded files and recent commit subjects, so day-one recall returns the actual project context instead of a list of file names.

- Redesigned the local web console to the Link design system: cream/ink/rust editorial palette with a warm-dark theme (never pure black), serif headings with mono labels on system font stacks, a tab-strip nav, ledger memory cards, health status cards, and a segment-meter confidence indicator on recalled memories (weak matches carry a 'verify before trusting' note).

- Restored the designed animated landing page on GitHub Pages (live memory-graph hero) and refreshed its content for the slim MCP surface: canonical six tools, `lnk proof`/`lnk try`/`lnk start`/`lnk onboard` commands, and recall confidence labels.
- Tightened the README quick start and moved scale checks into the documentation table; documented recall confidence labels in the agent-facing tool list.

- Seeded the generated demo with four realistic memories (three reviewed, one pending) so the first recall, brief, and viewer walkthrough show a believable memory system and the review loop at the same time.

- Added `lnk start`, a CLI startup loop that combines readiness, validation state, and a local memory brief for agents using skills or shell instead of MCP.
- Updated agent installers and MCP config writers to prefer the slim MCP surface by default, reducing tool-list noise while keeping advanced tools available.
- Made the slim MCP surface the default server surface and aligned README, LINK.md, installed agent instructions, MCP docs, status actions, and query follow-ups around the canonical `status`, `recall`, `remember`, `ingest`, `review`, and `admin` vocabulary.
- Reworded starter prompts around the clearer `start with Link before we continue` flow so first-run users ask for the same startup recall loop exposed by MCP `link_start`.
- Improved query/search ranking for token-efficient recall, including stronger exact/phrase matching, better budget accounting, and clearer recall metadata in query packets, benchmark output, status, and health views.
- Tightened `lnk onboard --write` guidance so config-writing is explicit, repeatable, and clear about which agent files are affected.
- Improved `lnk serve` startup guidance so the terminal points new users to `/onboard`, `/health`, `/graph`, and clearly states that MCP and CLI work without the viewer running.
- Clarified public UI docs around the `/onboard` checklist and viewer-independent CLI, skills, and MCP usage.
- Redesigned the GitHub Pages landing page and refreshed the product brand, logo assets, README header links, and public docs styling around the newer product positioning.
- Replaced older synthetic docs GIFs with real, on-brand product screenshots and figures for UI, CLI, MCP, health, home, and graph flows.
- Reworked the README and docs landing page around one canonical proof path instead of multiple competing quick starts.
- Tightened README and public docs onboarding around a proof-first flow: `lnk proof` for the core memory aha, `lnk try` for the richer demo, and `lnk onboard` for real setup.
- Improved `lnk try` human-readable output so the first-run proof reads like a product moment instead of a debug checklist.
- Updated doctor backlink and isolated-page checks to reuse cached page records instead of rereading the whole wiki independently during health checks.
- Updated team-sync to keep `wiki/log.md` local so Git-based team sharing does not create false audit hash-chain tamper alarms.
- Regenerated dark-mode docs screenshots from deterministic source images before rebuilding the checked-in product GIFs.
- Tightened official skill trigger wording so skill-only agents can proactively retrieve context and propose memory after important user-approved decisions without silently writing.
- Retired the old synthetic docs media generator in favor of a non-destructive verifier for checked-in real product screenshots, GIFs, and diagrams.
- Updated the local `/onboard` checklist to surface project context seeding before first memory and agent wiring, matching the new `lnk onboard --seed-project .` path.
- Updated installed agent instructions so agents recover from empty project recall by seeding allowlisted source-backed repo context before broad searching.
- Updated `lnk start`, MCP `link_start`, and slim MCP `admin` so empty project recall points agents toward source-backed project seeding before broad file reads.
- Updated `lnk start` to include a tiny token-bounded context preview from the same hybrid query packet used by CLI, skills, and MCP once source-backed project context exists.
- Updated status/health next actions so empty initialized workspaces recommend source-backed project seeding before generic ingest prompts.

### Fixed

- Fixed direct `serve.py` argument parsing so a positional target now fails with guidance instead of silently serving the wrong wiki root; use `--root` directly or `lnk serve <target>`.
- Fixed a flaky Windows write-lock path by retrying file-lock acquisition on transient `PermissionError`.
- Fixed docs-site validation so the self-contained landing bundle is allowed while the rest of the public docs keep the local-first/no-external-runtime guarantee.
- Fixed first-run `init` output to print the installed `lnk` command instead of the collision-prone `link` command.

## [1.4.0] - 2026-06-14

### Added

- Added official CLI skills under `skills/` so agents can lazy-load Link workflows without MCP setup.
- Added `lnk try` as a one-command demo proof loop that creates the demo, checks readiness, runs query/brief examples, and prints first agent prompts.
- Added `lnk connect <agent>` to preview or write MCP client config for Codex, Kiro, Claude Code, Cursor, Antigravity, VS Code, and Copilot.
- Added Windows PowerShell installers for Codex, Kiro, Claude Code, Cursor, Antigravity, VS Code, and Copilot.
- Added optional `review_after` dates for durable memories so time-sensitive context can automatically return to the memory inbox for re-checking.
- Added optional `expires_at` dates for durable memories so temporary context automatically leaves default recall after expiry.
- Added `lnk import-obsidian <vault>` to copy Obsidian Markdown notes into `raw/obsidian/` with secret scanning before the normal ingest workflow.
- Added `lnk compliance-export` for redacted readiness, validation, memory-review, operation, and log exports for team or security review.
- Added `lnk restore-backup` to preview and confirm local backup restores with unsafe-tar checks, raw restore opt-in, and pre-restore safety backups.
- Added `lnk team-sync` to print a safe Git sharing plan for reviewed team memory without pushing private raw sources automatically.
- Added `lnk share <page-or-memory>` to print a local viewer permalink and agent prompt for a specific Link page.
- Added `lnk snapshot` to export a static, read-only HTML snapshot for demos or reviews while excluding raw sources, captures, live state, and memory pages by default.
- Added memory `visibility` metadata (`private`, `project`, or `team`) so team sharing can rely on explicit user intent instead of inferring privacy from scope alone.
- Added `lnk set-memory-visibility` and MCP `set_memory_visibility` so existing memories can move between private, project, and team sharing intent after explicit user approval.
- Added `lnk memory-log`, MCP `memory_log`, `/memory-log`, and `/api/memory-log` for recent memory lifecycle changes without exposing raw source or memory bodies.
- Added privacy-safe memory-log change summaries so review, status, and visibility transitions are visible without exposing memory bodies.
- Added `lnk wins`, MCP `memory_wins`, `/wins`, and `/api/wins` for local, non-telemetry proof signals about what Link memory is carrying.
- Added a team security review docs page covering local deployment, data boundaries, memory approval gates, Git sharing, audit exports, and current limits.
- Added a memory contract docs page that explains the stable MCP agent loop, tool groups, write rules, budget behavior, and sharing semantics.
- Added an integration maintainer checklist covering installer invariants, new-agent steps, PowerShell parity, and validation commands.
- Added a scale model docs page covering bounded defaults, benchmark/health checks, large-wiki habits, and current local limits.
- Added `python -m link_mcp --version` so MCP package installs can be verified before a wiki exists.
- Added an Obsidian guide for opening Link's Markdown wiki as a vault and rebuilding indexes after manual edits.
- Added validation and doctor failures for secret-looking values already present in wiki pages so local UI and MCP context do not quietly serve manually introduced secrets.

### Changed

- Broadened local secret detection for common modern provider tokens and credentials before capture, ingest, Obsidian import, and doctor scans.
- Changed the installed CLI command from `link` to `lnk` to avoid the POSIX/macOS `link` utility collision while preserving source-checkout `python3 link.py ...` usage.
- Tightened `lnk team-sync` readiness so unreviewed memories or active `visibility: private` memories block "ready" status before Git sharing.
- Tightened `lnk snapshot --include-memories` so private memories stay excluded unless `--include-private-memories` is explicitly passed.
- Broadened Windows CI from a small portability subset to most non-installer/non-server tests.
- Clarified that the Homebrew formula lives in the separate `gowtham0992/homebrew-link` tap.
- Tightened security reporting guidance to prefer private maintainer contact before public GitHub issues.

## [1.3.0] - 2026-05-22

### Added

- Added copyable agent prompts across page, search, ingest, brief, memory dashboard, profile, audit, capture, and inbox views so browser-first users do not need to memorize Link phrasing.
- Added copy buttons to memory action commands, capture commands, and memory next actions in the local web UI.
- Added empty-wiki home recovery actions that link to ingest and copy the first ingest prompt.
- Added graph empty-state recovery actions that link to ingest and copy the first ingest prompt.
- Added empty memory-brief recovery actions that link to ingest/proposal review and copy a proposal prompt.
- Added empty memory-profile recovery actions that link to ingest/proposal review and copy a remember prompt.
- Added search no-result recovery actions with source-ingest and memory-proposal prompts.
- Added CLI query no-context recovery steps for ingest status, raw source ingest, and rerunning the query.
- Added interactive graph legend chips that filter the graph by page type.
- Added viewer commands and graph/health URLs to the synthetic large-wiki smoke output so local 10k-page checks are easier to inspect.
- Added active navigation highlighting to the local web viewer.
- Added an in-page search refinement form that preserves the current query and page-type filter.
- Added related-page links to wiki page footers using inbound and forward graph context.
- Added threaded local HTTP request handling with locks around shared cache and mutation rate state.
- Added accessible labels to local search inputs.
- Added page-level persistent cache reuse so edited wikis reread changed Markdown pages without rereading unchanged pages.
- Added `link next` as a short alias for starter prompts so first-run users have one memorable next-step command.
- Added the `link next` prompt command to demo output so the first terminal screen points to the agent-first workflow.
- Added the `link next` shortcut to starter prompt payloads and the local prompts page.
- Added persistent-cache reuse details to benchmark JSON and text output.
- Clarified graph controls so large wikis say "load all data" for search/filtering instead of implying the canvas renders every node.
- Added persistent-cache state to status payloads, CLI status output, and the local health page.
- Updated docs to explain persistent-cache reuse in status, benchmark, health, and slow-wiki troubleshooting flows.
- Updated installer and agent-instruction next steps to point at `link next`.
- Simplified quick-start examples around `link next`, with `link welcome` kept as the optional guided proof path.
- Added copy buttons to the home-page starter prompt strip.
- Added a local HTTP request timeout so stalled clients cannot hold server threads indefinitely.
- Added legacy browser hardening headers for frame denial, DNS prefetch control, and cross-domain policy denial.
- Added `/api/health` for a machine-readable readiness packet with validation and interrupted-operation state.
- Added `/api` discovery output with recommended local endpoints and write-action header requirements.
- Added MCP `link_operations` so agents can inspect pending, failed, or interrupted local writes.
- Added `link health` as a single CLI readiness command combining status validation with interrupted-write state.
- Added a `/more` page so direct navigation to advanced local viewer tools no longer lands on Not found.
- Added a graph display cap control so large wikis can trade canvas density for responsiveness without loading every visible node at once.
- Added non-alarmist benchmark scale notes for 1k/10k-page wikis, bounded graph overviews, and SQLite FTS headroom.
- Added `link version` as a discoverable command alias for `link --version`.

### Changed

- Improved the local All Pages view with page-type summary chips and grouped visible results so larger wikis are easier to scan.
- Made All Pages summary chips filter by page type while preserving bounded pagination.
- Grouped local search results by page type and added page-type chips for narrowing result sets.
- Added a Recently Updated section to the local home page so users can resume from fresh wiki pages.
- Refined the local web viewer toward a quieter wiki/document layout with grouped navigation, plainer page metadata, and automatic section outlines on structured wiki pages.
- Changed large-graph canvas seeding to use deterministic category clusters, with higher-degree pages nearer cluster centers, instead of a single global spiral.
- Updated CLI query no-context recovery commands to include the explicit Link root so they work from any terminal directory.
- Updated starter prompt local-check commands to include the explicit Link root so CLI, web, and MCP prompt payloads are paste-safe outside the wiki directory.
- Updated operation recovery commands to include the explicit Link root for interrupted-write repair flows.
- Updated health page repair and next-action commands to include the explicit Link root where the page can infer it.
- Updated starter prompts, installers, ingest post-checks, and quick-start docs to use `link health` as the primary readiness command.
- Updated init and demo next-step commands so setup guidance remains paste-safe outside the current checkout directory.
- Updated ingest guidance commands and post-checks to include the explicit Link root across CLI, JSON, web, and MCP payloads.
- Updated rebuild-index follow-up guidance to include the concrete `link.py` runtime and Link root for the next backlinks repair step.
- Updated ingest UI next-step and validation cards to reuse target-aware commands instead of generic or chained shell snippets.
- Updated `link status` text output to pair MCP-style next actions with concrete local commands for terminal users.
- Updated the health page memory-review fallback to copy a target-aware `link memory-inbox` command.
- Updated `link-mcp` missing-wiki startup guidance to point at `link init`, source checkout init, integration installers, or `--wiki`.
- Updated the CLI product docs with the local large-wiki smoke command and how to inspect the generated fixture.
- Updated public docs to describe the wiki-style home, catalog, and search browsing flows.
- Updated README and UI docs to describe related-page footers and search refinement.
- Clarified large-graph load copy so users know full data enables search/filtering while the canvas remains capped.
- Updated CI to run the full pytest suite rather than the narrower unittest discovery path.

## [1.2.0] - 2026-05-19

### Highlights

- Makes Link easier to install and try as a real product: Homebrew tap support, GitHub Pages docs, cleaner README/product positioning, and visual walkthrough assets.
- Tightens external-user workflows across CLI, MCP, and the local web UI so copied commands work from any terminal directory and agents get explicit Link targets.
- Adds clearer local health and recovery surfaces with `/health`, `link operations`, interrupted-write inspection, and bounded log rotation.
- Improves confidence after the refactor with full user-level acceptance coverage across demo, init, memory lifecycle, capture lifecycle, MCP stdio, HTTP APIs, graph, and large-wiki paths.
- Keeps large local wikis interactive with bounded graph payloads, SQLite FTS search validation, large-wiki smoke coverage, and benchmark/readiness reporting.

### Added

- Added tap-ready Homebrew Formula packaging and maintainer instructions for publishing `gowtham0992/homebrew-link`.
- Added public Homebrew install instructions to README and the product docs.
- Added GitHub Pages product documentation under `docs/`, including focused UI, MCP, CLI, API, security, and contribution pages.
- Added product-facing demo visuals for UI, CLI, and MCP flows so new users can understand Link before installing it.
- Added a local `/health` page for readiness, validation, interrupted operations, warnings, repair actions, and copyable repair commands.
- Added `link operations`, `/api/operations`, and operation markers so interrupted or failed local writes can be inspected before manual cleanup.
- Added bounded `wiki/log.md` rotation so active wikis do not accumulate an indefinitely growing operation log.
- Added external-user acceptance coverage for CLI, MCP stdio, HTTP routes, web mutation APIs, graph rendering, and large-wiki behavior.

### Changed

- Simplified the README architecture section and diagram so the source/wiki/memory/query model is easier to scan.
- Updated generated CLI guidance in memory, capture, web, and MCP payloads to include explicit Link root targets instead of relying on `.`.
- Updated capture inbox, memory inbox, profile, lifecycle, and proposal commands so users can paste commands from any working directory.
- Updated local web audit and capture commands to point at the served Link root.

### Fixed

- Fixed proposal approval commands that could save memories into the caller's current directory when copied from CLI or web output.
- Fixed capture accept/delete/review follow-up commands that assumed the terminal was already inside the Link root.
- Fixed memory review/update/archive/restore/forget follow-up commands that assumed the terminal was already inside the Link root.

## [1.1.0] - 2026-05-08

### Highlights

- Reframes Link as local personal memory for agents, with the Markdown wiki as the inspectable storage layer.
- Adds the first-use path around `link init`, `link serve`, the managed `link` command, demo proof prompts, and readiness checks.
- Adds the memory lifecycle: remember, recall, propose, capture, approve, review, archive, restore, forget, explain, profile, and audit.
- Adds smart query packets so MCP agents can retrieve budgeted memory, ranked wiki context, graph neighborhoods, and follow-up actions without scanning the whole wiki.
- Adds guided ingest/proposal UI, Memory Dashboard, larger graph controls, dark/light/system themes, and clearer local web navigation.
- Adds schema migration, validation gates, release hygiene, MCP contract checks, runtime duplication guardrails, and broader first-use/large-wiki smoke tests.

### Added

- Added Memory Mode foundation with `wiki/memories/`, `link.py remember`, `link.py recall`, and MCP `remember_memory`/`recall_memory` tools.
- Added a first-run demo memory page so Link presents as local agent memory, not only a wiki.
- Added Memory Profile views through `link.py profile`, MCP `memory_profile`, `/profile`, and `/api/memory-profile`.
- Added reversible memory lifecycle controls with `archive-memory`/`restore-memory` and MCP `archive_memory`/`restore_memory`; archived memories are hidden from recall by default.
- Added confirmed permanent memory deletion with `forget-memory` and MCP `forget_memory` for user-requested local forgetting.
- Added low-priority forget actions to memory review/explanation payloads so permanent deletion is discoverable but never the default next step.
- Added memory action commands to web inbox and explanation pages, including review, update, archive, restore, and low-priority forget actions.
- Added Memory Review Inbox with `memory-inbox`, `review-memory`, MCP `memory_inbox`/`review_memory`, `/inbox`, and `/api/memory-inbox`.
- Added Explain Memory views with `explain-memory`, MCP `explain_memory`, `/explain-memory`, and `/api/explain-memory` for provenance, review state, lifecycle, graph links, and recall readiness.
- Added `/propose`, a read-only local UI for turning pasted source/session notes into memory proposals without writing pages.
- Added guarded web approval actions on `/propose` with local-only `remember-memory` and `update-memory` APIs for explicitly saving selected proposals.
- Added a visible review gate to `/propose`, including manual-review states for duplicate/conflict proposals before durable memory writes.
- Kept web approval APIs on the safe path by ignoring duplicate/conflict override flags; use CLI or MCP only after explicit human review.
- Fixed duplicate proposal CLI commands so project-scoped updates preserve the normalized project key.
- Added top-level project reporting to accepted capture payloads so CLI and MCP agents can keep project-scoped memories straight.
- Added raw capture read-warning reporting so unreadable saved captures appear in CLI, MCP, local web inbox, brief, and audit diagnostics instead of disappearing silently.
- Hardened `link.py doctor` secret-content checks so unreadable scannable files fail closed instead of being skipped.
- Hardened local backups so archive failures remove partial `.tar.gz` files and return controlled CLI/MCP errors.
- Added backup-list warnings for unreadable local backup archives instead of failing the whole list operation.
- Hardened wiki validation so unreadable pages become structured `unreadable_page` errors instead of crashing validation.
- Hardened backlink rebuild commands so unreadable pages return controlled CLI, MCP, and local web errors.
- Hardened index rebuild commands so unreadable pages return controlled CLI, MCP, and local web errors.
- Hardened MCP and local web status calls so cache issues produce readiness warnings instead of crashing.
- Made the shared wiki cache skip unreadable pages with `cache_read_warnings` so search/query/graph can continue over readable pages.
- Added shared atomic write helpers and migrated Link state writes for schema markers, memory pages, indexes, backlinks, captures, raw source creation, logs, and demo files.
- Added a root `pyproject.toml` with conservative Ruff correctness checks and a CI lint job for pull requests.
- Optimized ingest status source matching with a reverse raw-path index instead of a raw-file by source-page nested scan.
- Removed a redundant memory index reread from direct memory resolution paths.
- Reused cached forward-link data during context retrieval to avoid an extra primary-page disk read.
- Folded validation backlink comparison into the validation page scan so Markdown pages are read once per validation pass.
- Added MCP `link_status` and `/api/status` for a compact readiness summary with version, wiki path, page/memory counts, optional validation, and safe next actions.
- Added search backend reporting to Link status payloads so agents and users can see whether local search is using SQLite FTS or the token fallback.
- Added `link.py status` so the same readiness summary is available before MCP or the local web server is connected.
- Added `link.py status --validate` to installer next-step output so new users have one readiness command after setup.
- Added `content_page_count` to Link status and first-run guidance for structurally ready but empty wikis.
- Added status warnings so cache or memory-read degradation is visible in CLI, HTTP, and MCP readiness payloads.
- Added shared Markdown renderer coverage under `link_core.markdown` so the local web UI's sanitized Markdown behavior is tested outside the HTTP monolith.
- Added an HTTP viewer smoke test that starts a generated demo server over localhost and verifies pages, JSON APIs, security headers, and local mutation guards.
- Added a GitHub Pages-ready product site under `docs/` with local-agent-memory positioning, demo visuals, quick start, MCP links, and security links.
- Added a `Why Link?` product page that explains where Link fits versus human-first notes apps, hosted memory APIs, stateful-agent runtimes, temporal graph memory systems, and plain file search.
- Clarified the local web viewer safety boundary in README/docs and startup output: the server binds to `127.0.0.1`, has no authentication, and should not be exposed without an added auth layer.
- Moved bundled demo wiki content into `link_core.demo` so the CLI module no longer carries the full demo payload inline.
- Moved the local web UI CSS/JavaScript assets into `link_core.web_assets` so `serve.py` stays focused on routing and rendering.
- Moved memory and raw-capture card rendering into `link_core.web_memory` so memory UI escaping and actions are covered outside the HTTP server.
- Moved the shared local web layout shell into `link_core.web_layout` so header/nav/theme/search behavior is tested outside the HTTP server.
- Moved local HTTP guard parsing and Host validation into `link_core.web_http` with isolated tests.
- Moved local viewer security header policy into `link_core.web_http` so browser hardening stays core-tested outside the HTTP server.
- Moved graph payload, category, and legend helpers into `link_core.web_graph` so graph-scale behavior is tested outside the HTTP monolith.
- Added a managed `~/.local/bin/link` command for global installs so users can run `link status --validate`, `link query`, and `link brief` without remembering wiki paths.
- Added a shared Link runtime version and `link --version`; CLI and local HTTP status now report the same release version as the package.
- Switched MCP status version reporting to the shared Link runtime version so source checkouts and installed packages cannot drift.
- Added `link init` to create or repair a normal Link wiki without loading demo content.
- Added `link serve` to start the local web viewer without remembering `serve.py` paths.
- Made `link verify-mcp` require the installed `link-mcp` version to match the local Link runtime before reporting ready.
- Made `link verify-mcp` print shell-quoted install and upgrade commands using the exact Python executable being verified.
- Made `link verify-mcp` import-check the MCP SDK dependency so broken partial installs no longer report ready.
- Made `link verify-mcp --json` return structured issue codes and repair actions for agent/tooling consumers.
- Improved local server startup errors with bounded port validation in both `link serve` and `serve.py`, plus clear next-port guidance when a port is already in use.
- Added `link benchmark` to measure local cache, search, smart query, and graph timings on a user's current wiki.
- Extended `link benchmark` and large-wiki smoke to prove bounded agent payload timings for graph summaries and page lists.
- Extended `link benchmark` and large-wiki smoke to prove the graph page's initial browser payload stays bounded on huge wikis.
- Added an ignored `.link-cache/` persistent page-record cache so unchanged large wikis can warm search/context indexes without rereading every Markdown page.
- Extended the first-use smoke to run `link graph-summary` and `link benchmark` so the demo value loop is release-gated.
- Made the local graph viewer start with a bounded overview for very large wikis, with an explicit full-graph load control.
- Hardened local write APIs by rejecting browser `Origin`/`Referer` headers that do not point at the local Link viewer.
- Added in-memory rate limiting for local write APIs so runaway local clients get structured JSON `429` responses with `Retry-After`.
- Added explicit local JSON `405` responses for browser preflight requests without granting CORS access.
- Added Content Security Policy headers to the local viewer and a stricter SVG asset policy.
- Added browser isolation and permissions-policy headers, and marked local JSON API responses `Cache-Control: no-store`.
- Marked local HTML pages and served static/raw files `Cache-Control: no-store` so private memory pages and source media are not browser-cached.
- Added shared legacy `Pragma`/`Expires` no-cache headers for local personal-memory responses.
- Returned hardened JSON `405` responses for unsupported local HTTP methods, including `TRACE` and `CONNECT`, instead of default server HTML.
- Hardened `HEAD` handling so local health/static checks return headers without bodies and always reset response state.
- Bounded local HTTP query, search, project, graph-summary, memory lookup, and proposal metadata parameters with the same text normalization used by CLI/MCP inputs.
- Bounded `/propose` page seed query values before rendering source/project form defaults.
- Added an interactive-readiness verdict and threshold warnings to `link benchmark` so larger local wikis are easier to evaluate.
- Added shared benchmark health checks to the large-wiki smoke so user-facing and CI scale verdicts stay aligned.
- Tightened ownership of generated search caches in CLI query and index rebuild paths so in-memory SQLite indexes are closed when short-lived operations finish.
- Hardened smart query budget normalization so unexpected or oversized adapter values safely fall back to `medium`.
- Added an explicit local HTTP API version header and status field for future integration compatibility.
- Added wiki schema markers with safe `link migrate`/MCP `migrate_wiki` migrations for future local format changes.
- Added first-run agent prompts to installer output so new users can immediately try brief, remember, and query workflows.
- Added `link prompts` to print the first-run natural agent prompts and local readiness checks on demand.
- Added `/prompts` and `/api/prompts` so browser-first users get the same starter prompt guidance as the CLI.
- Added MCP `starter_prompts` so MCP-only agents can retrieve the same first-run prompt guidance.
- Updated installed agent instructions and release hygiene so `starter_prompts` remains part of the public agent contract.
- Added guided `link ingest-status` output with structured JSON guidance, exact agent prompts, and follow-up validation commands.
- Added visible post-ingest checks to the CLI and local ingest UI so users see the rebuild/validate/status loop before relying on generated pages.
- Added `/ingest` and `/api/ingest-status` so the local UI shows pending raw files, graph health, and the next agent prompt.
- Added a local `/ingest` Add Raw Source form and `POST /api/raw-source` so browser-first users can paste a source, save it under `raw/`, block secret-looking values, and copy the next ingest prompt without remembering filesystem paths.
- Added ingest completion cards that show which raw files are represented, link to their source pages, and provide copyable memory/query prompts for post-ingest validation.
- Added the same represented-source completion summary to `link ingest-status` for terminal-first users.
- Added MCP `ingest_status` so MCP-only agents can inspect pending raw files and validation guidance.
- Added `link rebuild-index`, MCP `rebuild_index`, and `POST /api/rebuild-index` to regenerate the human-readable wiki catalog from current pages.
- Improved `doctor --fix` so it repairs index drift and rebuilds backlinks afterward.
- Added clearer product framing in the README and local home page for the distinction between source-backed wiki knowledge and explicit agent memory.
- Added a local raw-source picker to `/propose` with secret-aware loading for proposal-only memory workflows.
- Added shared proposal action hints so memory proposals include the safest approval prompt, local command, MCP tool, and arguments.
- Added a wider graph page layout with fullscreen mode so larger wikis can be explored without being squeezed into the reading column.
- Added large-graph controls for node search, type filtering, and selected-node neighborhood depth.
- Added a capped default graph overview for huge wikis so the canvas draws the most connected nodes first while search and selected neighborhoods still pull relevant nodes into view.
- Added bounded graph summaries through CLI, HTTP, and MCP so agents can inspect large graph structure without loading every node and edge into context.
- Made graph edge construction cache-backed so large graph rendering/export avoids rereading every Markdown page after cache warmup.
- Added bounded page-list payloads for MCP and HTTP so agents can inspect page metadata without dumping very large wikis into context.
- Added bounded backlink/page-link payloads for MCP and HTTP so hub pages do not flood agent context.
- Added a short local-server cache poll interval so hot navigation reuses the warmed wiki cache instead of rescanning every page for each request.
- Added duplicate protection for `remember`/`remember_memory`; strong duplicate memories are refused unless explicitly allowed.
- Added memory merge/update workflow with `update-memory` and MCP `update_memory`, including update counts, audit logs, backlink rebuilds, and review reset.
- Added proposal-only memory extraction with `propose-memories` and MCP `propose_memories` for chat/session notes.
- Added agent memory briefs with `link.py brief` and MCP `memory_brief` so agents can prime themselves with relevant local memory before a task.
- Added smart Link query packets with `link.py query`, MCP `query_link`, and `/api/query-link` so agents can retrieve budgeted memory, ranked wiki results, and graph context without reading the whole wiki.
- Added smart query budget reports and follow-up tool actions so agents know when context was truncated and how to continue without scanning the whole wiki.
- Added estimated character/token counts to smart query budget reports so agents can reason about context cost.
- Bounded agent-facing CLI query strings for `query`, `brief`, `graph-summary`, and `benchmark` to match the MCP server's safer input posture.
- Added provenance metadata to smart query memory and wiki packets so agents can explain why Link knows something without loading full pages.
- Added precomputed search word indexes so repeated wiki search and smart query calls avoid rebuilding per-page word sets on larger wikis.
- Added optional in-memory SQLite FTS search acceleration with token-index fallback so large local wikis stay fast without adding a server dependency.
- Improved smart query follow-ups so a truncated large-budget packet does not ask the agent to rerun the same large budget again.
- Added `link.py validate` as an ingest gate for agent-generated wiki pages, covering required frontmatter, type/directory alignment, required sections, dead links, and stale backlinks.
- Added MCP `validate_wiki` and `/api/validate` so agents can run the same ingest gate without shell access.
- Added a runtime duplication guard in CI to block new large copied helper bodies across CLI, web, and MCP runtimes.
- Added a tool contract guard in CI to keep public CLI commands, MCP tools, and README references from drifting.
- Tightened memory mutation adapters so CLI and MCP memory writes share more core behavior with fewer runtime-side exceptions.
- Extracted shared memory audit risk-factor logic into core so CLI, web, and MCP report the same health semantics.
- Extracted shared memory brief capture guidance into core and removed the last allowed large duplicate runtime helper.
- Added raw capture status to CLI and MCP memory briefs so session priming surfaces saved captures and secret-warning captures.
- Added `/brief` and `/api/memory-brief` so the local web UI and HTTP clients can get startup memory context, review warnings, and raw capture status.
- Added `memory-audit` and MCP `memory_audit` for a read-only health report covering memory backlog, raw captures, risk factors, and next actions.
- Added `/audit` and `/api/memory-audit` so the local web UI exposes the same read-only memory audit report.
- Added memory review and raw capture backlog checks to `link.py doctor`, while excluding proposal-only raw captures from ingest-status pending source counts.
- Added conflict detection for memory writes, updates, and proposals; contradictory active memories are surfaced before saving unless explicitly allowed.
- Added shared memory review action plans so inbox and explanation payloads tell agents whether to review, update, archive, restore, or edit metadata next.
- Added project-aware memory boundaries so project-scoped memories can carry a project key and recall/profile/brief keep other explicit projects out of context.
- Improved memory recall ranking so project-matched and reviewed memories win ties while archived/stale memories rank lower when explicitly included.
- Added `link.py capture-session` to save long session notes under `raw/memory-captures/` and return proposal-only memory candidates for human approval.
- Added MCP `capture_session` so agents can preserve long session notes locally before asking which memory proposals to write.
- Added secret-looking content warnings to CLI and MCP session capture results so pasted tokens can be redacted from local raw notes.
- Added `link.py accept-capture` to turn an approved raw-capture proposal into a durable memory through duplicate/conflict-safe writes.
- Added MCP `accept_capture` for approving saved capture proposals through the same duplicate/conflict-safe workflow.
- Added `link.py redact-capture` to replace secret-looking values in saved raw captures while logging only warning labels and counts.
- Added MCP `redact_capture` so agents can redact saved raw captures after user approval.
- Added `link.py delete-capture` with explicit confirmation for removing saved raw captures without logging capture contents.
- Added MCP `delete_capture` with explicit confirmation for removing saved raw captures.
- Added `link.py capture-inbox` to list saved raw captures, secret warnings, and accept/redact/delete commands.
- Added MCP `capture_inbox` to review saved raw captures with redacted snippets before accepting, redacting, or deleting them.
- Added raw capture visibility to `/memory` and `/api/memory-dashboard`, including accept/redact/delete commands and secret-warning counts.
- Added `/captures` and `/api/capture-inbox` for a dedicated local web/API raw capture inbox.
- Added project filtering to `/memory`, `/profile`, `/api/memory-dashboard`, `/api/memory-profile`, and `/api/memory-inbox`.
- Added project filtering to CLI and MCP memory inbox workflows.
- Added read-only web Memory Dashboard at `/memory` and `/api/memory-dashboard` for active memories, review queue, recent updates, archived memories, and next-action commands.
- Added recall readiness metadata to recalled memories so CLI, MCP, and brief payloads expose whether memory is ready, provisional, unsafe, or disabled.
- Added local web review/archive/restore memory actions backed by guarded HTTP POST endpoints; permanent forget remains command/tool-only.
- Added secure proposal-only HTTP endpoint `POST /api/propose-memories`; HTTP memory mutations are limited to local review/archive/restore actions.
- Added a graph node inspector so moving nodes no longer accidentally opens pages; double-click or Open page still navigates.
- Added an explicit `system`/`dark`/`light` theme toggle for the local web UI; dark mode now uses a black page background.
- Added a real MCP stdio smoke test for the built `link-mcp` wheel in CI.
- Added MCP `starter_prompts` coverage to the real stdio smoke test.
- Reused the shared starter prompt payload on the home page so UI, CLI, API, and MCP prompt guidance cannot drift.
- Normalized explicit starter prompt project names so CLI, HTTP, and MCP return consistent project slugs.
- Blocked normal ingest guidance for raw files with secret-looking values so users redact them before any agent reads them into wiki memory.
- Blocked normal ingest guidance for raw files Link cannot read and safety-scan, with explicit CLI, HTTP, and MCP payload diagnostics.
- Blocked normal ingest guidance when source pages cannot be read, because represented/pending raw counts may be incomplete.
- Switched raw-source secret detection to streaming file scans so large source folders do not get loaded into memory during ingest status checks.
- Added an explicit ingest `safety` summary across CLI, HTTP, and MCP payloads so agents do not need to infer whether raw sources are clear, warning-only, or blocked.
- Added copy buttons for guided ingest prompts and post-ingest checks in the local web UI.
- Made proposal source discovery stream secret scans, read only bounded previews, and return explicit source actions for load, redact, or split.
- Made proposal source discovery return explicit fix-access actions for raw files that cannot be read.
- Hardened direct proposal-source loading to reject oversized path inputs and hidden raw files, matching the source picker.
- Added benchmark health summaries and recommendations so `link benchmark` produces clearer proof-of-readiness output.
- Improved benchmark recommendations so slow search, cache, page-list, and graph paths get targeted repair guidance.
- Added README trust-gate guidance for ingest safety, proposal review, validation, benchmark readiness, duplicate/conflict checks, and first-run benchmarking.
- Clarified README guidance for `link verify-mcp`, including version parity, MCP SDK dependency, wiki path, and config checks.
- Clarified README and PyPI docs that status reports content/page/memory counts, not just structural page totals.
- Added a first-use smoke test for init, demo, status, query, brief, remember, capture, ingest-status, and validation workflows.
- Added `link prompts` coverage to the first-use smoke so CI validates the first-run agent prompt path.
- Added `doctor --fix` coverage for schema marker creation so one-command repairs stay release-gated.
- Added large-wiki smoke coverage for smart query budgets and graph generation across hundreds of pages.
- Added timing thresholds to large-wiki smoke coverage so major search/query/graph performance regressions fail early.
- Added release hygiene checks that protect the public agent instruction contract for `query_link`, `validate_wiki`, and `memory_brief`.
- Expanded release hygiene checks so public agent instructions must retain `ingest_status`, `get_graph_summary`, and `backup_wiki` guidance.
- Routed web memory/search limit parsing through the shared bounded-integer helper so local API endpoints handle invalid limits consistently.
- Hardened release hygiene so `server.json` cannot silently lose the `link-mcp` package version entry.
- Added release hygiene checks that block accidental outbound HTTP client code in tracked Python and shell runtimes.
- Expanded outbound-network release hygiene to catch stdlib `http.client` and `urllib` request aliases.
- Expanded outbound-network release hygiene to catch direct stdlib `socket` client imports while allowing the local `socketserver` viewer.
- Updated agent contract checks and installed instructions to include `link_status` for setup/readiness checks.
- Changed CI to run on pull requests and manual dispatch only, preserving GitHub minutes for the develop-branch workflow.
- Added CLI validation to the CI demo health smoke path so PRs catch broken generated wiki templates.
- Updated the PyPI package README with the current MCP tool contract, validation workflow, capture inbox, and permanent-forget guidance.
- Added PyPI package README trust notes for local-first privacy, bounded agent context, SQLite FTS, and graph-summary-first usage.
- Updated package classifiers and PR CI coverage for modern Python, including Python 3.14.
- Added Memory Dashboard next actions so the web UI and API surface the most important memory maintenance step.
- Extracted shared memory proposal logic into `link_core` so CLI, HTTP, and MCP proposal behavior stays aligned.
- Extracted shared raw capture path resolution and notes parsing into `link_core` so CLI and MCP capture operations use the same root-escape guard.
- Extracted shared frontmatter parsing and typed update helpers into `link_core` for safer memory metadata writes.
- Extracted shared memory record loading, review inbox, profile, and recall helpers into `link_core`.
- Extracted shared memory resolution, log lookup, and recall-state helpers into `link_core`.
- Extracted shared memory lifecycle mutations for archive, restore, review, and update workflows into `link_core`.
- Extracted shared memory creation for `remember` and `remember_memory` into `link_core`.
- Extracted shared wiki indexing, search, context, graph, and backlink helpers into `link_core`.
- Extracted shared search ranking and optional SQLite FTS helpers into `link_core.search` so wiki indexing stays separate from search execution.
- Extracted shared memory explanation/audit payloads into `link_core`.

### Fixed

- Tightened README onboarding and release examples around Link's local memory product value.
- Simplified onboarding docs and installed instructions around natural agent prompts and the short `link` command instead of path-heavy maintenance commands.
- Moved the local UI theme control into a compact header utility above search so it no longer wraps awkwardly in the navigation row.
- Reworked the local UI header into a clean brand/tools row with navigation tabs below it.
- Fixed installer MCP setup reporting so failed upgrades no longer masquerade as success by reusing an unrelated older global `link-mcp`.
- Fixed project-mode installer output so MCP wiki paths are absolute and next-step hints point at the project wiki instead of `~/link`.
- Fixed search/context matching for natural queries against hyphenated page slugs, e.g. `local first software` now finds `local-first-software`.
- Fixed missing HTTP context topics to return a controlled 400 JSON error.
- Hardened backlink rebuild over HTTP so local web rebuilds require JSON POST instead of a mutating GET.
- Hardened HTTP rebuild actions so local web index/backlink mutations require the explicit local-action header.
- Hardened local web startup so unsupported host/bind flags fail instead of implying public serving is supported.
- Hardened `/raw/` static serving so the local web viewer only serves supported media/PDF source assets.
- Tightened raw asset path resolution so `/raw/` URLs cannot route through non-raw static allowlists, including encoded parent-directory paths.
- Hardened HTTP memory mutation endpoints with an explicit `X-Link-Local-Action: true` header required by non-UI clients.
- Refreshed the checked-in demo backlink index so `link.py doctor .` reports a healthy graph.

## [1.0.7] - 2026-05-04

### Fixed

- Fixed Codex MCP auto-registration after the venv installer fallback so existing `~/.codex/config.toml` files are updated without a regex crash.
- Fixed `link.py verify-mcp` to use the installer-recorded MCP Python when present.
- Fixed dashboard polish and search keyboard submission in the local web viewer.

## [1.0.6] - 2026-05-04

### Added

- Added `scripts/prepare_release.py` to bump MCP release versions, cut changelog notes, and print publish commands without uploading anything automatically.
- Added versioned changelog tracking for repo, PyPI, and MCP Registry releases.
- Added `link.py ingest-status` to show pending raw sources and stale graph indexes.
- Added `link.py doctor --fix` for safe structure creation and backlink repair.
- Added `link.py verify-mcp` to validate local MCP readiness and print client config.
- Added first 10 minutes onboarding docs.
- Added golden demo snapshot tests and direct MCP contract tests.

### Changed

- Moved raw capture inbox parsing, project filtering, snippet redaction, and command generation into shared `link_core.capture` helpers.
- Polished the graph view with reset, label, and motion controls, keyboard focus, empty-state handling, cursor-centered zoom, and sticky dragged node placement.
- Restructured README.md into a product-doc flow: promise, quick start, first 10 minutes, install paths, then reference and release details.
- Switched release guidance to `release/*` branches and made changelog updates part of the release checklist.
- Refreshed the Link logo.
- Improved first-run and Homebrew/PEP 668 install documentation.
- Narrowed CI trigger noise to pull requests, `main` pushes, and manual dispatch.

### Fixed

- Hardened installers to avoid silently using `--break-system-packages`; they now fall back to `~/.link-mcp-venv` and register MCP with the resolved Python.
- Hardened the local viewer against unsafe graph JSON embedding, path-like wikilink targets, malformed static paths, and local path leakage from static file errors.
- Hardened the local viewer to reject unexpected `Host` headers in addition to binding to `127.0.0.1`.
- Hardened `link-mcp` tool inputs for empty queries/topics and invalid search limits.
- Expanded `doctor` and release hygiene checks for common credential filenames, private keys, and token patterns.

## [1.0.5] - 2026-05-02

### Added

- Added `link.py demo` for a pre-ingested sample wiki.
- Added `link.py doctor` health checks for structure, backlinks, source hygiene, graph integrity, and secret-looking files.
- Added CI release gates for tests, demo health, installer syntax, package build, version consistency, and release hygiene.

### Changed

- Published `link-mcp` 1.0.5 package metadata for PyPI and the MCP Registry.

### Fixed

- Fixed `/api/context` and MCP context handling for the current backlink index shape.
- Fixed markdown rendering so raw HTML and unsafe markdown links cannot execute in the browser.
- Fixed installers so reruns preserve existing user instructions and project installs point MCP at the project wiki.
- Fixed wiki cache invalidation so edits to existing pages refresh search and context.
- Fixed MCP package reinstall behavior so rerunning installers upgrades `link-mcp`.
- Fixed invalid HTTP search limits to return controlled JSON errors.

## Earlier

- `1.0.2` through `1.0.4` were early public MCP packaging and hardening releases. Use `1.0.5` or newer for public installs.
