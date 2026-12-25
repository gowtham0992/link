"""Shared raw capture helpers for Link CLI and MCP runtimes."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from collections.abc import Callable, Collection, Iterable, Mapping

from .commit_pin import parse_pin
from .files import atomic_write_text
from .frontmatter import frontmatter_string, parse_frontmatter, update_frontmatter_fields
from .log import utc_timestamp
from .mcp_verify import display_command
from .memory import (
    _project_commit_pin,
    imported_memory_fingerprint,
    imported_memory_proposals,
    memory_conflict_candidates,
    memory_records,
    normalize_project,
    proposal_fingerprint,
    propose_memories_from_text,
    slugify,
    states_standing_rule,
)
from .security import (
    injected_instruction_warnings,
    looks_like_password_note,
    redact_password_values,
    redact_secret_values,
    secret_value_warnings,
)


CaptureCommands = Callable[[str], dict[str, str]]
CaptureProposalBuilder = Callable[[str, str, int, str, bool], dict[str, object]]


def _shell_words(*parts: object) -> str:
    words = [str(part) for part in parts if str(part) != ""]
    if not words:
        return ""
    if len(words) >= 2 and words[0].startswith("python") and words[1] == "link.py":
        return display_command(["link", *words[2:]])
    return display_command(words)


def capture_title(
    text: str,
    source: str = "",
    title: str | None = None,
    *,
    default_source: str = "inline",
    path_source: bool = False,
    max_source_len: int = 120,
) -> str:
    """Build a stable human-readable title for saved raw memory captures."""
    if title and title.strip():
        return " ".join(title.split())

    source_value = " ".join(str(source or "").split())
    if source_value and source_value != default_source:
        if path_source:
            stem = Path(source_value).stem.replace("-", " ").replace("_", " ").strip()
            if stem:
                return f"Memory capture: {stem.title()}"
        else:
            return f"Memory capture: {source_value[:max_source_len]}"

    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "Session notes")
    short = " ".join(first_line.split()[:10]).strip(" .")
    return f"Memory capture: {short or 'Session notes'}"


def capture_filename(timestamp: str, title: str, raw_dir: Path) -> Path:
    """Atomically reserve a unique capture path under raw_dir.

    Concurrent session-end hooks (several agents/terminals closing at once)
    share the same second-timestamp and default title, so a check-then-write
    counter loop races: two hooks pick the same name and one clobbers the
    other. Claim each name with O_CREAT|O_EXCL so only one hook can own it;
    the caller overwrites the reserved placeholder with the real content.
    """
    import errno
    import os

    safe_stamp = str(timestamp).replace("-", "").replace(":", "")
    title_slug = slugify(title.replace("Memory capture:", ""), fallback="session-notes")
    base = f"{safe_stamp}-{title_slug}"
    raw_dir.mkdir(parents=True, exist_ok=True)
    counter = 1
    while True:
        name = f"{base}.md" if counter == 1 else f"{base}-{counter}.md"
        candidate = raw_dir / name
        try:
            fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd)
            return candidate
        except FileExistsError:
            counter += 1
        except OSError as exc:
            if exc.errno == errno.EEXIST:
                counter += 1
                continue
            raise
        if counter > 10000:  # pathological; give up rather than spin
            return raw_dir / f"{base}-{os.getpid()}.md"


DISMISSED_LEDGER_LIMIT = 500


def dismissed_ledger_path(root: Path) -> Path:
    """The dismissed-proposals ledger (dotfile: invisible to the inbox scan)."""
    return root.expanduser().resolve() / "raw" / "memory-captures" / ".dismissed-proposals.json"


def load_dismissed_fingerprints(root: Path) -> dict[str, dict[str, str]]:
    """Fingerprints of proposals the user already dismissed.

    Dismissal is a decision Link remembers: without it, deleting a junk
    capture just schedules the same proposal to reappear at the next
    session-end of the same conversation.
    """
    import json

    path = dismissed_ledger_path(root)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries = payload.get("fingerprints") if isinstance(payload, dict) else None
    if not isinstance(entries, dict):
        return {}
    return {
        str(fp): {
            "memory": str(entry.get("memory") or "") if isinstance(entry, dict) else "",
            "dismissed_at": str(entry.get("dismissed_at") or "") if isinstance(entry, dict) else "",
        }
        for fp, entry in entries.items()
    }


def record_dismissed_proposals(
    root: Path,
    memories: list[str],
    *,
    fingerprint: Callable[[str], str] = proposal_fingerprint,
) -> int:
    """Add proposal fingerprints to the dismissed ledger; returns count added.

    Bounded FIFO (oldest dismissals fall off past DISMISSED_LEDGER_LIMIT) so
    the ledger can't grow without limit over years of sessions.
    """
    import json

    texts = [str(memory or "").strip() for memory in memories]
    texts = [text for text in texts if text]
    if not texts:
        return 0
    entries = load_dismissed_fingerprints(root)
    added = 0
    stamp = utc_timestamp()
    for text in texts:
        key = fingerprint(text)
        if key in entries:
            continue
        entries[key] = {"memory": text[:160], "dismissed_at": stamp}
        added += 1
    if not added:
        return 0
    # dicts preserve insertion order: trimming from the front drops oldest.
    if len(entries) > DISMISSED_LEDGER_LIMIT:
        for stale in list(entries.keys())[: len(entries) - DISMISSED_LEDGER_LIMIT]:
            del entries[stale]
    path = dismissed_ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps({"fingerprints": entries}, indent=2) + "\n")
    return added


CAPTURE_FINGERPRINT_LIMIT = 50


def capture_proposal_fingerprints(text: str, project: str | None = None) -> set[str]:
    """Fingerprints of everything a saved capture would propose on re-mining."""
    # Must see every proposal a capture can yield: at limit=10 a capture
    # whose first ten were covered was deleted as "all duplicates" even when
    # proposals 11+ were new.
    mined = mine_capture_proposals(
        text,
        mine=lambda mining_text, curated: propose_memories_from_text(
            mining_text, [], limit=CAPTURE_FINGERPRINT_LIMIT, project=project, curated=curated,
        ) if mining_text else {"proposals": []},
    )
    proposals = mined.get("proposals")
    items: list[object] = proposals if isinstance(proposals, list) else []
    return {
        capture_proposal_fingerprint(text, str(item.get("memory") or ""))
        for item in items
        if isinstance(item, dict) and str(item.get("memory") or "").strip()
    }


def pending_proposal_fingerprints(
    root: Path,
    *,
    exclude_conversation: str | None = None,
) -> dict[str, str]:
    """Map of proposal fingerprint -> capture rel-path across pending captures.

    Lets a session-end hook see what other conversations already put in the
    review inbox, so the same claim is never waiting in two places.
    """
    root = root.expanduser().resolve()
    capture_dir = root / "raw" / "memory-captures"
    if not capture_dir.exists():
        return {}
    fingerprints: dict[str, str] = {}
    for path in sorted(capture_dir.rglob("*.md")):
        if path.name.startswith("."):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        meta, _ = parse_frontmatter(text)
        if exclude_conversation and str(meta.get("conversation") or "") == exclude_conversation:
            continue
        rel = path.relative_to(root).as_posix()
        project_name = normalize_project(str(meta.get("project") or ""))
        for fingerprint in capture_proposal_fingerprints(text, project=project_name):
            fingerprints.setdefault(fingerprint, rel)
    return fingerprints


def find_conversation_capture(root: Path, conversation_id: str) -> Path | None:
    """The pending capture already holding this conversation, if any."""
    conversation = str(conversation_id or "").strip()
    if not conversation:
        return None
    root = root.expanduser().resolve()
    capture_dir = root / "raw" / "memory-captures"
    if not capture_dir.exists():
        return None
    for path in sorted(capture_dir.rglob("*.md")):
        if path.name.startswith("."):
            continue
        try:
            meta, _ = parse_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if str(meta.get("conversation") or "") == conversation:
            return path
    return None


def write_session_capture(
    root: Path,
    *,
    text: str,
    source: str,
    title: str | None = None,
    project: str | None = None,
    timestamp: str | None = None,
    default_source: str = "inline",
    path_source: bool = False,
    proposal_text: str | None = None,
    decision_trail: list[str] | None = None,
    conversation_id: str | None = None,
    source_type: str = "conversation",
    untrusted_inputs: list[str] | None = None,
    imported_memories: Iterable[Mapping[str, object]] | None = None,
    imported_from: str = "",
    commit: str = "",
) -> dict[str, object]:
    """Persist proposal-only session notes under raw/memory-captures.

    `imported_memories` are whole records another agent kept in its own
    memory store; they are written as they are, and review proposes each
    one exactly instead of mining the notes.

    `proposal_text` records exactly which turns memory is mined from (the
    user's own turns), so accept-time re-mining reads the same words the
    hook did — never the assistant's prose. `decision_trail` records why
    proposals were kept or dropped, so the pipeline is reviewable.
    """
    root = root.expanduser().resolve()
    original_notes = text.strip()
    if not original_notes:
        raise ValueError("session capture input is required")
    # The warning is computed from what was said; the file stores the
    # redacted text. A capture that warns about a key and then writes the
    # key to disk verbatim has already leaked it.
    secret_warnings = secret_value_warnings(original_notes)
    password_hits = 0

    def redact(value: str) -> str:
        # Every section written to disk gets both redactions: the Proposal
        # Source kept "the password is Zk9#mango42" verbatim under a
        # frontmatter line claiming it had been redacted.
        nonlocal password_hits
        value, labels, _ = redact_secret_values(value)
        secret_warnings.extend(label for label in labels if label not in secret_warnings)
        value, count = redact_password_values(value)
        password_hits += count
        return value

    notes = redact(original_notes)
    source_value = " ".join(str(source or "").split()) or default_source  # a label: one line
    source_value = redact(source_value)
    captured_at = timestamp or utc_timestamp()
    project_name = normalize_project(project)
    # Agents without a session-end hook end through the CLI or MCP from the
    # project's checkout: pin those too, when this is that project's checkout.
    # An import was true wherever it was kept, not at this checkout.
    if not parse_pin(commit) and project_name and not imported_from and imported_memories is None \
            and source_type != "import":
        commit = _project_commit_pin(project_name)
    capture_name = capture_title(
        notes,
        source_value,
        title,
        default_source=default_source,
        path_source=path_source,
    )
    capture_name = redact(capture_name)
    capture_dir = root / "raw" / "memory-captures"
    capture_dir.mkdir(parents=True, exist_ok=True)
    conversation = str(conversation_id or "").strip()
    # One capture per conversation: a session-end for a conversation that is
    # already waiting in the inbox refreshes that file (newer transcript,
    # newer proposals) instead of stacking a near-duplicate next to it.
    refreshed_capture = find_conversation_capture(root, conversation) if conversation else None
    capture_path = refreshed_capture or capture_filename(captured_at, capture_name, capture_dir)
    # Proposal source: the user's own turns, redacted, so accept-time mining
    # reads exactly what the hook mined — not the assistant's prose beneath.
    mined = (proposal_text or "").strip()
    mined_section = ""
    if mined:
        mined_section = ("\n## Proposal Source\n\nMemory is mined only from these (the user's own turns):\n\n"
                         f"{_embedded(redact(mined))}\n")

    imported_section = ""
    if imported_memories is not None:
        records = [
            {key: redact(value) if isinstance(value, str) else value for key, value in dict(item).items()}
            for item in imported_memories
        ]
        payload = json.dumps({"agent": imported_from or "another agent", "memories": records},
                             indent=2, ensure_ascii=False)
        imported_section = (
            "\n## Imported Memories\n\n"
            f"Each record below is one proposal, as {imported_from or 'the agent'} wrote it:\n\n"
            f"```json\n{payload}\n```\n"
        )

    trail_section = ""
    if decision_trail:
        safe_lines = [f"- {' '.join(redact(str(line)).split())}" for line in decision_trail]
        trail_section = "\n## How Link Read This Session\n\n" + "\n".join(safe_lines) + "\n"

    if password_hits and "password in prose" not in secret_warnings:
        secret_warnings.append("password in prose")
    project_line = f'project: "{frontmatter_string(project_name)}"\n' if project_name else ""
    conversation_line = f'conversation: "{frontmatter_string(conversation)}"\n' if conversation else ""
    # Remember what was redacted so the inbox still says "this session
    # contained a key - rotate it", after the value itself is gone.
    redacted_line = (f'redacted_secrets: "{frontmatter_string(", ".join(secret_warnings))}"\n'
                     if secret_warnings else "")
    # The session read outside content (web pages, other MCP servers): its
    # proposals may carry words the user never said, so review says so.
    outside = sorted({str(item) for item in untrusted_inputs or [] if str(item) in {"web", "mcp"}})
    redacted_line += f'untrusted_inputs: "{", ".join(outside)}"\n' if outside else ""
    # The commit the session's code was at: what its proposals were true at.
    redacted_line += f'commit: "{frontmatter_string(commit)}"\n' if parse_pin(commit) else ""

    atomic_write_text(
        capture_path,
        f"""---
title: "{frontmatter_string(capture_name)}"
source_type: {source_type}
date_captured: "{captured_at}"
{project_line}{conversation_line}{redacted_line}---

# {capture_name}

Captured locally for Link memory review. This raw note is proposal-only until the user approves durable memories.

## Source Input

{_embedded(source_value)}
{trail_section}{mined_section}{imported_section}
## Notes

{_embedded(notes)}
""",
    )
    return {
        "path": capture_path.relative_to(root).as_posix(),
        "absolute_path": str(capture_path),
        "source": source_value,
        "title": capture_name,
        "project": project_name,
        "timestamp": captured_at,
        "secret_warnings": secret_warnings,
        "conversation": conversation,
        "refreshed": refreshed_capture is not None,
    }


_SECTION_HEADING_RE = re.compile(r"^(\\*)(?=##[ \t])", re.MULTILINE)
_ESCAPED_HEADING_RE = re.compile(r"^\\(\\*)(?=##[ \t])", re.MULTILINE)


def _embedded(text: str) -> str:
    """Someone's words, safe to put inside a capture file.

    A capture is split at its `## ` headings, and a message can hold one of
    its own: everything you said after "## Background" was lost, and an
    agent's reply holding "## Imported Memories" was read as a suggestion
    you had been quoted on. A bare carriage return is a line break to whoever
    reads the file back, so it is one here too, before headings are looked for.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _SECTION_HEADING_RE.sub(r"\\\1", text)


def _capture_section(body: str, heading: str) -> str | None:
    """One of the sections Link writes above the notes; never one the notes contain."""
    notes = re.search(r"^## Notes[ \t]*$", body, flags=re.MULTILINE)
    head = body[:notes.start()] if notes else body
    match = re.search(rf"^## {re.escape(heading)}[ \t]*$(.*?)(?=^## |\Z)", head, flags=re.MULTILINE | re.DOTALL)
    return _ESCAPED_HEADING_RE.sub(r"\1", match.group(1).strip()) if match else None


def resolve_capture_file(root: Path, capture: str, *, max_len: int | None = None) -> Path | None:
    """Resolve a user-provided raw capture path without escaping the Link root."""
    raw = str(capture or "").strip()
    if max_len is not None:
        raw = raw[:max_len]
    if not raw:
        return None

    given_root = root.expanduser().absolute()
    root = root.expanduser().resolve()
    capture_dirs = {base / "raw" / "memory-captures" for base in (given_root, root)}
    # The capture directory itself must be real: with
    # raw/memory-captures -> ../wiki/memories a bare page name used to
    # resolve to (and delete) a memory.
    if (root / "raw").is_symlink() or (root / "raw" / "memory-captures").is_symlink():
        return None
    real_capture_dir = (root / "raw" / "memory-captures").resolve()

    raw_path = Path(raw).expanduser()
    candidates = [raw_path]
    if not raw_path.is_absolute():
        candidates = [
            root / raw,
            root / "raw" / "memory-captures" / raw,
            root / "raw" / "memory-captures" / f"{raw}.md",
        ]

    for candidate in candidates:
        # Only a real capture file qualifies: it must sit inside
        # raw/memory-captures (not merely inside the workspace — delete
        # accepted wiki/memories/<page>.md), be a .md file that is not a
        # dotfile, and no component below the capture dir may be a symlink
        # (one can point at a memory page or any file under the root).
        lexical = Path(os.path.normpath(candidate))
        relative: Path | None = None
        base: Path | None = None
        for capture_dir in capture_dirs:
            try:
                relative = lexical.relative_to(capture_dir)
                base = capture_dir
                break
            except ValueError:
                continue
        if relative is None or base is None or not relative.parts:
            continue
        if any(part.startswith(".") for part in relative.parts) or lexical.suffix != ".md":
            continue
        current = base
        linked = False
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                linked = True
                break
        if linked:
            continue
        try:
            resolved = lexical.resolve()
        except OSError:
            continue
        if not resolved.is_file():
            continue
        try:
            resolved.relative_to(real_capture_dir)
        except ValueError:
            continue
        return resolved
    return None


def capture_notes_from_markdown(text: str) -> tuple[dict[str, object], str]:
    """Return capture frontmatter and the `## Notes` body when present."""
    meta, body = parse_frontmatter(text)
    # The last section Link writes: a heading further down is the notes' own.
    match = re.search(r"^## Notes[ \t]*$(.*)\Z", body, flags=re.MULTILINE | re.DOTALL)
    notes = _ESCAPED_HEADING_RE.sub(r"\1", match.group(1).strip()) if match else body.strip()
    return meta, notes


def capture_imported_memories(text: str) -> tuple[str, list[dict[str, object]]] | None:
    """The agent and the whole records of an import capture, or None.

    An import capture whose record block cannot be read yields no records
    rather than falling back to mining its notes: proposing pieces of
    records would put words in front of the person that no agent wrote.
    """
    _, body = parse_frontmatter(text)
    section = _capture_section(body, "Imported Memories")
    if section is None:
        return None
    block = re.search(r"```json\s*\n(.*?)\n```", section, flags=re.DOTALL)
    try:
        data = json.loads(block.group(1)) if block else {}
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    memories = data.get("memories")
    items = [dict(item) for item in memories if isinstance(item, dict)] if isinstance(memories, list) else []
    return str(data.get("agent") or "another agent"), items


def mine_capture_proposals(
    text: str,
    *,
    mine: Callable[[str, bool], dict[str, object]],
    records: Iterable[Mapping[str, object]] = (),
    source: str = "",
    limit: int = 200,
    exclude_fingerprints: Collection[str] = (),
    command_target: str | Path = ".",
) -> dict[str, object]:
    """Every proposal a saved capture offers, read the one way.

    Preview, accept, dismissal and inbox clean-up all call this, so the
    proposal numbered 2 in the inbox is the proposal 2 that accept saves.
    Imported records are proposed whole; anything else is mined, from the
    user's own turns when the capture kept them, by `mine(text, curated)`.
    """
    imported = capture_imported_memories(text)
    if imported is not None:
        agent, items = imported
        return imported_memory_proposals(
            items, records, source=source, agent=agent, limit=limit,
            exclude_fingerprints=exclude_fingerprints, command_target=command_target,
        )
    meta, notes = capture_notes_from_markdown(text)
    mining_text = capture_proposal_source(text) or notes
    curated = str(meta.get("source_type") or "").strip().lower() == "import"
    return mine(mining_text, curated)


def capture_proposal_fingerprint(text: str, memory: str) -> str:
    """The identity a capture's proposal is dismissed and deduplicated by."""
    if capture_imported_memories(text) is not None:
        return imported_memory_fingerprint(memory)
    return proposal_fingerprint(memory)


def capture_proposal_source(text: str) -> str | None:
    """Return the `## Proposal Source` body (user turns) when present.

    Accept-time mining reads this instead of the full notes so the
    assistant's prose is never re-attributed as the user's preference.
    """
    _, body = parse_frontmatter(text)
    section = _capture_section(body, "Proposal Source")
    if section is None:
        return None
    # Drop the leading explanatory sentence Link writes above the turns.
    section = re.sub(
        r"^Memory is mined only from these \(the user's own turns\):\s*",
        "", section,
    ).strip()
    return section or None


def capture_decision_trail(text: str) -> list[str]:
    """Return the `## How Link Read This Session` bullet lines when present."""
    _, body = parse_frontmatter(text)
    section = _capture_section(body, "How Link Read This Session")
    if section is None:
        return []
    return [
        line.lstrip("- ").strip()
        for line in section.splitlines()
        if line.strip().startswith("-")
    ]


def _no_embedding(_texts: list[str]) -> list[list[float]]:
    return []


def contradicting_proposal(
    proposal: Mapping[str, object], others: Iterable[Mapping[str, object]], *, project: str = "",
) -> str:
    """The title of another proposal in the same capture that says the opposite, or ""."""
    pretend = [
        {"name": f"proposal-{position}", "title": other.get("title"), "tldr": other.get("memory"), "status": "active",
         "memory_type": other.get("memory_type"), "scope": other.get("scope"), "project": other.get("project") or project}
        for position, other in enumerate(others) if other is not proposal
    ]
    found = memory_conflict_candidates(
        pretend, str(proposal.get("memory") or ""), str(proposal.get("title") or "") or None,
        str(proposal.get("memory_type") or "note"), str(proposal.get("scope") or "user"),
        project=str(proposal.get("project") or project or ""), limit=1, embedder=_no_embedding,
    )
    return str(found[0].get("title") or "") if found else ""


def proposal_attention(
    proposal: Mapping[str, object],
    *,
    records: Iterable[Mapping[str, object]],
    meta: Mapping[str, object],
    mined_from_user_turns: bool,
    project: str = "",
    others: Iterable[Mapping[str, object]] = (),
) -> list[dict[str, str]]:
    """Why a proposal deserves a real look before it is accepted.

    Approval only protects anything while people read what they approve. So
    the proposals that can do harm are named, and the rest are routine: a
    routine proposal is something you said, in words that make it a standing
    rule, that contradicts nothing you have already approved and nothing else
    in the same session. Accepting routine ones in one go still saves nothing
    you did not click on; it just keeps the reading for the ones that need it.

    Lexical checks only, no model load: the inbox reads this on every refresh.
    """
    reasons: list[dict[str, str]] = []
    memory = str(proposal.get("memory") or "")
    title = str(proposal.get("title") or "")
    labels = proposal.get("injection_warnings")
    injection = [str(label) for label in labels] if isinstance(labels, list) and labels \
        else injected_instruction_warnings(f"{title}\n{memory}")
    if injection:
        reasons.append({"kind": "injection",
                        "detail": "reads like an injected instruction: " + ", ".join(injection)})
    text = f"{title}\n{memory}"
    if "[redacted-secret]" in text or secret_value_warnings(text):
        # A memory with a hole where a secret was is rarely the memory meant.
        reasons.append({"kind": "secret",
                        "detail": "had a secret-looking value, now redacted: check it still says something"})
    origin = str(proposal.get("origin") or "").strip()
    if origin:
        reasons.append({"kind": "read", "detail": f"from {origin}, not something you said"})
    elif str(meta.get("source_type") or "").strip().lower() == "import":
        reasons.append({"kind": "read", "detail": "from an imported file, not something you said"})
    elif not mined_from_user_turns:
        # Notes an agent wrote about the session ("the user prefers ..."), or
        # a transcript saved whole: nothing shows these are your own words.
        untrusted = str(meta.get("untrusted_inputs") or "").strip()
        reasons.append({"kind": "read", "detail":
                        f"the session read {untrusted} content and this may be from it" if untrusted
                        else "from session notes, not from messages you typed"})
    quote = str(proposal.get("quote") or "")
    if quote and not proposal.get("quote_found"):
        reasons.append({"kind": "unchecked", "detail": "your agent says you said this; Link could not check it"})
    elif quote:
        # Even word for word: a true fragment can say what the whole did not.
        reasons.append({"kind": "worded", "detail": "suggested by your agent: check it says what you meant"})
    if not reasons:
        if str(proposal.get("memory_type") or "") == "procedure":
            reasons.append({"kind": "unsure", "detail": "steps found in the session: check they are a recipe you reuse"})
        elif not states_standing_rule(memory):
            reasons.append({"kind": "unsure", "detail": "may be about one moment, not a rule to keep"})
    conflicts = memory_conflict_candidates(
        records, memory, title or None,
        str(proposal.get("memory_type") or "note"),
        str(proposal.get("scope") or "user"),
        project=str(proposal.get("project") or project or ""),
        limit=1, embedder=_no_embedding,
    )
    if conflicts:
        other = conflicts[0]
        reasons.append({"kind": "conflict",
                        "detail": f"contradicts \u201c{other.get('title') or other.get('name')}\u201d",
                        "memory": str(other.get("name") or "")})
    # You said one thing, then the other: which you meant is not a guess to make.
    other_title = contradicting_proposal(proposal, others, project=project)
    if other_title:
        reasons.append({"kind": "conflict", "detail": f"the same session also says \u201c{other_title}\u201d"})
    return reasons


def capture_proposal_selection(
    root: Path,
    capture: str,
    *,
    index: int = 1,
    project: str | None = None,
    default_project: str = "",
    propose_memories: CaptureProposalBuilder,
    max_capture_len: int | None = None,
) -> dict[str, object]:
    """Resolve a raw capture and return the selected proposal plus context."""
    try:
        proposal_index = int(index)
    except (TypeError, ValueError):
        raise ValueError("proposal index must be an integer")
    if proposal_index < 1:
        raise ValueError("proposal index must be 1 or greater")

    root = root.expanduser().resolve()
    capture_path = resolve_capture_file(root, capture, max_len=max_capture_len)
    if capture_path is None:
        raise ValueError(f"capture not found: {str(capture or '').strip()[:max_capture_len] if max_capture_len else capture}")

    raw_text = capture_path.read_text(encoding="utf-8", errors="replace")
    meta, notes = capture_notes_from_markdown(raw_text)
    if not notes:
        raise ValueError("capture has no notes")

    rel_path = capture_path.relative_to(root).as_posix()
    project_name = normalize_project(project or str(meta.get("project") or "") or default_project)
    # Mine from the user's own turns when the capture recorded them, so accept
    # never re-attributes the assistant's prose. Fall back to full notes for
    # older captures written before proposal-source provenance existed.
    # Imported captures mine in curated mode: the source was a deliberate
    # instruction file, so chat-junk heuristics do not apply to it. Records
    # imported from another agent's store are proposed whole.
    proposals = mine_capture_proposals(
        raw_text,
        mine=lambda mining_text, curated: propose_memories(
            mining_text,
            rel_path,
            max(1, min(max(proposal_index, 10), 50)),
            project_name,
            curated,
        ),
        source=rel_path,
        exclude_fingerprints=set(load_dismissed_fingerprints(root)),
    )
    proposal_items = proposals.get("proposals")
    if not isinstance(proposal_items, list):
        proposal_items = []
    if proposal_index > len(proposal_items):
        raise ValueError(f"capture has {len(proposal_items)} proposal(s); index {proposal_index} is unavailable")
    proposal = proposal_items[proposal_index - 1]
    if not isinstance(proposal, dict):
        raise ValueError(f"capture proposal {proposal_index} is invalid")
    return {
        "capture_path": capture_path,
        "capture": rel_path,
        "proposal_index": proposal_index,
        "project": project_name,
        "meta": meta,
        "notes": notes,
        "proposals": proposals,
        "proposal": proposal,
    }


def capture_accept_memory_args(
    selection: Mapping[str, object],
    *,
    title: str | None = None,
    memory_type: str | None = None,
    scope: str | None = None,
    visibility: str | None = None,
    tags: str | None = None,
) -> dict[str, object]:
    """Build write_memory_page arguments for an accepted capture proposal."""
    proposal = selection.get("proposal")
    if not isinstance(proposal, Mapping):
        raise ValueError("capture proposal is invalid")
    # A record imported from another agent's store names its own project
    # (the repository that agent fenced it to); a mined proposal carries the
    # capture's project, which is the selection's.
    project_name = str(proposal.get("project") or selection.get("project") or "")
    chosen_scope = str(scope or proposal.get("scope") or "user")
    return {
        "text": str(proposal.get("memory") or ""),
        "title": title or str(proposal.get("title") or "Memory"),
        "memory_type": memory_type or str(proposal.get("memory_type") or "note"),
        "scope": chosen_scope,
        "visibility": visibility or str(proposal.get("visibility") or ""),
        "tags": tags,
        # The capture is cleared once handled; the record it came from is
        # what still says where an imported memory was first written.
        "source": " \u00b7 ".join(part for part in (
            str(selection.get("capture") or ""),
            " rev ".join(part for part in (str(proposal.get("origin") or ""),
                                           str(proposal.get("revision") or "")) if part),
        ) if part),
        "project": project_name if chosen_scope == "project" else "",
        "trigger": str(proposal.get("trigger") or "") or None,
        "context": str(proposal.get("context") or "") or None,
    }


EVIDENCE_LIMIT = 400


def memory_provenance(selection: Mapping[str, object], *, home: Path | None = None) -> dict[str, str]:
    """What an accepted proposal should remember about where it came from.

    `evidence` is the sentence as it was said or written. It is kept when
    mining reworded it ("I prefer" became "User prefers"), because the
    capture is deleted once handled and the memory is then the only place
    the original words can live, and for a line imported from a file, so
    the line can be looked for there later. `origin` names where an import
    came from: another agent's record, or a file.

    Evidence is saved but no reviewer sees it, so a sentence carrying an
    injected instruction or a secret is never kept as evidence.
    """
    proposal = selection.get("proposal")
    if not isinstance(proposal, Mapping):
        return {}
    meta = selection.get("meta")
    meta = meta if isinstance(meta, Mapping) else {}
    fields: dict[str, str] = {}
    origin = str(proposal.get("origin") or "").strip()
    if origin:
        fields["origin"] = origin
        if str(proposal.get("revision") or "").strip():
            fields["origin_revision"] = str(proposal.get("revision")).strip()
    elif str(meta.get("source_type") or "").strip().lower() == "import":
        # write_session_capture records "import:<kind> · <path>" under
        # "## Source Input".
        capture_path = selection.get("capture_path")
        try:
            capture_text = capture_path.read_text(encoding="utf-8", errors="replace") \
                if isinstance(capture_path, Path) else ""
        except OSError:
            capture_text = ""
        recorded = re.search(r"^## Source Input\s*\n+(import:[^\n]+)$", capture_text, flags=re.MULTILINE)
        _kind, _sep, path = (recorded.group(1) if recorded else "").partition(" \u00b7 ")
        path = path.strip()
        if path:
            try:
                relative = Path(path).expanduser().resolve().relative_to((home or Path.home()).resolve())
                path = "~/" + relative.as_posix()
            except (OSError, ValueError):
                pass
            fields["origin"] = f"file:{path}"
    # Said in a session on that commit: the claim was true there, whenever it
    # is accepted.
    if parse_pin(meta.get("commit")) and not origin:
        fields["commit"] = str(meta.get("commit")).strip()
    evidence = " ".join(str(proposal.get("evidence") or "").split())
    memory = " ".join(str(proposal.get("memory") or "").split())
    unsafe = bool(injected_instruction_warnings(evidence) or secret_value_warnings(evidence)
                  or looks_like_password_note(evidence))
    reworded = evidence.rstrip(".").lower() != memory.rstrip(".").lower()
    if evidence and not unsafe and len(evidence) <= EVIDENCE_LIMIT and (
            reworded or fields.get("origin", "").startswith("file:")):
        fields["evidence"] = evidence
    return fields


def record_memory_provenance(root: Path, memory_path: str, selection: Mapping[str, object]) -> dict[str, str]:
    """Write an accepted proposal's provenance into the memory it became."""
    fields = memory_provenance(selection)
    path = root / memory_path
    if not fields or not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    atomic_write_text(path, update_frontmatter_fields(
        text, {key: f'"{frontmatter_string(value)}"' for key, value in fields.items()}))
    return fields


def capture_accept_payload(selection: Mapping[str, object], result: Mapping[str, object]) -> dict[str, object]:
    """Build the public accept-capture payload from selection and write result."""
    proposal = selection.get("proposal")
    if not isinstance(proposal, Mapping):
        raise ValueError("capture proposal is invalid")
    return {
        "accepted": bool(result.get("created")),
        "capture": str(selection.get("capture") or ""),
        "proposal_index": selection.get("proposal_index"),
        "project": str(result.get("project") or proposal.get("project") or ""),
        "proposal": proposal,
        "result": dict(result),
    }


def redact_capture_file(
    root: Path,
    capture: str,
    *,
    replacement: str = "[redacted-secret]",
    max_capture_len: int | None = None,
) -> dict[str, object]:
    """Redact secret-looking values from a saved raw capture.

    The replacement lands among words kept as the person's own, and an agent
    can choose it, so it is a marker, never a sentence or a line break.
    """
    if not re.fullmatch(r"\S{1,40}", replacement):
        raise ValueError("the replacement must be one word of at most 40 characters, such as [redacted-secret]")
    root = root.expanduser().resolve()
    capture_path = resolve_capture_file(root, capture, max_len=max_capture_len)
    if capture_path is None:
        label = str(capture or "").strip()
        if max_capture_len is not None:
            label = label[:max_capture_len]
        raise ValueError(f"capture not found: {label}")

    original = capture_path.read_text(encoding="utf-8", errors="replace")
    redacted, labels, replacement_count = redact_secret_values(original, replacement=replacement)
    rel_path = capture_path.relative_to(root).as_posix()
    if replacement_count:
        atomic_write_text(capture_path, redacted)
    return {
        "redacted": bool(replacement_count),
        "path": rel_path,
        "labels": labels,
        "replacement_count": replacement_count,
    }


def delete_capture_file(
    root: Path,
    capture: str,
    *,
    confirm: bool = False,
    max_capture_len: int | None = None,
    record_dismissals: bool = True,
) -> dict[str, object]:
    """Delete a saved raw capture only after explicit confirmation.

    A confirmed delete is the user declining the capture's proposals, so the
    proposal fingerprints are recorded as dismissed — the same claims won't
    re-enter the inbox from the next session of the same conversation.
    (`record_dismissals=False` is for dedup cleanup, where the surviving
    duplicate must stay proposable.)
    """
    root = root.expanduser().resolve()
    capture_path = resolve_capture_file(root, capture, max_len=max_capture_len)
    if capture_path is None:
        label = str(capture or "").strip()
        if max_capture_len is not None:
            label = label[:max_capture_len]
        raise ValueError(f"capture not found: {label}")

    rel_path = capture_path.relative_to(root).as_posix()
    payload = {
        "deleted": False,
        "path": rel_path,
        "confirmation_required": not confirm,
        "dismissed_count": 0,
    }
    if not confirm:
        return payload

    if record_dismissals:
        try:
            text = capture_path.read_text(encoding="utf-8", errors="replace")
            meta, _ = parse_frontmatter(text)
            mined = mine_capture_proposals(
                text,
                mine=lambda mining_text, curated: propose_memories_from_text(
                    mining_text or "", [], limit=CAPTURE_FINGERPRINT_LIMIT,
                    project=normalize_project(str(meta.get("project") or "")), curated=curated,
                ),
            )
            proposals = mined.get("proposals")
            items: list[object] = proposals if isinstance(proposals, list) else []
            memories = [
                str(item.get("memory") or "")
                for item in items
                if isinstance(item, dict)
            ]
            payload["dismissed_count"] = record_dismissed_proposals(
                root, memories,
                fingerprint=lambda memory: capture_proposal_fingerprint(text, memory),
            )
        except OSError:
            pass

    capture_path.unlink()
    payload["deleted"] = True
    payload["confirmation_required"] = False
    return payload


def dedup_pending_captures(
    root: Path,
    *,
    accepted_fingerprints: Collection[str] = (),
    apply: bool = False,
) -> dict[str, object]:
    """Collapse the review inbox: drop captures that offer nothing new.

    Walks pending captures newest-first (the newest copy of a conversation
    carries the longest transcript, so it survives). A capture is removable
    when everything it would propose is already covered — by a newer pending
    capture, an accepted memory, or the dismissed ledger — or when it
    proposes nothing at all. Dry-run by default; removed duplicates are NOT
    added to the dismissed ledger, because the surviving copy must stay
    proposable.
    """
    root = root.expanduser().resolve()
    capture_dir = root / "raw" / "memory-captures"
    covered: set[str] = set(accepted_fingerprints)
    covered.update(load_dismissed_fingerprints(root))
    kept: list[dict[str, object]] = []
    removable: list[dict[str, object]] = []
    entries: list[tuple[str, Path, str, str]] = []
    if capture_dir.exists():
        for path in capture_dir.rglob("*.md"):
            if path.name.startswith("."):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            meta, _ = parse_frontmatter(text)
            entries.append((str(meta.get("date_captured") or ""), path, text,
                            normalize_project(str(meta.get("project") or ""))))
    entries.sort(key=lambda item: (item[0], item[1].as_posix()), reverse=True)
    for _, path, text, project_name in entries:
        rel = path.relative_to(root).as_posix()
        fingerprints = capture_proposal_fingerprints(text, project=project_name)
        if not fingerprints:
            removable.append({"path": rel, "reason": "no_proposals"})
            continue
        fresh = fingerprints - covered
        if not fresh:
            removable.append({"path": rel, "reason": "all_duplicates"})
            continue
        covered.update(fingerprints)
        kept.append({"path": rel, "fresh_proposals": len(fresh)})
    removed: list[str] = []
    if apply:
        for item in removable:
            target = root / str(item["path"])
            try:
                target.unlink()
                removed.append(str(item["path"]))
            except OSError:
                continue
    return {
        "applied": apply,
        "kept": kept,
        "removable": removable,
        "removed": removed,
        "kept_count": len(kept),
        "removable_count": len(removable),
    }


def cli_capture_commands(rel_path: str, command_target: str | Path = ".") -> dict[str, str]:
    return {
        "accept": display_command(["lnk", "accept-capture", str(rel_path), str(command_target), "--index", "1"]),
        "accept_routine": display_command(["lnk", "accept-capture", str(rel_path), str(command_target), "--routine"]),
        "redact": display_command(["lnk", "redact-capture", str(rel_path), str(command_target)]),
        "delete": display_command(["lnk", "delete-capture", str(rel_path), str(command_target), "--confirm"]),
    }


def mcp_capture_commands(rel_path: str) -> dict[str, str]:
    return {
        "accept": f'accept_capture(capture="{rel_path}", index=1)',
        "redact": f'redact_capture(capture="{rel_path}")',
        "delete": f'delete_capture(capture="{rel_path}", confirm=true)',
    }


def capture_records(
    root: Path,
    limit: int = 20,
    project: str | None = None,
    commands_for: CaptureCommands | None = None,
    *,
    read_warnings: list[dict[str, str]] | None = None,
    proposal_limit: int = 3,
) -> list[dict[str, object]]:
    root = root.expanduser().resolve()
    capture_dir = root / "raw" / "memory-captures"
    if not capture_dir.exists():
        return []
    project_name = normalize_project(project)
    command_builder = commands_for or cli_capture_commands
    dismissed = set(load_dismissed_fingerprints(root))
    # What is already memory, so a proposal accepted earlier from a capture
    # shows as saved instead of looking like it still waits.
    saved_memories = list(memory_records(root / "wiki")) if (root / "wiki").is_dir() else []
    saved_fingerprints = {
        proposal_fingerprint(str(record.get("tldr") or record.get("snippet") or ""))
        for record in saved_memories
    }
    records: list[dict[str, object]] = []
    for path in sorted(capture_dir.rglob("*.md")):
        if path.name.startswith("."):
            continue
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            stat = path.stat()
        except OSError as exc:
            if read_warnings is not None:
                read_warnings.append({
                    "capture": rel,
                    "error": str(exc) or exc.__class__.__name__,
                })
            continue
        meta, notes = capture_notes_from_markdown(text)
        capture_project = normalize_project(str(meta.get("project") or ""))
        if project_name and capture_project and capture_project != project_name:
            continue
        warnings = secret_value_warnings(text)
        for label in str(meta.get("redacted_secrets") or "").split(","):
            label = label.strip()
            if label and label not in warnings:
                warnings.append(label)
        injection_warnings = injected_instruction_warnings(text)
        # An imported capture stores records as JSON, where escaping can hide
        # a line-anchored shape; read the records as written, and name each
        # one accept --all will hold back.
        imported = capture_imported_memories(text)
        held_imports: list[dict[str, object]] = []
        for position, item in enumerate(imported[1] if imported else [], start=1):
            labels = injected_instruction_warnings(f"{item.get('title') or ''}\n{item.get('memory') or ''}")
            injection_warnings.extend(label for label in labels if label not in injection_warnings)
            if labels:
                held_imports.append({"title": str(item.get("title") or ""), "labels": labels})
        safe_notes, _, _ = redact_secret_values(notes)
        # What Accept will actually save: mine from the user's own turns
        # (proposal source) the same way accept-capture does, so the preview
        # matches the outcome and never surfaces the assistant's prose.
        # Dismissed proposals stay hidden here for the same reason: accept
        # excludes them, so showing them would desync preview from outcome.
        # Imported captures preview in curated mode, mirroring accept — a
        # chat-mode preview of a curated file would hide most of what
        # accept can actually save.
        # Mined in full, previewed up to the cap: the count is what the
        # capture offers, not how many the preview happens to show. Numbers
        # match accept --index (accept mines at least ten deep).
        preview_cap = max(1, min(int(proposal_limit or 3), 50))
        mined = mine_capture_proposals(
            text,
            mine=lambda mining_text, curated: propose_memories_from_text(
                mining_text, [], source=rel, limit=50,
                exclude_fingerprints=dismissed, curated=curated,
            ),
            source=rel, exclude_fingerprints=dismissed,
        )
        proposals_obj = mined.get("proposals")
        proposal_items: list[object] = proposals_obj if isinstance(proposals_obj, list) else []
        proposal_previews: list[dict[str, object]] = []
        saved_count = 0
        routine_count = 0
        saved_titles: set[str] = set()
        from_user = capture_proposal_source(text) is not None
        for position, proposal in enumerate(proposal_items, start=1):
            if not isinstance(proposal, dict):
                continue
            saved = capture_proposal_fingerprint(text, str(proposal.get("memory") or "")) in saved_fingerprints
            saved_count += saved
            if saved:
                saved_titles.add(str(proposal.get("title") or ""))
            attention = [] if saved else proposal_attention(
                proposal, records=saved_memories, meta=meta,
                mined_from_user_turns=from_user, project=capture_project,
                others=[item for item in proposal_items if isinstance(item, dict)],
            )
            routine_count += not saved and not attention
            if position > preview_cap:
                continue
            preview_text, _, _ = redact_secret_values(str(proposal.get("memory") or ""))
            proposal_previews.append({
                "index": position,
                "saved": saved,
                "title": str(proposal.get("title") or ""),
                "memory": preview_text[:240],
                "memory_type": str(proposal.get("memory_type") or ""),
                "confidence": str(proposal.get("confidence") or ""),
                "injection_warnings": injected_instruction_warnings(
                    f"{proposal.get('title') or ''}\n{proposal.get('memory') or ''}"),
                "attention": attention,
                **({"quote": redact_secret_values(str(proposal["quote"]))[0][:400],
                    "quote_found": bool(proposal.get("quote_found"))} if proposal.get("quote") else {}),
            })
        # One accepted by --index is no longer held back from anything.
        held_imports = [item for item in held_imports if item["title"] not in saved_titles]
        records.append({
            "path": rel,
            "title": str(meta.get("title") or path.stem),
            "project": capture_project,
            "date_captured": str(meta.get("date_captured") or ""),
            "size_bytes": stat.st_size,
            "secret_warnings": warnings,
            "warning_count": len(warnings),
            "injection_warnings": injection_warnings,
            "held_imports": held_imports,
            "snippet": re.sub(r"\s+", " ", safe_notes).strip()[:180],
            "proposal_count": len(proposal_items),
            "saved_count": saved_count,
            "remaining_count": len(proposal_items) - saved_count,
            # Unsaved proposals that you said and that contradict nothing:
            # `accept-capture --routine` takes exactly these.
            "routine_count": routine_count,
            "proposals": proposal_previews,
            "decision_trail": capture_decision_trail(text),
            "untrusted_inputs": [part.strip() for part in str(meta.get("untrusted_inputs") or "").split(",")
                                 if part.strip()],
            "mined_from_user_turns": from_user,
            # Written by the session-end hook, not saved by the person.
            "automatic": bool(str(meta.get("conversation") or "").strip()),
            "commands": command_builder(rel),
        })
    records.sort(key=lambda item: (str(item["date_captured"]), str(item["path"])), reverse=True)
    return records[:max(1, min(limit, 50))]


def capture_inbox(
    root: Path,
    limit: int = 20,
    project: str | None = None,
    commands_for: CaptureCommands | None = None,
    *,
    proposal_limit: int = 3,
) -> dict[str, object]:
    project_name = normalize_project(project)
    read_warnings: list[dict[str, str]] = []
    captures = capture_records(
        root,
        limit=limit,
        project=project_name,
        commands_for=commands_for,
        read_warnings=read_warnings,
        proposal_limit=proposal_limit,
    )
    return {
        "count": len(captures),
        "routine_count": sum(count for capture in captures
                             if isinstance(count := capture.get("routine_count"), int)),
        "warning_count": sum(1 for capture in captures if capture["warning_count"]),
        "read_warning_count": len(read_warnings),
        "read_warnings": read_warnings,
        "project": project_name,
        "captures": captures,
    }


def render_capture_inbox_text(payload: dict[str, object]) -> str:
    """Render human-readable raw capture inbox output."""
    project_name = str(payload.get("project") or "")
    captures_obj = payload.get("captures")
    captures: list[object] = captures_obj if isinstance(captures_obj, list) else []
    warning_count_obj = payload.get("warning_count")
    warning_count = warning_count_obj if isinstance(warning_count_obj, int) else 0
    read_warning_count_obj = payload.get("read_warning_count")
    read_warning_count = read_warning_count_obj if isinstance(read_warning_count_obj, int) else 0
    read_warnings_obj = payload.get("read_warnings")
    read_warnings: list[object] = read_warnings_obj if isinstance(read_warnings_obj, list) else []

    lines = ["Raw capture inbox"]
    if project_name:
        lines.append(f"Project: {project_name}")
    lines.append(
        f"{len(captures)} readable capture{'s' if len(captures) != 1 else ''} · "
        f"{warning_count} with secret-looking warnings · {read_warning_count} read warnings"
    )
    if read_warnings:
        lines.extend(["", "Capture read warnings:"])
        for warning in read_warnings[:20]:
            if isinstance(warning, dict):
                lines.append(f"   {warning.get('capture')}: {warning.get('error')}")
    if not captures:
        lines.extend(["", "No readable saved raw captures."])
        return "\n".join(lines)
    for index, capture in enumerate(captures, start=1):
        if not isinstance(capture, dict):
            continue
        commands_obj = capture.get("commands")
        commands: dict[object, object] = commands_obj if isinstance(commands_obj, dict) else {}
        secret_warnings_obj = capture.get("secret_warnings")
        secret_warnings: list[object] = secret_warnings_obj if isinstance(secret_warnings_obj, list) else []
        lines.extend(["", f"{index}. {capture.get('title')}"])
        lines.append(f"   Path: {capture.get('path')}")
        if capture.get("project"):
            lines.append(f"   Project: {capture.get('project')}")
        if secret_warnings:
            lines.append("   Secret-looking values: " + ", ".join(str(label) for label in secret_warnings))
        injection_obj = capture.get("injection_warnings")
        injection_list: list[object] = injection_obj if isinstance(injection_obj, list) else []
        if injection_list:
            lines.append(
                "   Injection-shaped instructions: "
                + ", ".join(str(label) for label in injection_list)
                + " — verify you actually said this before accepting."
            )
        previews_obj = capture.get("proposals")
        previews: list[object] = previews_obj if isinstance(previews_obj, list) else []
        total = capture.get("proposal_count")
        remaining = capture.get("remaining_count")
        if isinstance(total, int) and isinstance(remaining, int) and total:
            lines.append(f"   Proposals: {remaining} waiting" + (f" · {total - remaining} already saved" if total != remaining else ""))
        for preview in previews:
            if not isinstance(preview, dict):
                continue
            attention_obj = preview.get("attention")
            attention_list = attention_obj if isinstance(attention_obj, list) else []
            details = [str(item.get("detail")) for item in attention_list if isinstance(item, dict)]
            mark = "saved" if preview.get("saved") else ("look first: " + "; ".join(details) if details else "")
            lines.append(f"     {preview.get('index')}. {preview.get('memory')}" + (f"  [{mark}]" if mark else ""))
            if preview.get("quote") and not preview.get("saved"):
                lines.append(f"        You said: \u201c{preview.get('quote')}\u201d" if preview.get("quote_found")
                             else f"        Your agent quotes you, unchecked: \u201c{preview.get('quote')}\u201d")
        if isinstance(total, int) and total > len(previews):
            lines.append(f"     … and {total - len(previews)} more (--proposals {min(total, 50)} lists them)")
        held_obj = capture.get("held_imports")
        held_list: list[object] = held_obj if isinstance(held_obj, list) else []
        if held_list:
            lines.append(f"   Held back from --all ({len(held_list)}), each reads like an injected instruction:")
            for item in held_list[:10]:
                if isinstance(item, dict):
                    lines.append(f"     - {item.get('title')}")
            if len(held_list) > 10:
                lines.append(f"     … and {len(held_list) - 10} more")
        routine = capture.get("routine_count")
        if isinstance(routine, int) and routine and isinstance(remaining, int) and remaining \
                and commands.get("accept_routine"):
            lines.append(f"   Routine: {routine} of {remaining} — your standing rules, and contradict nothing: "
                         f"{commands.get('accept_routine')}")
        if total == 0:
            lines.append("   Nothing in it reads as memory.")
        else:
            lines.append(f"   Accept: {commands.get('accept')}")
        if secret_warnings:
            lines.append(f"   Redact: {commands.get('redact')}")
        lines.append(f"   Delete: {commands.get('delete')}")
    return "\n".join(lines)


def render_accept_capture_text(payload: dict[str, object], *, target: object = ".") -> tuple[int, str]:
    """Render accept-capture text and return the corresponding exit code."""
    if not payload.get("accepted"):
        result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        duplicate_candidates = result.get("duplicate_candidates") or result.get("candidates")
        if isinstance(duplicate_candidates, list) and duplicate_candidates:
            first = duplicate_candidates[0]
            if isinstance(first, dict):
                return 1, f"Duplicate candidate: {first.get('title')} ({first.get('path')})"
        conflict_candidates = result.get("conflict_candidates")
        if isinstance(conflict_candidates, list) and conflict_candidates:
            first = conflict_candidates[0]
            if isinstance(first, dict):
                lines = [f"Contradicts a memory you approved: {first.get('title')} ({first.get('path')})"]
                if len(conflict_candidates) == 1:
                    lines.append("  Replace the old one (archived, with a pointer to this):  add --replace")
                lines.append("  Keep both live:  add --allow-conflict")
                return 1, "\n".join(lines)
        return 1, "Capture proposal was not accepted."

    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    lines = [
        "Capture proposal accepted",
        f"Capture: {payload.get('capture')}",
        f"Proposal: {payload.get('proposal_index')}",
        f"Memory: {result.get('path')}",
    ]
    if result.get("project"):
        lines.append(f"Project: {result.get('project')}")
    if payload.get("replaced"):
        lines.append(f"Replaced: {payload.get('replaced')} (archived, with a pointer to this memory)")
    if payload.get("capture_cleared"):
        lines.append("Capture cleared from the inbox — nothing left to review in it.")
    if payload.get("reviewed"):
        lines.extend(["", "Reviewed — accepting it was your review, so there is no second step."])
    else:
        lines.extend(["", "Waiting for your review before agents trust it:",
                      f"  {display_command(['lnk', 'review-memory', str(result.get('name')), str(target)])}"])
    return 0, "\n".join(lines)


def render_redact_capture_text(payload: dict[str, object]) -> str:
    """Render redact-capture CLI output."""
    if payload.get("redacted"):
        labels_obj = payload.get("labels")
        labels: list[object] = labels_obj if isinstance(labels_obj, list) else []
        return "\n".join([
            "Capture redacted",
            f"Path: {payload.get('path')}",
            "Labels: " + ", ".join(str(label) for label in labels),
            f"Replacement count: {payload.get('replacement_count', 0)}",
        ])
    return "\n".join([
        "No secret-looking values found.",
        f"Path: {payload.get('path')}",
    ])


def render_delete_capture_text(payload: dict[str, object], *, target: object = ".") -> tuple[int, str]:
    """Render delete-capture CLI output and return the corresponding exit code."""
    path = str(payload.get("path") or "")
    if payload.get("confirmation_required"):
        return 1, "\n".join([
            "Confirmation required.",
            f"Run: {_shell_words('python3', 'link.py', 'delete-capture', path, target, '--confirm')}",
        ])
    if payload.get("deleted"):
        return 0, "\n".join([
            "Capture deleted",
            f"Path: {path}",
        ])
    return 1, "\n".join([
        "Capture was not deleted.",
        f"Path: {path}",
    ])


def render_capture_session_text(payload: dict[str, object]) -> str:
    """Render capture-session CLI output."""
    proposals = payload.get("proposals") if isinstance(payload.get("proposals"), dict) else {}
    proposal_items = proposals.get("proposals") if isinstance(proposals.get("proposals"), list) else []
    lines = [
        "Session captured",
        f"Path: {payload.get('path')}",
    ]
    if payload.get("project"):
        lines.append(f"Project: {payload.get('project')}")
    secret_warnings = payload.get("secret_warnings") if isinstance(payload.get("secret_warnings"), list) else []
    if secret_warnings:
        lines.append("Secret-looking content: " + ", ".join(str(label) for label in secret_warnings))
    lines.append(f"Proposals: {proposals.get('count', 0)}")
    if not proposal_items:
        lines.append("No durable memory candidates found.")
        return "\n".join(lines)
    for index, proposal in enumerate(proposal_items, start=1):
        if not isinstance(proposal, dict):
            continue
        lines.extend([
            "",
            f"{index}. {proposal.get('title')} [{proposal.get('confidence')}]",
            f"   Type: {proposal.get('memory_type')} | Scope: {proposal.get('scope')}",
        ])
        if proposal.get("project"):
            lines.append(f"   Project: {proposal.get('project')}")
        lines.append(f"   Action: {proposal.get('suggested_action')}")
        lines.append(f"   Memory: {proposal.get('memory')}")
    lines.extend(["", "Next:", "  Ask the user which proposals to remember, update, or discard."])
    return "\n".join(lines)


def render_session_end_text(payload: dict[str, object]) -> str:
    """Render the agent-friendly session-end proposal output."""
    proposals = payload.get("proposals") if isinstance(payload.get("proposals"), dict) else {}
    proposal_items = proposals.get("proposals") if isinstance(proposals.get("proposals"), list) else []
    lines = [
        "Link session end",
        "Captured proposal-only session notes for review.",
        f"Path: {payload.get('path')}",
    ]
    if payload.get("project"):
        lines.append(f"Project: {payload.get('project')}")
    secret_warnings = payload.get("secret_warnings") if isinstance(payload.get("secret_warnings"), list) else []
    if secret_warnings:
        lines.append("Secret-looking content: " + ", ".join(str(label) for label in secret_warnings))
    lines.append(f"Memory proposals: {proposals.get('count', 0)}")
    if not proposal_items:
        lines.extend([
            "No durable memory candidates found.",
            "",
            "Next:",
            "  Continue without saving memory.",
        ])
        return "\n".join(lines)
    for index, proposal in enumerate(proposal_items, start=1):
        if not isinstance(proposal, dict):
            continue
        lines.extend([
            "",
            f"{index}. {proposal.get('title')} [{proposal.get('confidence')}]",
            f"   Type: {proposal.get('memory_type')} | Scope: {proposal.get('scope')}",
        ])
        if proposal.get("project"):
            lines.append(f"   Project: {proposal.get('project')}")
        lines.append(f"   Action: {proposal.get('suggested_action')}")
        lines.append(f"   Memory: {proposal.get('memory')}")
    lines.extend([
        "",
        "Next:",
        "  Ask the user which proposals to remember, update, archive, or discard.",
        "  Do not save durable memory without approval.",
    ])
    return "\n".join(lines)


def capture_review_summary(
    root: Path,
    limit: int = 3,
    project: str | None = None,
    commands_for: CaptureCommands | None = None,
) -> dict[str, object]:
    """Return compact capture backlog context for briefs, audits, and dashboards."""
    payload = capture_inbox(
        root,
        limit=50,
        project=project,
        commands_for=commands_for,
    )
    listed = payload["captures"] if isinstance(payload.get("captures"), list) else []
    # A session capture with nothing left to decide is not a thing to review.
    # (The inbox still lists it; `dedup-captures` clears it.)
    captures = [
        item for item in listed
        if item.get("remaining_count") or item.get("warning_count") or not item.get("automatic")
    ]
    return {
        "count": len(captures),
        "warning_count": int(payload.get("warning_count") or 0),
        "read_warning_count": int(payload.get("read_warning_count") or 0),
        "read_warnings": payload.get("read_warnings") if isinstance(payload.get("read_warnings"), list) else [],
        "project": str(payload.get("project") or ""),
        "items": captures[:max(1, min(limit, 10))],
    }
