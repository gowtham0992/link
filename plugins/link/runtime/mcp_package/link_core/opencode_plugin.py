"""Link's hooks for OpenCode, which runs plugins rather than hook commands.

OpenCode loads every .js file in ~/.config/opencode/plugins and calls its
functions around each message and tool call. The file Link writes there runs
the same `lnk hook` commands every other agent runs, and turns their answers
into what OpenCode expects: text added to the system prompt, an Error thrown
to stop a tool call, text added to a tool's output.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

MARKER = "// Link for OpenCode."

_TEMPLATE = MARKER + """ Written by `lnk connect opencode --hooks`; `lnk setup` rewrites it and
// `lnk disconnect opencode` removes it, so change Link's settings rather than this file.
import { spawn } from "node:child_process"

const LINK = __COMMANDS__
const SECTIONS = __SECTIONS__  // headings of Link's section in an instructions file

// Runs one Link hook with the event on stdin. Any failure is an empty answer:
// a hook never stops OpenCode, except a rule that says to.
function run(argv, event, timeoutMs) {
  return new Promise((resolve) => {
    let out = "", done = false, child
    const finish = () => { if (!done) { done = true; clearTimeout(timer); resolve(out.trim()) } }
    const timer = setTimeout(() => { try { child.kill() } catch {} ; finish() }, timeoutMs)
    try {
      child = spawn(argv[0], argv.slice(1), { stdio: ["pipe", "pipe", "ignore"], windowsHide: true })
    } catch { finish(); return }
    child.stdout.setEncoding("utf8")  // a letter can be split across two chunks
    child.stdout.on("data", (chunk) => { out += chunk })
    child.on("error", finish)
    child.on("close", finish)
    child.stdin.on("error", () => {})
    child.stdin.end(JSON.stringify(event))
  })
}

function typed(parts) {
  return (parts || []).filter((p) => p && p.type === "text" && !p.synthetic && !p.ignored)
    .map((p) => p.text || "").join("\\n").trim()
}

export const LinkMemory = async ({ directory }) => {
  const briefs = new Map()   // session -> {brief, instructions}, made once per session
  const retried = new Set()   // sessions whose brief did not arrive the first time
  const notes = new Map()    // session -> a reminder for the next model call
  const turns = new Set()     // sessions whose next system prompt is for the coding model
  const cwd = directory
  return {
    // OpenCode builds the message list only for the coding model's calls, not for
    // the title it writes first: that marks the system prompt that follows as the
    // one to add the brief to, so a one-off reminder is not spent on the title.
    "experimental.chat.messages.transform": async (input, output) => {
      const last = output.messages[output.messages.length - 1]
      if (last && last.info && last.info.sessionID) turns.add(last.info.sessionID)
    },
    "experimental.chat.system.transform": async (input, output) => {
      const session = input.sessionID || ""
      if (!turns.delete(session)) return
      if (!briefs.has(session)) {
        const answer = await run(LINK.start, { hook_event_name: "SessionStart", source: "startup", session_id: session, cwd }, 20000)
        let start = { brief: answer, instructions: "" }
        try { start = JSON.parse(answer) } catch {}
        // No answer: the hook failed or ran out of time. Ask once more, next turn.
        if (answer || retried.has(session)) briefs.set(session, start)
        else retried.add(session)
      }
      const start = briefs.get(session) || { brief: "", instructions: "" }
      if (start.instructions && !output.system.some((text) => SECTIONS.some((heading) => text.includes(heading)))) output.system.push(start.instructions)
      if (start.brief) output.system.push(start.brief)
      if (notes.has(session)) { output.system.push(notes.get(session)); notes.delete(session) }
    },
    "chat.message": async (input, output) => {
      const prompt = typed(output.parts)
      if (!prompt) return
      const note = await run(LINK.prompt, { hook_event_name: "UserPromptSubmit", prompt, session_id: input.sessionID, cwd }, 10000)
      if (note) notes.set(input.sessionID, note)
    },
    "tool.execute.before": async (input, output) => {
      const answer = await run(LINK.pre, { hook_event_name: "PreToolUse", tool_name: input.tool, tool_input: output.args, session_id: input.sessionID, cwd }, 10000)
      let reply = null
      try { reply = answer ? JSON.parse(answer) : null } catch {}
      if (reply && reply.decision && reply.decision !== "allow") throw new Error(reply.reason || "Link: a reviewed rule stops this call.")
    },
    "tool.execute.after": async (input, output) => {
      const answer = await run(LINK.post, { hook_event_name: "PostToolUse", tool_name: input.tool, tool_input: input.args, session_id: input.sessionID, cwd }, 10000)
      let extra = ""
      try { extra = answer ? JSON.parse(answer).hookSpecificOutput.additionalContext : "" } catch {}
      if (extra && typeof output.output === "string") output.output += "\\n\\n" + extra
    },
    // Link checks a suggestion's quote against the session it was made in.
    "shell.env": async (input, output) => {
      if (input.sessionID) output.env.OPENCODE_SESSION_ID = input.sessionID
    },
  }
}
"""

EVENTS = {"start": ("session-start", "opencode"), "prompt": ("prompt-check", ""), "pre": ("pre-tool", "opencode"),
          "post": ("post-tool", "")}


def plugin_commands(python_cmd: str, runtime_script: Path, fast_script: Path | None, target: Path
                    ) -> dict[str, list[str]]:
    commands: dict[str, list[str]] = {}
    for key, (event, emit) in EVENTS.items():
        script = fast_script if fast_script is not None and event in ("pre-tool", "post-tool") else runtime_script
        argv = [python_cmd, str(script), "hook", event, str(target)]
        commands[key] = argv + (["--emit", emit] if emit else [])
    return commands


def plugin_source(commands: Mapping[str, Sequence[str]]) -> str:
    from .agent_instructions import INSTRUCTION_MARKERS

    return _TEMPLATE.replace("__COMMANDS__", json.dumps(commands, indent=2)).replace(
        "__SECTIONS__", json.dumps(list(INSTRUCTION_MARKERS), ensure_ascii=False))


def is_link_plugin(text: str) -> bool:
    return text.startswith(MARKER)
