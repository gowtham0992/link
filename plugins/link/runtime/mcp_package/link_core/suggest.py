"""Suggestions: a memory the agent proposes, with the user's words as proof.

Word patterns find "from now on ..."; they cannot tell "dont use the big
model, too expensive" from a request for today. The agent in the session can,
so it makes the suggestion. What it may not do is decide what the user said:
every suggestion quotes them, and Link looks for the quote in the session's
own transcript before the suggestion reaches the inbox.

Nothing here saves a memory. A suggestion is a capture like any other, and
waits for the person.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

from .agent_hooks import transcript_user_text
from .capture import (
    load_dismissed_fingerprints,
    pending_proposal_fingerprints,
    write_session_capture,
)
from .memory import (
    MEMORY_TYPES,
    imported_memory_fingerprint,
    is_active_memory,
    is_existing_memory_echo,
    memory_duplicate_candidates,
    normalize_project,
    proposal_title,
)

MEMORY_LIMIT = 400
QUOTE_LIMIT = 400
MAX_WAITING = 10  # an inbox nobody can read protects nothing
RECENT_SECONDS = 24 * 3600
RECENT_TRANSCRIPTS = 5
SUGGESTION_SOURCE = "suggestion"

_QUOTE_MARKS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def normalize_quote(text: str) -> str:
    """Compare what was typed, not how it was copied: case, spacing, curly quotes."""
    flat = " ".join(str(text or "").translate(_QUOTE_MARKS).lower().split())
    return flat.strip(" \"'`.!,;:")


def _claude_projects_dir() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(configured).expanduser() if configured else Path.home() / ".claude") / "projects"


def session_transcripts(session_id: str | None = None, cwd: Path | None = None) -> tuple[Path | None, list[Path]]:
    """This session's transcript, and other recent ones from the same folder.

    Claude Code names the session in the environment of what it runs. An MCP
    server outlives `/clear`, so its session can be the previous one; the
    recent transcripts of the same folder cover that.
    """
    projects = _claude_projects_dir()
    session = session_id if session_id is not None else os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    own: Path | None = None
    if re.fullmatch(r"[A-Za-z0-9-]{8,64}", session or "") and projects.is_dir():
        own = next(iter(projects.glob(f"*/{session}.jsonl")), None)
    folder = own.parent if own else projects / re.sub(r"[^A-Za-z0-9]", "-", str((cwd or Path.cwd()).resolve()))
    recent: list[tuple[float, Path]] = []
    if folder.is_dir():
        for path in folder.glob("*.jsonl"):
            try:
                changed = path.stat().st_mtime
            except OSError:
                continue
            if path != own and time.time() - changed < RECENT_SECONDS:
                recent.append((changed, path))
    return own, [path for _, path in sorted(recent, reverse=True)[:RECENT_TRANSCRIPTS]]


def user_turns(transcript: Path) -> Iterator[str]:
    """The person's own messages, read line by line: a transcript can be 100 MB."""
    try:
        with transcript.open("rb") as handle:
            for raw in handle:
                # Most of the file is tool output; only parse what can be a message.
                if b'"user"' not in raw and b"queued_command" not in raw:
                    continue
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                text = transcript_user_text(entry) if isinstance(entry, dict) else ""
                if text:
                    yield text
    except OSError:
        return


def quote_found(quote: str, transcripts: Iterable[Path]) -> bool:
    """Whether the person typed these words, in one message."""
    wanted = normalize_quote(quote)
    if not wanted:
        return False
    pattern = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)")
    return any(pattern.search(normalize_quote(turn)) for path in transcripts for turn in user_turns(path))


def _refused(reason: str, message: str, **extra: object) -> dict[str, object]:
    return {"suggested": False, "reason": reason, "message": message, **extra}


def suggest_memory(
    root: Path,
    memory: str,
    quote: str,
    *,
    records: Iterable[Mapping[str, object]],
    memory_type: str = "preference",
    project: str = "",
    title: str = "",
    own_transcript: Path | None = None,
    recent_transcripts: Iterable[Path] = (),
    strict: bool = True,
) -> dict[str, object]:
    """Put one quoted suggestion in the inbox, or say why not.

    `strict` refuses a quote that is not in this session's transcript. Where
    the transcript cannot be known (another agent, a long-lived MCP server),
    the suggestion is kept and marked as unchecked for the person.
    """
    memory = " ".join(str(memory or "").split())
    quote = " ".join(str(quote or "").split())
    if not memory or not quote:
        return _refused("incomplete", "Give the memory and the user's exact words for it (--quote).")
    if len(memory) > MEMORY_LIMIT or len(quote) > QUOTE_LIMIT:
        return _refused("too-long", f"Suggest one claim, under {MEMORY_LIMIT} characters, with a short quote.")
    if len(normalize_quote(quote).split()) < 2:
        return _refused("thin-quote", "One word is not enough to show the user meant this. Quote the whole phrase.")
    if memory_type not in MEMORY_TYPES:
        return _refused("type", f"Unknown type: {memory_type}. Use one of: {', '.join(sorted(MEMORY_TYPES))}.")

    recent = list(recent_transcripts)
    found = quote_found(quote, [path for path in (own_transcript, *recent) if path])
    if not found and strict and own_transcript is not None:
        return _refused(
            "not-said",
            "Those words are not in the user's messages. Quote them exactly as typed, typos included. "
            "If they did not say it, do not suggest it.",
        )

    record_list = [dict(record) for record in records]
    project_name = normalize_project(project)
    scope = "project" if project_name else "user"
    name = title.strip() or proposal_title(memory, memory_type)
    fingerprint = imported_memory_fingerprint(memory)
    active = [record for record in record_list if is_active_memory(record)]
    duplicates = memory_duplicate_candidates(active, memory, name, memory_type, scope, project=project_name)
    if duplicates or is_existing_memory_echo(active, memory):
        known = str(duplicates[0].get("name") or "") if duplicates else ""
        return _refused("already-saved", "Link already has this" + (f": {known}." if known else "."), memory_name=known)
    if fingerprint in load_dismissed_fingerprints(root):
        return _refused("dismissed", "The user already turned this suggestion down.")
    pending = pending_proposal_fingerprints(root)
    if fingerprint in pending:
        return _refused("waiting", "This is already waiting for the user.", capture=pending[fingerprint])
    if len(waiting_suggestions(root)) >= MAX_WAITING:
        return _refused("inbox-full", f"{MAX_WAITING} suggestions are waiting already. Ask the user to go through them "
                                      "first (lnk capture-inbox).")

    capture = write_session_capture(
        root,
        text=f"Suggested memory: {memory}\n\nThe user's words: {quote}",
        source="suggested by the agent in a session",
        title=f"Suggestion: {name}"[:120],
        project=project_name,
        source_type=SUGGESTION_SOURCE,
        imported_memories=[{
            "memory": memory, "title": name, "memory_type": memory_type, "project": project_name,
            "quote": quote, "quote_found": found,
        }],
        imported_from="your agent",
    )
    return {
        "suggested": True,
        "capture": capture["path"],
        "memory": memory,
        "quote": quote,
        "quote_found": found,
        "secret_warnings": capture["secret_warnings"],
        "message": "Waiting for the user's OK. Nothing is saved until they accept it.",
    }


def waiting_suggestions(root: Path) -> list[Path]:
    """Suggestion captures still in the inbox."""
    folder = root / "raw" / "memory-captures"
    found: list[Path] = []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            with path.open(encoding="utf-8", errors="replace") as handle:
                head = handle.read(600)
        except OSError:
            continue
        if re.search(rf"^source_type: {SUGGESTION_SOURCE}$", head, re.MULTILINE):
            found.append(path)
    return found


def render_suggestion(payload: Mapping[str, object]) -> str:
    if not payload.get("suggested"):
        return f"Not suggested: {payload.get('message')}"
    checked = "found in this session" if payload.get("quote_found") else "Link could not check this quote"
    return (
        f"Suggested: {payload.get('memory')}\n"
        f"  The user said: \"{payload.get('quote')}\" ({checked})\n"
        f"  {payload.get('message')}"
    )


# ── The moment to suggest ────────────────────────────────────────────────

# A short message that sounds like a correction or a standing wish. It only
# decides whether to remind the agent that suggesting exists; the agent
# decides whether this one is worth it, and the quote is still checked.
_CORRECTION_RE = re.compile(
    r"\b(?:i (?:already )?(?:told|said)|as i said|like i said|how many times|"
    r"(?:don'?t|dont|do not|never|stop|quit)\s+(?:ever |always )?(?:use|using|do|doing|add|adding|put|putting|push|pushing|"
    r"commit|committing|touch|touching|write|writing|run|running|make|making|say|saying|mention|mentioning|change|changing)|"
    r"you keep|every ?time|from now on|going forward|always|i prefer|we prefer|i (?:hate|don'?t like|dont like)|"
    r"too (?:expensive|long|verbose|slow|much text)|(?:use|do) \S+(?: \S+)?,? (?:not|instead of) \S+|"
    r"not \S+,? use|no more|instead of|just saying|remember (?:that|to)|leave (?:it|that) alone)\b",
    re.IGNORECASE,
)
CORRECTION_MAX_CHARS = 300


def sounds_like_correction(prompt: str) -> bool:
    text = str(prompt or "").replace("’", "'").strip()
    return 8 <= len(text) <= CORRECTION_MAX_CHARS and bool(_CORRECTION_RE.search(text))


def render_suggest_nudge(program: str, workspace: str) -> str:
    return (
        "Link: if the user just gave you a rule that should outlive this task, suggest it: "
        f"{program} \"<the rule, in plain words>\" {workspace} --quote \"<their exact words>\" "
        "(add --project <name> if it holds for one project only). "
        "They approve it later. If it is only about the work at hand, carry on."
    )
