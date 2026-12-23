"""Read claude-mem's store: what `lnk import claude-mem` and `lnk checkup` see.

claude-mem keeps, for every session, observations a model wrote about the
work (a discovery, a bugfix, a decision...), session summaries, and the raw
input and output of tool calls, in one SQLite database. Most observations
describe the code at one moment, which the repository records better; the
ones claude-mem types as decisions are what a person would otherwise have
to say again, so those are what Link imports, one proposal per record.

The database is opened read-only and never written. Its layout is
claude-mem's own and moves between versions, so columns are read by name
when present and a store without the ones Link needs is skipped, not
guessed at.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterable, Mapping
from pathlib import Path

# The text an observation carries, in the order a reader wants it.
_TEXT_COLUMNS = ("title", "subtitle", "narrative", "text", "facts")
_IMPORT_TYPES = ("decision",)
# Raw tool output can be large and plentiful: the checkup reads the newest
# calls for the project, within its time budget.
TOOL_ROWS = 5000


def database_path(home: Path) -> Path:
    """Where claude-mem keeps its database: $CLAUDE_MEM_DATA_DIR, its own setting, else ~/.claude-mem."""
    configured = os.environ.get("CLAUDE_MEM_DATA_DIR", "")
    if not configured:
        try:
            settings = json.loads((home / ".claude-mem" / "settings.json").read_text(encoding="utf-8"))
            configured = str(settings.get("CLAUDE_MEM_DATA_DIR") or "") if isinstance(settings, dict) else ""
        except (OSError, ValueError):
            configured = ""
    folder = home / ".claude-mem"
    if configured:
        folder = home / configured[2:] if configured.startswith("~/") else Path(configured).expanduser()
    return folder / "claude-mem.db"


def connect(database: Path) -> sqlite3.Connection:
    from .importers import _kiro_connect  # the same read-only opening, shared with Kiro's store

    return _kiro_connect(database)


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}  # noqa: S608 - fixed names


def project_names(repo: Path) -> list[str]:
    """What claude-mem calls this repository: its folder's name, and worktrees under it."""
    return [repo.name] if repo.name else []


def _project_filter(names: Iterable[str]) -> tuple[str, list[str]]:
    wanted = [name for name in names if name]
    if not wanted:
        return "", []
    # A worktree is "<repo>/<worktree>", a submodule "<repo>/<path>".
    clause = " OR ".join("project = ? OR project LIKE ? ESCAPE '\\'" for _ in wanted)
    values: list[str] = []
    for name in wanted:
        escaped = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        values += [name, escaped + "/%"]
    return f"({clause})", values


def observations(home: Path, *, projects: Iterable[str] = (), types: Iterable[str] | None = _IMPORT_TYPES,
                 ) -> list[dict[str, str]]:
    """claude-mem's observations as plain records, oldest first; [] when it is not installed."""
    database = database_path(home)
    if not database.is_file():
        return []
    from .importers import ImportError_

    try:
        connection = connect(database)
    except sqlite3.Error as exc:
        raise ImportError_(f"could not open claude-mem's database: {exc}") from exc
    try:
        columns = _columns(connection, "observations")
        if not {"id", "project", "type"} <= columns or not columns & {"narrative", "text", "title"}:
            raise ImportError_("claude-mem's database has a layout Link does not recognise; nothing was read")
        wanted = [name for name in ("id", "project", "type", *_TEXT_COLUMNS, "created_at", "content_hash")
                  if name in columns]
        where, values = _project_filter(projects)
        kinds = list(types) if types is not None else []
        if kinds:
            where = " AND ".join(part for part in (where, f"type IN ({', '.join('?' for _ in kinds)})") if part)
            values += kinds
        order = "created_at_epoch, id" if "created_at_epoch" in columns else "id"
        rows = connection.execute(
            f"SELECT {', '.join(wanted)} FROM observations"  # noqa: S608 - fixed names, values bound
            + (f" WHERE {where}" if where else "") + f" ORDER BY {order}", values).fetchall()
    except sqlite3.Error as exc:
        raise ImportError_(f"could not read claude-mem's database: {exc}") from exc
    finally:
        connection.close()
    return [{name: "" if value is None else str(value) for name, value in zip(wanted, row)} for row in rows]


def _facts(value: str) -> list[str]:
    """Facts are a JSON list in a text column."""
    try:
        items = json.loads(value) if value else []
    except ValueError:
        return [value] if value.strip() else []
    return [str(item) for item in items if isinstance(item, (str, int, float)) and str(item).strip()] \
        if isinstance(items, list) else []


def observation_text(row: Mapping[str, str]) -> str:
    def clean(value: object) -> str:
        return " ".join(str(value or "").split())

    lead = clean(row.get("narrative")) or clean(row.get("text")) or clean(row.get("subtitle"))
    facts = _facts(str(row.get("facts") or ""))
    return "\n\n".join(part for part in (lead, *(f"- {clean(fact)}" for fact in facts)) if part)


def import_item(row: Mapping[str, str]) -> dict[str, str]:
    """One claude-mem decision as the proposal it becomes: nothing mined, nothing split."""
    project = str(row.get("project") or "").split("/", 1)[0]
    return {
        "origin": f"claude-mem:{row.get('id', '')}",
        "revision": str(row.get("content_hash") or ""),
        "updated_at": str(row.get("created_at") or ""),
        "title": " ".join(str(row.get("title") or "").split()),
        "memory": observation_text(row),
        "memory_type": "decision",
        "scope": "project" if project else "user",
        "project": project,
    }


def units(home: Path) -> list[dict[str, object]]:
    items = [item for item in (import_item(row) for row in observations(home)) if item["memory"]]
    if not items:
        return []
    text = "\n\n".join(f"{item['title'] or 'Decision'}: {item['memory']}" for item in items)
    return [{"origin": str(database_path(home)), "label": f"claude-mem · decisions ({len(items)})",
             "text": text, "records": items}]


def survey(home: Path, *, projects: Iterable[str] = (), every_project: bool = False,
           deadline: float | None = None) -> dict[str, object]:
    """For the checkup: how much claude-mem holds here, and where it holds a secret. Never the value.

    Reads observations (what claude-mem puts in front of the model) and the
    raw tool calls it keeps (where a token printed by a command ends up).
    """
    from .security import secret_value_warnings

    database = database_path(home)
    report: dict[str, object] = {"path": str(database), "observations": 0, "types": {}, "secrets": [],
                                 "unread": ""}
    if not database.is_file():
        return report
    names = [] if every_project else list(projects)
    if not names and not every_project:
        return report
    try:
        connection = connect(database)
    except sqlite3.Error as exc:
        report["unread"] = str(exc)
        return report
    secrets: list[dict[str, str]] = []
    try:
        where, values = _project_filter(names)
        clause = f" WHERE {where}" if where else ""
        columns = _columns(connection, "observations")
        if not {"type", "project"} <= columns:
            report["unread"] = "its database has a layout Link does not recognise"
        else:
            counts = dict(connection.execute(
                f"SELECT type, COUNT(*) FROM observations{clause} GROUP BY type", values).fetchall())  # noqa: S608
            types = {str(kind): int(total) for kind, total in counts.items()}
            report["types"], report["observations"] = types, sum(types.values())
            texts = [name for name in _TEXT_COLUMNS if name in columns]
            if texts:
                order = " ORDER BY id DESC" if "id" in columns else ""
                for row in connection.execute(
                        f"SELECT id, {', '.join(texts)} FROM observations{clause}{order}", values):  # noqa: S608
                    if deadline is not None and time.monotonic() > deadline:
                        report["unread"] = "the oldest observations were not checked for secrets in time"
                        break
                    for name, value in zip(texts, row[1:]):
                        for label in secret_value_warnings(str(value or "")):
                            secrets.append({"table": "observation", "id": str(row[0]), "field": name, "label": label})
        tools = _columns(connection, "tool_uses")
        if {"tool_input", "tool_response"} & tools and ("project" in tools or not where):
            fields = [name for name in ("tool_input", "tool_response") if name in tools]
            extra = [name for name in ("tool_name", "created_at") if name in tools]
            order = " ORDER BY id DESC" if "id" in tools else ""
            for row in connection.execute(
                    f"SELECT {', '.join([*extra, *fields])} FROM tool_uses{clause}{order} LIMIT {TOOL_ROWS}",  # noqa: S608
                    values):
                if deadline is not None and time.monotonic() > deadline:
                    report["unread"] = report["unread"] or "older recorded tool calls were not checked for secrets in time"
                    break
                meta = dict(zip(extra, row[:len(extra)]))
                for name, value in zip(fields, row[len(extra):]):
                    for label in secret_value_warnings(str(value or "")):
                        secrets.append({"table": "tool call", "id": str(meta.get("tool_name") or "a tool"),
                                        "field": name, "label": label, "at": str(meta.get("created_at") or "")})
    except sqlite3.Error as exc:
        report["unread"] = str(exc)
    finally:
        connection.close()
    report["secrets"] = secrets
    return report
