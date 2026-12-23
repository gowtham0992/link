"""What the person typed, read from the agents' own session files.

A quoted suggestion is only worth something if the quote can be checked, and
each agent keeps its sessions its own way. These files are the vendors' and
can change shape: an entry this module does not recognise is never counted
as the person's words, so a change makes a quote unchecked, not wrong.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Union

from .agent_hooks import strip_unsaid, transcript_user_text

RECENT_SECONDS = 24 * 3600
RECENT_SESSIONS = 5

_SESSION_ID_RE = re.compile(r"[A-Za-z0-9-]{8,64}")
# Only lines that can hold a typed message are parsed: a session can be 400 MB of tool output.
_LINE_HINTS = (b'"user"', b"queued_command", b"UserMessage", b"USER_INPUT")
_CODEX_REQUEST = "## My request for Codex:"


def _blocks_text(content: object) -> str:
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return "\n".join(str(block.get("text") or "") for block in blocks
                     if isinstance(block, dict) and block.get("type", "text") == "text")


def _codex_text(entry: Mapping[str, object]) -> str:
    payload = entry.get("payload")
    item = payload.get("item") if isinstance(payload, dict) and payload.get("type") == "item_completed" else None
    if not isinstance(item, dict) or item.get("type") != "UserMessage":
        return ""
    text = _blocks_text(item.get("content"))
    if _CODEX_REQUEST in text:  # attached files and editor context come first
        return text.rsplit(_CODEX_REQUEST, 1)[1]
    # Heartbeats, messages from other threads and attachments without a request.
    return "" if text.lstrip().startswith(("<", "# Files ", "# In app browser", "# Context from")) else text


def _kiro_text(entry: Mapping[str, object]) -> str:
    payload = entry.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "user":
        return ""
    text = _blocks_text(payload.get("content"))
    return "" if text.lstrip().startswith("<") else text


def _tagged(text: str, tag: str) -> str:
    """What the person typed, where the agent wraps it in a tag beside its own context."""
    return "\n".join(re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL))


def typed_text(entry: object) -> str:
    """The person's words in one session entry of any agent Link can read, or ''."""
    if not isinstance(entry, dict):
        return ""
    kind = entry.get("type")
    if kind in ("user", "attachment"):  # Claude Code
        return transcript_user_text(entry)
    if kind == "event_msg":
        text = _codex_text(entry)
    elif kind == "USER_INPUT" and entry.get("source") == "USER_EXPLICIT":  # Antigravity
        text = _tagged(_blocks_text(entry.get("content")), "USER_REQUEST")
    elif kind is None and entry.get("role") == "user" and isinstance(entry.get("message"), dict):  # Cursor
        text = _tagged(_blocks_text(entry["message"].get("content")), "user_query")
    elif kind is None and "payload" in entry:
        text = _kiro_text(entry)
    else:
        return ""
    return strip_unsaid(text)


def _codex_meta(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as handle:
            entry = json.loads(handle.readline())
    except (OSError, ValueError):
        return {}
    payload = entry.get("payload") if isinstance(entry, dict) and entry.get("type") == "session_meta" else None
    return payload if isinstance(payload, dict) else {}


@dataclass(frozen=True)
class DatabaseSession:
    """One OpenCode session: its messages live in a SQLite database, not a file of their own."""
    database: Path
    session: str


TranscriptSource = Union[Path, DatabaseSession]  # a session file, or one OpenCode session in its database


def _open_readonly(database: Path) -> sqlite3.Connection:
    # Read-only, and never a lock that could hold up OpenCode while it writes.
    return sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=1)


def _opencode_turns(source: DatabaseSession) -> Iterator[str]:
    query = """
        SELECT part.data FROM part
        JOIN message ON message.id = part.message_id
        JOIN session ON session.id = part.session_id
        WHERE part.session_id = ? AND session.parent_id IS NULL
          AND CASE WHEN json_valid(message.data) THEN json_extract(message.data, '$.role') END = 'user'
          AND CASE WHEN json_valid(part.data) THEN json_extract(part.data, '$.type') END = 'text'
        ORDER BY part.time_created, part.id
    """
    try:
        connection = _open_readonly(source.database)
        try:
            rows = connection.execute(query, (source.session,)).fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        return
    for (raw,) in rows:
        try:
            part = json.loads(raw)
        except (TypeError, ValueError):
            continue
        # Synthetic parts are OpenCode's own (a file's contents, a plugin's note).
        if not isinstance(part, dict) or part.get("synthetic") or part.get("ignored"):
            continue
        text = strip_unsaid(str(part.get("text") or ""))
        if text:
            yield text


def user_turns(path: TranscriptSource) -> Iterator[str]:
    """The person's own messages in a session, in order."""
    if isinstance(path, DatabaseSession):
        yield from _opencode_turns(path)
        return
    if path.name.startswith("rollout-") and isinstance(_codex_meta(path).get("source"), dict):
        return  # a Codex subagent: its "user" is another agent
    try:
        with path.open("rb") as handle:
            for raw in handle:
                if not any(hint in raw for hint in _LINE_HINTS):
                    continue
                try:
                    text = typed_text(json.loads(raw))
                except ValueError:
                    continue
                if text:
                    yield text
    except OSError:
        return


# ── Finding the session ──────────────────────────────────────────────────

def _claude_folder(root: Path, cwd: Path) -> Path:
    return root / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def _codex_session(root: Path, session: str) -> Path | None:
    """The thread the person is typing in: a subagent's leads back to its parent's."""
    for _ in range(5):
        path = next(iter(root.glob(f"**/rollout-*{session}.jsonl")), None)
        if path is None:
            return None
        source = _codex_meta(path).get("source")
        if not isinstance(source, dict):
            return path
        subagent = source.get("subagent")
        spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
        session = str(spawn.get("parent_thread_id") or "") if isinstance(spawn, dict) else ""
        if not _SESSION_ID_RE.fullmatch(session):
            return None
    return None


def _kiro_here(path: Path, cwd: Path) -> bool:
    try:
        meta = json.loads((path.parent / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    folders = meta.get("workspacePaths") or meta.get("rootPaths") if isinstance(meta, dict) else None
    return isinstance(folders, list) and str(cwd) in [str(folder) for folder in folders]


def _opencode_database(environ: Mapping[str, str], base: Path) -> Path:
    data = Path(environ.get("XDG_DATA_HOME") or base / ".local" / "share").expanduser()
    return data / "opencode" / "opencode.db"


def _opencode_sessions(database: Path, *, session: str = "", folder: Path | None = None) -> list[DatabaseSession]:
    """The named session if it is a top-level one, or the recent top-level sessions in a folder."""
    if not database.is_file():
        return []
    since = int((time.time() - RECENT_SECONDS) * 1000)
    try:
        connection = _open_readonly(database)
        try:
            if session:
                rows = connection.execute("SELECT id FROM session WHERE id = ? AND parent_id IS NULL",
                                          (session,)).fetchall()
            else:
                # OpenCode keeps the folder as it was opened, which may be through a symlink.
                here = os.path.realpath(str(folder))
                rows = [row for row in connection.execute(
                    "SELECT id, directory FROM session WHERE parent_id IS NULL AND time_updated >= ? "
                    "ORDER BY time_updated DESC", (since,)) if os.path.realpath(str(row[1])) == here][:RECENT_SESSIONS]
        finally:
            connection.close()
    except sqlite3.Error:
        return []
    return [DatabaseSession(database, str(row[0])) for row in rows]


def session_transcripts(
    cwd: Path | None = None, *, env: Mapping[str, str] | None = None, home: Path | None = None,
) -> tuple[list[TranscriptSource], list[TranscriptSource]]:
    """This session's files, and other sessions here in the last day.

    Claude Code and Codex name the session in the environment of what they
    run, so a quote missing there can be refused. (Both are set when one runs
    the other.) The other agents do not, and an MCP server can outlive its
    session, so recent sessions in the same folder are the next best thing.
    """
    environ = os.environ if env is None else env
    base = home or Path.home()
    here = (cwd or Path.cwd()).resolve()
    claude = Path(environ.get("CLAUDE_CONFIG_DIR") or base / ".claude").expanduser() / "projects"
    codex = Path(environ.get("CODEX_HOME") or base / ".codex").expanduser() / "sessions"

    own: list[TranscriptSource] = []
    claude_id, codex_id = environ.get("CLAUDE_CODE_SESSION_ID") or "", environ.get("CODEX_THREAD_ID") or ""
    claude_folder = _claude_folder(claude, here)
    if _SESSION_ID_RE.fullmatch(claude_id):
        found = next(iter(claude.glob(f"*/{claude_id}.jsonl")), None)
        if found:
            own.append(found)
            claude_folder = found.parent
    if _SESSION_ID_RE.fullmatch(codex_id):
        found = _codex_session(codex, codex_id)
        if found:
            own.append(found)
    # Link's OpenCode plugin names the session to the shell commands it runs.
    opencode_db, opencode_id = _opencode_database(environ, base), environ.get("OPENCODE_SESSION_ID") or ""
    if re.fullmatch(r"[A-Za-z0-9_-]{8,80}", opencode_id):
        own += _opencode_sessions(opencode_db, session=opencode_id)

    def anywhere(_path: Path) -> bool:
        return True

    places: tuple[tuple[Path, str, Callable[[Path], bool]], ...] = (
        (claude_folder, "*.jsonl", anywhere),
        (codex, "**/rollout-*.jsonl", lambda path: _codex_meta(path).get("cwd") == str(here)),
        (base / ".kiro" / "sessions", "*/*/messages.jsonl", lambda path: _kiro_here(path, here)),
        (base / ".cursor" / "projects" / re.sub(r"[^A-Za-z0-9]+", "-", str(here)).strip("-"),
         "agent-transcripts/**/*.jsonl", anywhere),
        # Antigravity's logs do not name the folder they belong to.
        (base / ".gemini" / "antigravity" / "brain", "*/.system_generated/logs/*.jsonl", anywhere),
    )
    recent: list[tuple[float, TranscriptSource]] = []
    for folder, pattern, belongs in places:
        for path in folder.glob(pattern) if folder.is_dir() else ():
            try:
                changed = path.stat().st_mtime
            except OSError:
                continue
            if path not in own and time.time() - changed < RECENT_SECONDS and belongs(path):
                recent.append((changed, path))
    now = time.time()  # OpenCode's are already the newest in this folder, newest first
    recent += [(now - order, source) for order, source in enumerate(_opencode_sessions(opencode_db, folder=here))
               if source not in own]
    recent.sort(key=lambda item: item[0], reverse=True)
    return own, [path for _, path in recent[:RECENT_SESSIONS]]
