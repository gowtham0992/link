"""MCP client configuration helpers for Link."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .agent_instructions import agent_home_path
from .files import atomic_write_text, write_config_bytes
from .mcp_verify import (
    display_command,
    ensure_link_mcp_runtime,
    normalize_command_parts,
    resolve_mcp_python,
)


@dataclass(frozen=True)
class AgentMcpConfig:
    name: str
    display_name: str
    aliases: tuple[str, ...]
    default_config: str
    config_format: str
    top_key: str = "mcpServers"
    include_type: bool = False
    include_disabled: bool = False
    # Extra fixed keys some clients require on each server entry
    # (e.g. Zed's context_servers need "source": "custom").
    extra_entry_keys: tuple[tuple[str, str], ...] = ()
    restart_hint: str = "Restart the agent, then ask: is Link ready?"


AGENT_CONFIGS: tuple[AgentMcpConfig, ...] = (
    AgentMcpConfig(
        name="codex",
        display_name="Codex",
        aliases=("codex",),
        default_config="~/.codex/config.toml",
        config_format="codex-toml",
    ),
    AgentMcpConfig(
        name="kiro",
        display_name="Kiro",
        aliases=("kiro",),
        default_config="~/.kiro/settings/mcp.json",
        config_format="json",
        include_disabled=True,
    ),
    AgentMcpConfig(
        name="claude-code",
        display_name="Claude Code",
        aliases=("claude-code", "claude", "claude-code-cli"),
        default_config="~/.claude.json",
        config_format="json",
    ),
    AgentMcpConfig(
        name="cursor",
        display_name="Cursor",
        aliases=("cursor",),
        default_config="~/.cursor/mcp.json",
        config_format="json",
    ),
    AgentMcpConfig(
        name="antigravity",
        display_name="Antigravity / Gemini CLI",
        aliases=("antigravity", "gemini", "gemini-cli"),
        default_config="~/.gemini/settings.json",
        config_format="json",
    ),
    AgentMcpConfig(
        name="windsurf",
        display_name="Windsurf",
        aliases=("windsurf", "codeium"),
        default_config="~/.codeium/windsurf/mcp_config.json",
        config_format="json",
    ),
    AgentMcpConfig(
        name="zed",
        display_name="Zed",
        aliases=("zed",),
        default_config="~/.config/zed/settings.json",
        config_format="json",
        top_key="context_servers",
        extra_entry_keys=(("source", "custom"),),
    ),
    AgentMcpConfig(
        name="opencode",
        display_name="OpenCode",
        aliases=("opencode", "open-code"),
        default_config="~/.config/opencode/opencode.json",
        config_format="opencode-json",
        top_key="mcp",
        restart_hint="Restart OpenCode, then ask: is Link ready?",
    ),
    AgentMcpConfig(
        name="vscode",
        display_name="VS Code",
        aliases=("vscode", "vs-code", "visual-studio-code"),
        default_config=".vscode/mcp.json",
        config_format="json",
        top_key="servers",
        include_type=True,
    ),
    AgentMcpConfig(
        name="copilot",
        display_name="GitHub Copilot in VS Code",
        aliases=("copilot", "github-copilot"),
        default_config=".vscode/mcp.json",
        config_format="json",
        top_key="servers",
        include_type=True,
    ),
)


def supported_agents() -> tuple[str, ...]:
    """Return canonical agent names supported by `lnk connect`."""
    return tuple(config.name for config in AGENT_CONFIGS)


def detect_installed_agents(home: Path | None = None) -> list[str]:
    """Agents whose config footprint exists on this machine.

    Powers `lnk setup`: one command wires every agent the user actually
    has, instead of asking them to name each one. Only agents with a
    global (home-relative) config participate — project-scoped configs
    (.vscode) need explicit intent.
    """
    base = (home or Path.home()).expanduser()
    detected: list[str] = []
    for config in AGENT_CONFIGS:
        default = str(config.default_config)
        if not default.startswith("~/"):
            continue
        path = agent_home_path(default, base)
        probes = [path]
        if path.parent != base:
            probes.append(path.parent)
        if config.name == "claude-code":
            probes.append(base / ".claude")
        if any(probe.exists() for probe in probes):
            detected.append(config.name)
    return detected


# Agents whose MCP config lives in each project (.vscode/mcp.json) while their
# session hooks are global: `lnk setup` installs and refreshes the hooks when
# the agent's home folder exists, and leaves the MCP entry to `lnk connect`
# run in the project.
HOOK_ONLY_AGENT_HOMES: tuple[tuple[str, str], ...] = (("copilot", ".copilot"),)


def detect_hook_only_agents(home: Path | None = None) -> list[str]:
    """Agents `lnk setup` wires session hooks for, but not MCP (see HOOK_ONLY_AGENT_HOMES)."""
    base = (home or Path.home()).expanduser()
    return [name for name, folder in HOOK_ONLY_AGENT_HOMES if agent_home_path("~/" + folder, base).is_dir()]


def _agent_by_name(agent: str) -> AgentMcpConfig:
    normalized = agent.strip().lower().replace("_", "-")
    for config in AGENT_CONFIGS:
        if normalized == config.name or normalized in config.aliases:
            return config
    choices = ", ".join(supported_agents())
    raise ValueError(f"unsupported agent for lnk connect: {agent}. Try one of: {choices}")


def _config_path(default_config: str, override: str | None) -> Path:
    path = Path(override).expanduser() if override else agent_home_path(default_config)
    if not override and path.suffix == ".json" and not path.exists() and path.with_suffix(".jsonc").exists():
        path = path.with_suffix(".jsonc")  # OpenCode reads either; edit the one the person has
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def _server_config(config: AgentMcpConfig, python_cmd: str, wiki_dir: Path) -> dict[str, object]:
    if config.config_format == "opencode-json":  # one command list, and a type of its own
        return {"type": "local", "command": [python_cmd, *_codex_args(wiki_dir)]}
    server: dict[str, object] = {
        "command": python_cmd,
        "args": ["-m", "link_mcp", "--wiki", str(wiki_dir), "--surface", "slim"],
    }
    if config.include_type:
        server["type"] = "stdio"
    if config.include_disabled:
        server["disabled"] = False
    for key, value in config.extra_entry_keys:
        server[key] = value
    return server


def _json_config(config: AgentMcpConfig, python_cmd: str, wiki_dir: Path) -> dict[str, object]:
    return {
        config.top_key: {
            "link": _server_config(config, python_cmd, wiki_dir),
        }
    }


def _codex_args(wiki_dir: Path) -> list[str]:
    return ["-m", "link_mcp", "--wiki", str(wiki_dir), "--surface", "slim"]


def _toml_string(value: str) -> str:
    # A JSON string is a TOML basic string. Non-ASCII is kept as it is: JSON
    # would escape it as surrogate pairs, which TOML does not accept.
    return json.dumps(value, ensure_ascii=False)


def _toml_array(values: list[str]) -> str:
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"


def _codex_toml_snippet(python_cmd: str, wiki_dir: Path) -> str:
    return "\n".join([
        "[mcp_servers.link]",
        f"command = {_toml_string(python_cmd)}",
        f"args = {_toml_array(_codex_args(wiki_dir))}",
    ])


def _config_snippet(config: AgentMcpConfig, python_cmd: str, wiki_dir: Path) -> str:
    if config.config_format == "codex-toml":
        return _codex_toml_snippet(python_cmd, wiki_dir)
    return json.dumps(_json_config(config, python_cmd, wiki_dir), indent=2)


# ── JSON with comments ──────────────────────────────────────────────────
# VS Code and Zed settings are JSONC: // and /* */ comments, trailing commas.
# json.loads rejected them, so `connect --write` failed on exactly the files
# people most often have. Rewriting them as plain JSON would delete every
# comment in someone's editor settings, so the edit is a splice: the file is
# parsed with comments stripped to decide what to do, then only the `link`
# entry is inserted or replaced in the original text, and the result is
# re-parsed to prove it says what was intended before it is written.


def _jsonc_mask(text: str) -> str:
    """Same length as text, with comments blanked out (strings untouched)."""
    out = list(text)
    i, n = 0, len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            for j in range(i, end):
                out[j] = " "
            i = end
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            for j in range(i, end):
                if out[j] != "\n":
                    out[j] = " "
            i = end
            continue
        i += 1
    return "".join(out)


_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def _jsonc_loads(text: str) -> object:
    masked = _jsonc_mask(text)
    # Trailing commas: remove only those outside strings. The mask keeps
    # strings, so re-scan the masked text and drop commas before } or ].
    cleaned = _strip_trailing_commas(masked)
    return json.loads(cleaned)


def _strip_trailing_commas(masked: str) -> str:
    out = []
    in_string = False
    i, n = 0, len(masked)
    while i < n:
        ch = masked[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(masked[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            out.append(ch)
        elif ch == ",":
            j = i + 1
            while j < n and masked[j].isspace():
                j += 1
            if j < n and masked[j] in "}]":
                i += 1
                continue
            out.append(ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _structural_positions(masked: str) -> list[tuple[int, str, int]]:
    """(index, char, depth-before) for every structural char outside strings."""
    positions: list[tuple[int, str, int]] = []
    depth = 0
    in_string = False
    i, n = 0, len(masked)
    while i < n:
        ch = masked[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
                positions.append((i, '"end', depth))
        elif ch == '"':
            in_string = True
            positions.append((i, '"start', depth))
        elif ch in "{[":
            positions.append((i, ch, depth))
            depth += 1
        elif ch in "}]":
            depth -= 1
            positions.append((i, ch, depth))
        elif ch in ",:":
            positions.append((i, ch, depth))
        i += 1
    return positions


def _find_key_value(masked: str, key: str, container_open: int) -> tuple[int, int] | None:
    """Span [start, end) of the value of `key` directly inside the object at container_open."""
    positions = _structural_positions(masked)
    start_depth = next(d for idx, ch, d in positions if idx == container_open) + 1
    after = [item for item in positions if item[0] > container_open]
    for index, (idx, ch, depth) in enumerate(after):
        if ch == "}" and depth == start_depth - 1:
            return None
        if ch == '"start' and depth == start_depth:
            end_quote = after[index + 1][0]
            name = json.loads(masked[idx:end_quote + 1])
            colon = after[index + 2]
            if colon[1] != ":":
                continue
            if name != key:
                continue
            value_start = colon[0] + 1
            while masked[value_start].isspace():
                value_start += 1
            if masked[value_start] not in "{[":
                end = value_start
                while masked[end] not in ",}":
                    end += 1
                return value_start, end
            level = 0
            for jdx, jch, _ in positions:
                if jdx < value_start:
                    continue
                if jch in "{[":
                    level += 1
                elif jch in "}]":
                    level -= 1
                    if level == 0:
                        return value_start, jdx + 1
    return None


def _find_member_start(masked: str, key: str, container_open: int) -> int | None:
    """Index of the opening quote of `key` directly inside the object."""
    positions = _structural_positions(masked)
    start_depth = next(d for idx, ch, d in positions if idx == container_open) + 1
    after = [item for item in positions if item[0] > container_open]
    for index, (idx, ch, depth) in enumerate(after):
        if ch == "}" and depth == start_depth - 1:
            return None
        if ch == '"start' and depth == start_depth and index + 2 < len(after) and after[index + 2][1] == ":":
            if json.loads(masked[idx:after[index + 1][0] + 1]) == key:
                return idx
    return None


def _remove_link_entry(text: str, top_key: str) -> tuple[str, bool]:
    """Remove top_key.link from JSON(C) text, keeping everything else."""
    masked = _jsonc_mask(text)
    first = next((i for i, ch in enumerate(masked) if not ch.isspace()), -1)
    if first < 0 or masked[first] != "{":
        return text, False
    top_span = _find_key_value(masked, top_key, first)
    if top_span is None or masked[top_span[0]] != "{":
        return text, False
    link_span = _find_key_value(masked, "link", top_span[0])
    key_start = _find_member_start(masked, "link", top_span[0])
    if link_span is None or key_start is None:
        return text, False
    start, end = key_start, link_span[1]
    back = start - 1
    while back > top_span[0] and masked[back].isspace():
        back -= 1
    if masked[back] == ",":
        start = back  # drop the comma that separated us from the previous member
    else:
        fwd = end
        while fwd < len(masked) and masked[fwd].isspace():
            fwd += 1
        if fwd < len(masked) and masked[fwd] == ",":
            end = fwd + 1  # first member: drop the comma after us instead
        # and the line break and indent connect put before it, so an install
        # and uninstall leave the file byte for byte (a comment there stays).
        while start > top_span[0] + 1 and text[start - 1].isspace():
            start -= 1
    return text[:start] + text[end:], True


_BOM = "\ufeff"


def _read_config(path: Path, *, strict: bool = True) -> tuple[str, bool, str]:
    """(text without BOM, had BOM, newline style) - read without newline translation.

    Editors on Windows save these files with a UTF-8 BOM and CRLF. A BOM made
    the file unparseable (connect refused it, disconnect and doctor thought
    Link was not configured), and text-mode reading rewrote every CRLF as LF.
    Bytes that are not UTF-8 are refused (strict) rather than replaced: a
    write would have turned the person's "café" into "caf\ufffd".
    """
    data = path.read_bytes()
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        if strict:
            raise ValueError(f"{path} is not UTF-8 text (byte {exc.start}); Link left it as it was") from exc
        raw = data.decode("utf-8", errors="replace")
    bom = raw.startswith(_BOM)
    text = raw[len(_BOM):] if bom else raw
    return text, bom, "\r\n" if "\r\n" in text else "\n"


def _write_config_text(path: Path, text: str, *, bom: bool, newline: str) -> None:
    """Through a symlink to its target, keeping the file's mode; a read-only file is refused."""
    if newline == "\r\n":
        text = re.sub(r"(?<!\r)\n", "\r\n", text)
    write_config_bytes(path, ((_BOM if bom else "") + text).encode("utf-8"))


def _toml_key(name: str) -> str:
    return "(?:" + name + '|"' + name + "\"|'" + name + "')"


_MCP_LINK_KEY = rf"[ \t]*{_toml_key('mcp_servers')}[ \t]*\.[ \t]*{_toml_key('link')}[ \t]*"
# Link's own table, however it is spelt: [mcp_servers.link], [mcp_servers."link"],
# indented, with a comment after it. Connect, disconnect and doctor share it.
_CODEX_LINK_TABLE = re.compile(rf"^[ \t]*\[{_MCP_LINK_KEY}\][ \t]*(?:#.*)?$")
# Every TOML table that belongs to Link's server: that one and its subtables
# ([mcp_servers.link.env]). A disconnect that left a user-added env table
# behind produced mcp_servers.link with no command.
_CODEX_LINK_HEADER = re.compile(rf"^[ \t]*\[\[?{_MCP_LINK_KEY}(?:\.[^\]]*)?\]\]?[ \t]*(?:#.*)?$")
_TOML_HEADER = re.compile(r"^\s*\[")
_TOML_TRIVIA = re.compile(r"^[ \t]*(?:#.*)?$")  # a blank or comment-only line
_TOML_QUOTES = ('"""', "'''", '"', "'")


def _toml_headers(lines: list[str]) -> list[int]:
    return [index for index, line in enumerate(lines) if _TOML_HEADER.match(line)]


def _remove_codex_link_tables(text: str) -> tuple[str, bool]:
    """Codex's config without Link's tables; everything else byte for byte.

    A table runs to its last key: the comments and blank lines after it lead
    into the next table (`# GitHub MCP, do not remove`) and stay with it.
    """
    lines = text.splitlines(keepends=True)
    headers = _toml_headers(lines)
    drop: set[int] = set()
    for number, start in enumerate(headers):
        if not _CODEX_LINK_HEADER.match(lines[start].rstrip("\r\n")):
            continue
        end = headers[number + 1] if number + 1 < len(headers) else len(lines)
        last = max([i for i in range(start + 1, end) if not _TOML_TRIVIA.match(lines[i].rstrip("\r\n"))],
                   default=start)
        drop.update(range(start, last + 1))
        # The blank lines after it go too when a blank line (or nothing) already comes before it.
        if start == 0 or not lines[start - 1].strip() or start - 1 in drop:
            after = last + 1
            while after < end and not lines[after].strip():
                drop.add(after)
                after += 1
    return "".join(line for index, line in enumerate(lines) if index not in drop), bool(drop)


def _toml_value_end(text: str, start: int) -> int:
    """Where the TOML value starting at `start` ends (strings, arrays, inline tables, bare values)."""
    if start >= len(text):
        raise ValueError("a key without a value")
    quote = next((q for q in _TOML_QUOTES if text.startswith(q, start)), None)
    if quote is not None:
        index = start + len(quote)
        while index < len(text):
            if quote[0] == '"' and text[index] == "\\":
                index += 2
                continue
            if text.startswith(quote, index):
                index += len(quote)
                if len(quote) == 3:  # up to two quotes of the content may come before the closing three
                    for _ in range(2):
                        if index < len(text) and text[index] == quote[0]:
                            index += 1
                return index
            if len(quote) == 1 and text[index] in "\r\n":
                break
            index += 1
        raise ValueError("an unterminated string")
    if text[start] in "[{":
        depth = 0
        index = start
        while index < len(text):
            char = text[index]
            if char in "\"'":
                index = _toml_value_end(text, index)
                continue
            if char == "#":
                newline = text.find("\n", index)
                index = len(text) if newline < 0 else newline
                continue
            if char in "[{":
                depth += 1
            elif char in "]}":
                depth -= 1
                if depth == 0:
                    return index + 1
            index += 1
        raise ValueError("an unterminated array or table")
    bare = re.compile(r"[^#\r\n]*").match(text, start)
    assert bare is not None
    return start + len(bare.group(0).rstrip())


def _set_toml_key(body: str, key: str, value: str) -> str:
    """The table body with `key` set to `value`; its other keys, comments and spacing kept."""
    match = re.compile(rf"^[ \t]*{_toml_key(key)}[ \t]*=[ \t]*", re.MULTILINE).search(body)
    if match is None:
        return f"{key} = {value}\n" + body
    return body[:match.end()] + value + body[_toml_value_end(body, match.end()):]


def _write_owned(path: Path, text: str, *, bom: bool, newline: str) -> None:
    try:
        _write_config_text(path, text, bom=bom, newline=newline)
    except PermissionError as exc:
        raise ValueError(str(exc)) from exc


def remove_link_mcp_entry(path: Path, config: "AgentMcpConfig", *, write: bool) -> dict[str, object]:
    """Find (and with write, remove) Link's server entry from an agent config."""
    result: dict[str, object] = {"path": str(path), "found": False, "removed": False}
    if not path.exists():
        return result
    text, bom, newline = _read_config(path)
    if config.config_format == "codex-toml":
        updated, found = _remove_codex_link_tables(text)
        if not found:
            if _codex_link_server(text) is not None:
                raise ValueError(f"{path} defines Link's server in a form Link does not edit (an inline table "
                                 "or dotted keys); remove it by hand")
            return result
        result["found"] = True
        if write:
            updated = updated.rstrip() + newline if updated.strip() else ""
            _check_codex_without_link(path, updated)
            _write_owned(path, updated, bom=bom, newline=newline)
            result["removed"] = True
        return result
    try:
        payload = _jsonc_loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON or JSONC ({exc.msg} at line {exc.lineno}); "
                         "remove the link entry by hand") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get(config.top_key), dict) \
            or "link" not in payload[config.top_key]:
        return result
    try:
        updated, found = _remove_link_entry(text, config.top_key)
    except (IndexError, StopIteration, ValueError) as exc:
        raise ValueError(f"could not edit {path} safely; remove the link entry by hand") from exc
    result["found"] = found
    if found and write:
        check = _jsonc_loads(updated)
        if not isinstance(check, dict) or "link" in (check.get(config.top_key) or {}):
            raise ValueError(f"could not edit {path} safely; remove the link entry by hand")
        _write_owned(path, updated, bom=bom, newline=newline)
        result["removed"] = True
    return result


def _check_codex_without_link(path: Path, text: str) -> None:
    """Refuse to write a Codex config that still has, or half-has, Link's server."""
    try:
        import tomllib
    except ImportError:  # Python 3.10: the table-level edit above is the check
        return
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"could not edit {path} safely ({exc}); remove the link entry by hand") from exc
    if "link" in (parsed.get("mcp_servers") or {}):
        raise ValueError(f"could not edit {path} safely; remove the link entry by hand")


def _object_is_empty(masked: str, open_index: int) -> bool:
    j = open_index + 1
    while j < len(masked) and masked[j].isspace():
        j += 1
    return j < len(masked) and masked[j] == "}"


def _indent_block(text: str, indent: str) -> str:
    return text.replace("\n", "\n" + indent)


def _splice_link_entry(text: str, top_key: str, entry: dict[str, object]) -> str:
    """Insert or replace top_key.link in JSON(C) text, keeping everything else."""
    masked = _jsonc_mask(text)
    first = next((i for i, ch in enumerate(masked) if not ch.isspace()), -1)
    if first < 0 or masked[first] != "{":
        raise ValueError("config must contain a JSON object")
    entry_json = json.dumps(entry, indent=2)
    top_span = _find_key_value(masked, top_key, first)
    if top_span is None:
        block = f'\n  {json.dumps(top_key)}: {{\n    "link": {_indent_block(entry_json, "    ")}\n  }}'
        comma = "" if _object_is_empty(masked, first) else ","
        return text[: first + 1] + block + comma + text[first + 1:]
    start, end = top_span
    if masked[start] != "{":
        raise ValueError(f"{top_key} must be a JSON object")
    link_span = _find_key_value(masked, "link", start)
    if link_span is None:
        comma = "" if _object_is_empty(masked, start) else ","
        block = f'\n    "link": {_indent_block(entry_json, "    ")}'
        return text[: start + 1] + block + comma + text[start + 1:]
    link_start, link_end = link_span
    return text[:link_start] + _indent_block(entry_json, "    ") + text[link_end:]


def _write_json_config(path: Path, config: AgentMcpConfig, python_cmd: str, wiki_dir: Path) -> None:
    entry = _server_config(config, python_cmd, wiki_dir)
    text, bom, newline = _read_config(path) if path.exists() else ("", False, "\n")
    if not text.strip():
        _write_config_text(path, json.dumps({config.top_key: {"link": entry}}, indent=2) + "\n",
                           bom=bom, newline=newline)
        return
    try:
        payload = _jsonc_loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON or JSONC ({exc.msg} at line {exc.lineno}); "
                         "fix it, or add the snippet below by hand") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    try:
        updated = _splice_link_entry(text, config.top_key, entry)
    except (IndexError, StopIteration) as exc:
        raise ValueError(f"could not edit {path} safely; add the snippet below by hand") from exc
    try:
        check = _jsonc_loads(updated)
    except json.JSONDecodeError as exc:
        raise ValueError(f"could not edit {path} safely ({exc.msg}); add the snippet below by hand") from exc
    if not isinstance(check, dict) or check.get(config.top_key, {}).get("link") != entry:
        raise ValueError(f"could not edit {path} safely; add the snippet below by hand")
    _write_config_text(path, updated, bom=bom, newline=newline)


def _write_codex_config(path: Path, python_cmd: str, wiki_dir: Path) -> None:
    """Point Codex's Link server at this Python and wiki, changing nothing else.

    Only `command` and `args` in Link's table are rewritten: keys the person
    added to it (startup_timeout_sec, env), its comments and the tables
    around it stay as they were. The result is parsed back and compared
    with the file before it is written; anything Link cannot edit that way
    is refused, never guessed at.
    """
    args = _codex_args(wiki_dir)
    text, bom, newline = _read_config(path) if path.exists() else ("", False, "\n")
    lines = text.splitlines(keepends=True)
    headers = _toml_headers(lines)
    table = next((n for n, i in enumerate(headers) if _CODEX_LINK_TABLE.match(lines[i].rstrip("\r\n"))), None)
    if table is None:
        if _codex_link_server(text) is not None:
            raise ValueError(f"{path} defines Link's server in a form Link does not edit (an inline table or "
                             "dotted keys); change it by hand to the snippet below")
        block = _codex_toml_snippet(python_cmd, wiki_dir) + "\n"
        if not text.strip():
            updated = block
        else:
            separator = "" if text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n"
            updated = text + separator + block
    else:
        start = headers[table]
        end = headers[table + 1] if table + 1 < len(headers) else len(lines)
        header = lines[start] if lines[start].endswith("\n") else lines[start] + "\n"
        body = "".join(lines[start + 1:end])
        try:
            body = _set_toml_key(body, "args", _toml_array(args))
            body = _set_toml_key(body, "command", _toml_string(python_cmd))
        except ValueError as exc:
            raise ValueError(f"could not edit {path} safely ({exc}); change Link's entry by hand "
                             "to the snippet below") from exc
        updated = "".join(lines[:start]) + header + body + "".join(lines[end:])
    _check_codex_with_link(path, text, updated, python_cmd, args)
    _write_config_text(path, updated, bom=bom, newline=newline)


def _codex_link_server(text: str) -> object:
    """Codex's mcp_servers.link as parsed; None when absent, unparseable, or tomllib is missing (3.10)."""
    try:
        import tomllib
    except ImportError:
        return None
    try:
        servers = tomllib.loads(text).get("mcp_servers")
    except tomllib.TOMLDecodeError:
        return None
    return servers.get("link") if isinstance(servers, dict) else None


def _check_codex_with_link(path: Path, before: str, after: str, python_cmd: str, args: list[str]) -> None:
    """Refuse to write unless the edit changed Link's command and args and nothing else."""
    try:
        import tomllib
    except ImportError:  # Python 3.10: the table-level edit above is the check
        return
    try:
        expected = tomllib.loads(before)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{path} is not valid TOML ({exc}); fix it, or add the snippet below by hand") from exc
    servers = expected.setdefault("mcp_servers", {})
    link = servers.setdefault("link", {}) if isinstance(servers, dict) else None
    if not isinstance(link, dict):
        raise ValueError(f"{path} keeps mcp_servers in a form Link does not edit; add the snippet below by hand")
    link.update({"command": python_cmd, "args": args})
    try:
        got = tomllib.loads(after)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"could not edit {path} safely ({exc}); add the snippet below by hand") from exc
    if got != expected:
        raise ValueError(f"could not edit {path} safely; add the snippet below by hand")


def _write_config(path: Path, config: AgentMcpConfig, python_cmd: str, wiki_dir: Path) -> None:
    if config.config_format == "codex-toml":
        _write_codex_config(path, python_cmd, wiki_dir)
        return
    _write_json_config(path, config, python_cmd, wiki_dir)


def _codex_link_server_by_lines(text: str) -> dict[str, object] | None:
    """Link's command and args read line by line: Python 3.10 has no tomllib, and a broken file still says them."""
    lines = text.splitlines(keepends=True)
    headers = _toml_headers(lines)
    table = next((n for n, i in enumerate(headers) if _CODEX_LINK_TABLE.match(lines[i].rstrip("\r\n"))), None)
    if table is None:
        return None
    end = headers[table + 1] if table + 1 < len(headers) else len(lines)
    body = "".join(lines[headers[table] + 1:end])
    server: dict[str, object] = {}
    command_match = re.search(r'(?m)^[ \t]*command[ \t]*=[ \t]*"((?:[^"\\]|\\.)*)"', body)
    args_match = re.search(r"(?m)^[ \t]*args[ \t]*=[ \t]*(\[.*\])", body)
    if command_match:
        server["command"] = json.loads(f'"{command_match.group(1)}"')
    if args_match:
        try:
            server["args"] = json.loads(args_match.group(1))
        except json.JSONDecodeError:
            pass
    return server


def agent_alias_matches(name: str) -> bool:
    """True when the string names a supported agent (canonical or alias)."""
    normalized = name.strip().lower().replace("_", "-")
    return any(
        normalized == config.name or normalized in config.aliases
        for config in AGENT_CONFIGS
    )


def read_agent_link_server(agent: str, config_path: str | None = None) -> dict[str, object]:
    """Read the Link MCP server an agent is actually configured to run.

    Returns {"agent", "display_name", "config_path", "configured", "python",
    "wiki"}. `configured` is False when the config file or its link server
    entry is missing — the caller should point at `lnk connect`.
    """
    config = _agent_by_name(agent)
    path = _config_path(config.default_config, config_path)
    result: dict[str, object] = {
        "agent": config.name,
        "display_name": config.display_name,
        "config_path": str(path),
        "configured": False,
        "python": None,
        "wiki": None,
    }
    if not path.exists():
        return result
    text = _read_config(path, strict=False)[0]
    command: str | None = None
    args: list[str] = []
    if config.config_format == "codex-toml":
        server = _codex_link_server(text)
        if server is None:
            server = _codex_link_server_by_lines(text)
        if not isinstance(server, dict):
            return result
        command = server["command"] if isinstance(server.get("command"), str) else None
        args = [str(item) for item in server["args"]] if isinstance(server.get("args"), list) else []
    else:
        try:
            payload = _jsonc_loads(text)
        except json.JSONDecodeError:
            return result
        server = payload.get(config.top_key, {}).get("link") if isinstance(payload, dict) else None
        if not isinstance(server, dict):
            return result
        raw_command = server.get("command")
        if isinstance(raw_command, list) and raw_command:  # OpenCode: the program and its arguments in one list
            raw_command, server = raw_command[0], {**server, "args": raw_command[1:]}
        command = str(raw_command or "") or None
        raw_args = server.get("args")
        args = [str(item) for item in raw_args] if isinstance(raw_args, list) else []
    if not command:
        return result
    wiki = None
    for index, item in enumerate(args):
        if item == "--wiki" and index + 1 < len(args):
            wiki = args[index + 1]
            break
    result.update({"configured": True, "python": command, "wiki": wiki})
    return result


def build_mcp_connect_payload(
    *,
    target: Path,
    wiki_dir: Path,
    agent: str,
    expected_version: str,
    init_command: list[str],
    python_cmd: str | None = None,
    default_python: str,
    config_path: str | None = None,
    write: bool = False,
    runtime_check: Any = ensure_link_mcp_runtime,
) -> dict[str, object]:
    """Build or write an MCP client configuration for a supported local agent.

    Before writing, the chosen Python is verified to actually serve link-mcp
    at Link's version; if it cannot, Link falls back to (or provisions)
    ~/.link-mcp-venv rather than writing a config the agent cannot start.
    """
    config = _agent_by_name(agent)
    resolved_python = resolve_mcp_python(target, wiki_dir, python_cmd, default_python=default_python)
    runtime = runtime_check(resolved_python, expected_version, provision=write)
    runtime_ready = bool(runtime.get("ready"))
    chosen_python = str(runtime.get("python") or resolved_python)
    if runtime_ready and chosen_python != resolved_python:
        resolved_python = chosen_python
        root = wiki_dir.parent if wiki_dir.name == "wiki" else target
        if write:
            try:
                atomic_write_text(root / ".link-mcp-python", resolved_python + "\n")
            except OSError:
                pass
    path = _config_path(config.default_config, config_path)
    snippet = _config_snippet(config, resolved_python, wiki_dir)
    write_status: dict[str, object] = {"requested": write, "ok": False, "message": "preview only"}
    if write and not runtime_ready:
        fix = display_command([resolved_python, "-m", "pip", "install", "--upgrade", f"link-mcp=={expected_version}"])
        write_status = {
            "requested": True,
            "ok": False,
            "message": (
                f"not written: {resolved_python} cannot serve link-mcp {expected_version} "
                f"and provisioning ~/.link-mcp-venv failed. Fix the runtime first: {fix}"
            ),
        }
    elif write:
        try:
            _write_config(path, config, resolved_python, wiki_dir)
            write_status = {"requested": True, "ok": True, "message": f"updated {path}"}
        except Exception as exc:
            write_status = {"requested": True, "ok": False, "message": str(exc)}

    connect_command = ["lnk", "connect", config.name, str(target)]
    if config_path:
        connect_command.extend(["--config", str(path)])
    if python_cmd:
        connect_command.extend(["--python", resolved_python])
    connect_command.append("--write")

    return {
        "agent": config.name,
        "display_name": config.display_name,
        "target": str(target),
        "wiki": str(wiki_dir),
        "python": resolved_python,
        "mcp_runtime": {
            "ready": runtime_ready,
            "provisioned": bool(runtime.get("provisioned")),
            "link_mcp": runtime.get("status"),
            "notes": runtime.get("notes", []),
        },
        "expected_version": expected_version,
        "config_path": str(path),
        "config_format": config.config_format,
        "config": _json_config(config, resolved_python, wiki_dir) if config.config_format != "codex-toml" else None,
        "snippet": snippet,
        "write": write_status,
        "next_actions": [
            {
                "label": "write config",
                "command": connect_command,
                "command_text": display_command(connect_command),
            },
            {
                "label": "verify MCP runtime",
                "command": ["lnk", "verify-mcp", str(target), "--python", resolved_python],
                "command_text": display_command(["lnk", "verify-mcp", str(target), "--python", resolved_python]),
            },
            {
                "label": "create wiki if missing",
                "command": normalize_command_parts(init_command),
                "command_text": display_command(init_command),
            },
        ],
        "restart_hint": config.restart_hint,
    }


def build_disconnect_payload(
    agent: str,
    *,
    config_path: str | None = None,
    hooks_settings: str | None = None,
    hooks: bool = True,
    write: bool = False,
) -> dict[str, object]:
    """Preview (or with write, perform) removing Link from one agent.

    Uninstalling used to leave the MCP entry and the session hooks behind;
    after the workspace was deleted, every new Claude Code session printed
    "wiki missing" into the model's context. This removes only Link's
    entries - other servers, other hooks and the file's comments stay.
    """
    from .agent_hooks import _find_hook_agent, _settings_path

    config = _agent_by_name(agent)
    mcp_path = _config_path(config.default_config, config_path)
    # The MCP entry and the hooks are taken out independently: a config Link
    # cannot edit must not leave Link's hooks behind, which block every tool
    # call once the workspace is gone. Each failure is reported on its own.
    mcp: dict[str, object] = {"path": str(mcp_path), "found": False, "removed": False}
    try:
        mcp = remove_link_mcp_entry(mcp_path, config, write=write)
    except ValueError as exc:
        mcp["error"] = str(exc)
    except OSError as exc:
        mcp["error"] = f"{exc}; remove the link entry by hand"
    # Session hooks are global: a project uninstall (hooks=False) leaves them.
    hook_config = _find_hook_agent(config.name) if hooks else None
    removed_hooks: dict[str, object] = {"supported": False, "found": [], "removed": False}
    if hook_config is not None:
        removed_hooks = _remove_hooks_reporting(_settings_path(hook_config.default_settings, hooks_settings),
                                                config.name, write=write)
        # Antigravity and Gemini CLI share ~/.gemini and are connected as one
        # agent: take the companion's hooks out too.
        found = list(removed_hooks.get("found") or [])  # type: ignore[call-overload]
        errors = [str(removed_hooks["error"])] if removed_hooks.get("error") else []
        for name in hook_config.companions:
            other = _find_hook_agent(name)
            if other is None:
                continue
            extra = _remove_hooks_reporting(_settings_path(other.default_settings, None), other.name, write=write)
            found += list(extra.get("found") or [])  # type: ignore[call-overload]
            if extra.get("error"):
                errors.append(str(extra["error"]))
            removed_hooks["removed"] = bool(removed_hooks.get("removed")) or bool(extra.get("removed"))
        removed_hooks["found"] = sorted(set(found))
        if errors:
            removed_hooks["error"] = "; ".join(errors)
    found_anything = bool(mcp.get("found")) or bool(removed_hooks.get("found"))
    errors_all = [str(part["error"]) for part in (mcp, removed_hooks) if part.get("error")]
    return {
        "agent": config.name,
        "display_name": config.display_name,
        "write": write,
        "mcp": mcp,
        "hooks": removed_hooks,
        "found": found_anything,
        "changed": bool(mcp.get("removed")) or bool(removed_hooks.get("removed")),
        "ok": not errors_all,
        "errors": errors_all,
        "restart_hint": f"Restart {config.display_name} so it stops loading Link.",
    }


def _remove_hooks_reporting(path: Path, agent: str, *, write: bool) -> dict[str, object]:
    """remove_link_hooks, with any error it did not catch itself reported instead of raised."""
    from .agent_hooks import remove_link_hooks

    try:
        return remove_link_hooks(path, agent, write=write)
    except (OSError, ValueError) as exc:
        return {"path": str(path), "supported": True, "found": [], "removed": False,
                "error": f"{exc}; remove Link's hooks by hand"}


# `lnk disconnect` remembers the agents the person took Link out of, so
# `lnk setup` (run after every upgrade) does not wire them back in. A later
# `lnk connect` clears the mark. The file sits in the workspace's private
# .link-cache (never synced): it is about this machine's agents.
DISCONNECTED_FILE = Path(".link-cache") / "disconnected-agents.json"


def disconnected_agents(link_root: Path) -> list[str]:
    """Agents the person disconnected on purpose (canonical names)."""
    try:
        data = json.loads((link_root / DISCONNECTED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    names = data.get("agents") if isinstance(data, dict) else None
    return sorted({str(name) for name in names}) if isinstance(names, list) else []


def mark_disconnected(link_root: Path, agent: str, disconnected: bool) -> None:
    """Record (or clear) that this agent was disconnected; only in a workspace that exists."""
    name = _agent_by_name(agent).name
    current = disconnected_agents(link_root)
    wanted = sorted(set(current) | {name}) if disconnected else [n for n in current if n != name]
    if wanted == current or not link_root.is_dir():
        return
    path = link_root / DISCONNECTED_FILE
    try:
        if wanted:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(path, json.dumps({"agents": wanted}, indent=2) + "\n")
        else:
            path.unlink()
    except OSError:
        pass
