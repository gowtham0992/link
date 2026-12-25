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

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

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
from .transcripts import TranscriptSource, user_turns

MEMORY_LIMIT = 400
QUOTE_LIMIT = 400
MAX_WAITING = 10  # an inbox nobody can read protects nothing
SUGGESTION_SOURCE = "suggestion"

_QUOTE_MARKS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def normalize_quote(text: str) -> str:
    """Compare what was typed, not how it was copied: case, spacing, curly quotes."""
    flat = " ".join(str(text or "").translate(_QUOTE_MARKS).lower().split())
    return flat.strip(" \"'`.!,;:")


# "dont use the big model" holds the words "use the big model", and says the opposite.
_NEGATED_BEFORE_RE = re.compile(
    r"\b(?:don'?t|do not|never|not|stop|quit|avoid|no longer|instead of|rather than|without|"
    r"(?:is|are|was|do|does|did|can|could|should|would|wo|must|need)n'?t|cannot)(?: [\w'-]+)? $")


def quote_found(quote: str, transcripts: Iterable[TranscriptSource]) -> bool:
    """Whether the person typed these words, in one message, and not to say the opposite."""
    return find_quote(quote, transcripts) == "found"


def find_quote(quote: str, transcripts: Iterable[TranscriptSource]) -> str:
    """"found", "negated" (only with a "don't" or "never" left off its front), or ""."""
    wanted = normalize_quote(quote)
    if not wanted:
        return ""
    pattern = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)")
    result = ""
    for path in transcripts:
        for turn in user_turns(path):
            text = normalize_quote(turn)
            for match in pattern.finditer(text):
                if not _NEGATED_BEFORE_RE.search(text[:match.start()]):
                    return "found"
                result = "negated"
    return result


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
    own_transcripts: Iterable[TranscriptSource] = (),
    recent_transcripts: Iterable[TranscriptSource] = (),
    strict: bool = True,
) -> dict[str, object]:
    """Put one quoted suggestion in the inbox, or say why not.

    `strict` refuses a quote that is not in this session. Where the session
    cannot be known (an agent that does not name it, a long-lived MCP
    server), the suggestion is kept and marked as unchecked for the person.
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

    own = list(own_transcripts)
    here = find_quote(quote, own)
    elsewhere = "" if here == "found" else find_quote(quote, recent_transcripts)
    in_session = here == "found"
    found = in_session or elsewhere == "found"
    if not found and "negated" in (here, elsewhere):
        return _refused(
            "cut-short",
            "The user's sentence says not to: the quote leaves off the words before it. Quote the whole phrase, "
            "and suggest what it says.",
        )
    if not found and strict and own:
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
        "quote_source": "this session" if in_session else "a recent session here" if found else "",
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
    checked = f"found in {payload.get('quote_source')}" if payload.get("quote_found") else "Link could not check this quote"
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
