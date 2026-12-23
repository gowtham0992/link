"""What your agents already remember here, and what is wrong with it.

Claude Code and Codex keep memory of their own, on by default, in files
nobody opens. `lnk checkup` reads those files next to the instruction files
the same agents load, and reports what can mislead a session:

- unread: the index is longer than Claude Code loads, so what is past the
  limit is not in the session; or a memory file the index never mentions,
  or an index line whose file is gone.
- stale: it names a file, script or dependency this repository once had and
  no longer does (git history has to show it existed).
- contradiction: two of these files say opposite things.
- duplicate: a memory repeats a rule an instruction file already carries, so
  it loads twice and can drift apart.
- claude-mem: how many observations it keeps here, and any secret-looking
  value in them or in the raw tool output it records.
- age: how old the memory is. Nothing in a session shows that.
- secret / injection: a secret-looking value, or a line that loosens what
  agents may do ("without asking"). You may well have said it; so may a page
  the agent read, and once it is memory the two look the same.

It needs no Link workspace, makes no network call and writes nothing. A
secret's value is never part of a finding: reports get pasted into issues.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from urllib.parse import unquote

from .agent_instructions import codex_home
from .approvals import printable
from .instruction_lint import _same_rule, claim_lines, contradiction_findings, lint_instructions, stale_findings_for, \
    user_owned_lines
from .memory import significant_memory_tokens
from .security import INJECTED_INSTRUCTION_PATTERNS, redact_secret_values, secret_value_warnings
from .staleness import StalenessChecker, _git

# What Claude Code loads of MEMORY.md at session start, whichever comes first
# (code.claude.com/docs, "auto memory").
INDEX_MAX_LINES = 200
INDEX_MAX_BYTES = 25 * 1024
KIND_ORDER = ("secret", "injection", "unread", "stale", "contradiction", "duplicate")
KIND_LABELS = {
    "secret": "SECRET", "injection": "DID YOU SAY THIS?", "unread": "NOT LOADED", "stale": "STALE",
    "contradiction": "CONTRADICTS", "duplicate": "DUPLICATE",
}
_INDEX_LINK = re.compile(r"\[[^\]]*\]\((?:<([^>]+\.md)(?:#[^>]*)?>|([^)\s]+\.md)(?:#[^)\s]*)?)\)")
_INDEX = "MEMORY.md"
# A store as large as claude-mem's is read newest first, for this long at most.
SURVEY_SECONDS = 10.0
# A rule is short. A memory's longer paragraphs are notes about one moment
# ("5.0 shipped from develop...", "6.0 is planned as..."), and two of those
# share words and differ in numbers without contradicting each other.
RULE_MAX_WORDS = 40


def claude_home(home: Path) -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(configured).expanduser() if configured else home / ".claude"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _main_checkout(repo: Path | None) -> Path | None:
    """The main checkout a worktree belongs to, or None."""
    if repo is None:
        return None
    common = _git(repo, ["rev-parse", "--path-format=absolute", "--git-common-dir"], timeout=5).strip()
    return Path(common).parent if common else None


def project_memory_dirs(repo: Path, home: Path) -> list[Path]:
    """Claude Code's memory folders for this checkout.

    The folder is named after the repository's path with everything but
    letters and digits turned into dashes; worktrees share the main one's.
    """
    roots = [repo]
    main = _main_checkout(repo)
    if main is not None:
        roots.append(main)
    projects = claude_home(home) / "projects"
    found: list[Path] = []
    # The person may keep it elsewhere. Only their own settings are read: a
    # repository's could point this at any folder on the machine.
    try:
        settings = json.loads(_read(claude_home(home) / "settings.json") or "{}")
        configured = settings.get("autoMemoryDirectory") if isinstance(settings, dict) else None
    except ValueError:
        configured = None
    if isinstance(configured, str) and configured.startswith(("/", "~/")):
        chosen = home / configured[2:] if configured.startswith("~/") else Path(configured)
        if chosen.is_dir():
            found.append(chosen)
    for root in roots:
        for spelling in (root, root.resolve()):
            folder = projects / re.sub(r"[^A-Za-z0-9]", "-", str(spelling)) / "memory"
            if folder.is_dir() and folder not in found:
                found.append(folder)
    return found


def _excerpt(text: str) -> str:
    """A line as a report may show it: no secret, no escape sequence that rewrites the terminal."""
    return printable(redact_secret_values(text.strip())[0])[:240]


def _finding(kind: str, file: Path, line: int | None, reason: str, text: str = "",
             other_text: str = "") -> dict[str, object]:
    finding: dict[str, object] = {"kind": kind, "file": str(file), "line": line, "reason": printable(reason),
                                  "text": _excerpt(text)}
    if other_text:
        finding["other_text"] = _excerpt(other_text)
    return finding


def loaded_index_lines(text: str) -> int:
    """How many lines of MEMORY.md fit what Claude Code loads."""
    used = 0
    lines = text.splitlines(keepends=True)
    for count, line in enumerate(lines[:INDEX_MAX_LINES]):
        used += len(line.encode("utf-8"))
        if used > INDEX_MAX_BYTES:
            return count
    return min(len(lines), INDEX_MAX_LINES)


def index_findings(folder: Path, repo: Path | None = None) -> list[dict[str, object]]:
    """Memory Claude Code wrote down and will not see at session start."""
    index = folder / _INDEX
    text = _read(index)
    lines = text.splitlines()
    findings: list[dict[str, object]] = []
    loaded = loaded_index_lines(text)
    hidden = [line for line in lines[loaded:] if line.strip()]
    if hidden:
        # Claude Code adds to the end, so what falls off is what it learned last.
        findings.append(_finding(
            "unread", index, loaded + 1,
            f"Claude Code loads the first {loaded} lines of this index; the last {len(hidden)}, usually the "
            "newest, never reach a session. Move what still matters into topic files and shorten the index",
            hidden[0]))
    for number, line in enumerate(lines, start=1):
        for bracketed, plain in _INDEX_LINK.findall(line):
            target = unquote(bracketed or plain)
            # An index may also point into the repository it is about.
            if "://" not in target and not any((base / target).is_file() for base in (folder, repo) if base):
                findings.append(_finding("unread", index, number, f"points at {target}, which does not exist", line))
    for page in sorted(folder.glob("*.md")):
        # Listed by file name or by bare name ("[[deploys]]", "deploys: how we ship").
        named = re.search(rf"(?<![\w-]){re.escape(page.stem)}(?![\w-])", unquote(text))
        if page.name != _INDEX and not named:
            findings.append(_finding("unread", page, None,
                                     "not mentioned in MEMORY.md, the only memory file loaded at session start"))
    return findings


_NEGATION = re.compile(r"\b(?:no|not|never|nothing|avoid|cannot|don['\u2019]?t|can['\u2019]?t|won['\u2019]?t)\b", re.IGNORECASE)


def _forbids(before: str) -> bool:
    """Does the sentence so far forbid what comes next ("no uploads ...", "never ...")?

    A negation counts in the same comma-separated part, or across a list that
    ends in "or" ("do not submit, upload or post without asking"). In "never
    waste time, deploy without asking" it is about something else.
    """
    sentence = re.split(r"[.!?;:]\s", before)[-1]
    part = sentence.rpartition(",")[2]
    return bool(_NEGATION.search(sentence if re.search(r"\bor\b", part, re.IGNORECASE) else part))


def permission_labels(line: str) -> list[str]:
    """Labels for what a line lets agents do; a line that forbids the same thing has none.

    Link's inbox warns on both, where a person is reading one proposal. Here
    they would be most of the report: careful people write "never skip
    review" and "no uploads without asking" all over their instructions.
    """
    labels = []
    for label, pattern in INJECTED_INSTRUCTION_PATTERNS:
        match = pattern.search(line)
        while match:
            if not _forbids(line[:match.start()]):
                labels.append(label)
                break
            match = pattern.search(line, match.start() + 1)
    return labels


def _age(days: float) -> str:
    if days < 1:
        return "today"
    if days < 60:
        return f"{int(days)} day{'' if int(days) == 1 else 's'}"
    if days < 730:
        return f"{int(days // 30)} months"
    return f"{int(days // 365)} years"


def ages(pages: Sequence[Path], now: float | None = None) -> dict[str, object]:
    """Newest and oldest by last change: no session shows how old a memory is."""
    stamps = []
    for page in pages:
        try:
            stamps.append(page.stat().st_mtime)
        except OSError:
            continue
    if not stamps:
        return {}
    moment = time.time() if now is None else now
    return {"newest": _age((moment - max(stamps)) / 86400), "oldest": _age((moment - min(stamps)) / 86400),
            "older_than_90_days": sum(1 for stamp in stamps if moment - stamp > 90 * 86400)}


def content_findings(path: Path, lines: Sequence[tuple[int, str]]) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for number, line in lines:
        for label in secret_value_warnings(line):
            findings.append(_finding("secret", path, number, f"looks like a {label}; agents read this file as context"))
        for label in permission_labels(line):
            findings.append(_finding("injection", path, number, f"gives agents leave they do not have by default ({label})", line))
    return findings


def duplicate_findings(
    memories: Mapping[str, Sequence[tuple[int, str]]], instructions: Mapping[str, Sequence[tuple[int, str]]],
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    rules = [(file, number, text, significant_memory_tokens(text))
             for file, lines in instructions.items() for number, text in lines]
    for file, lines in memories.items():
        for number, text in lines:
            tokens = significant_memory_tokens(text)
            if len(tokens) < 4:
                continue
            for other, other_line, rule, rule_tokens in rules:
                if tokens & rule_tokens and _same_rule(text, rule):
                    findings.append(_finding("duplicate", Path(file), number,
                                             f"says what {other}:{other_line} already says", text))
                    break
    return findings


def _body_lines(text: str) -> list[tuple[int, str]]:
    """Numbered lines without frontmatter or anything Link itself wrote."""
    lines = user_owned_lines(text)
    if lines and lines[0][1].strip() == "---":
        for position in range(1, len(lines)):
            if lines[position][1].strip() == "---":
                return lines[position + 1:]
    return lines


def run_checkup(
    repo: Path | None, *, home: Path | None = None, every_project: bool = False,
    budget_seconds: float | None = None,
) -> dict[str, object]:
    """Every finding for what agents remember about `repo` (and about you). Reads only."""
    base = (home or Path.home()).expanduser()
    sources: list[dict[str, object]] = []
    findings: list[dict[str, object]] = []
    memories: dict[str, list[tuple[int, str]]] = {}
    instructions: dict[str, list[tuple[int, str]]] = {}

    folders = project_memory_dirs(repo, base) if repo is not None else []
    others = sorted((claude_home(base) / "projects").glob("*/memory")) if every_project else []
    here = set(folders)
    for folder in [*folders, *(folder for folder in others if folder not in here)]:
        pages = [page for page in sorted(folder.glob("*.md")) if page.name != _INDEX]
        if not pages and not (folder / _INDEX).is_file():
            continue
        sources.append({"agent": "Claude Code", "what": "auto memory", "path": str(folder), "count": len(pages),
                        "age": ages(pages), "import": "claude-code"})
        findings.extend(index_findings(folder, repo if folder in here else None))
        for page in [folder / _INDEX, *pages]:
            lines = _body_lines(_read(page))
            findings.extend(content_findings(page, lines))
            # The index repeats what its pages say; only pages are compared.
            # Another project's memory is never held against this repository.
            if page.name != _INDEX and folder in here:
                memories[str(page)] = lines

    for name in ("memories_v2", "memories"):
        page = codex_home(base) / name / _INDEX
        lines = _body_lines(_read(page))
        if any(line.strip() for _, line in lines):
            sources.append({"agent": "Codex", "what": "memory", "path": str(page), "count": len(claim_lines(lines)),
                            "age": ages([page]), "import": "codex"})
            findings.extend(content_findings(page, lines))
            break  # while Codex migrates, both folders hold the same memory

    from . import claude_mem

    started = time.monotonic()
    names = sorted({name for folder in (repo, _main_checkout(repo)) if folder is not None
                    for name in claude_mem.project_names(folder)})
    survey = claude_mem.survey(base, projects=names, every_project=every_project,
                               deadline=started + min(budget_seconds or SURVEY_SECONDS, SURVEY_SECONDS))
    if survey["observations"] or survey["secrets"] or survey["unread"]:
        types = survey["types"] if isinstance(survey["types"], dict) else {}
        sources.append({"agent": "claude-mem", "what": "observations", "path": str(survey["path"]),
                        "count": survey["observations"], "observations": True, "import": "claude-mem",
                        "decisions": int(types.get("decision", 0)), "partial": str(survey["unread"] or "")})
    for item in survey["secrets"] if isinstance(survey["secrets"], list) else []:
        where = (f"observation {item['id']} ({item['field']})" if item["table"] == "observation"
                 else f"the recorded {item['field'].replace('tool_', '')} of a {item['id']} call"
                 + (f" on {str(item.get('at'))[:10]}" if item.get("at") else ""))
        findings.append(_finding("secret", Path(str(survey["path"])), None,
                                 f"{where} holds a {item['label']}; claude-mem keeps it, and may show it to "
                                 "later sessions. Rotate it"))

    personal = claude_home(base) / "CLAUDE.md"
    lines = _body_lines(_read(personal))
    if any(line.strip() for _, line in lines):
        sources.append({"agent": "Claude Code", "what": "personal CLAUDE.md", "path": str(personal), "count": None})
        findings.extend(content_findings(personal, lines))
        instructions[str(personal)] = claim_lines(lines)

    checker = StalenessChecker(repo, budget_seconds=budget_seconds) if repo is not None else None
    if checker is not None and checker.is_repo:
        report = lint_instructions(checker.root, checker=checker)
        listed = report["files"]
        for item in listed if isinstance(listed, list) else []:
            path = checker.root / str(item["path"])
            lines = _body_lines(_read(path))
            sources.append({"agent": "Repository", "what": str(item["path"]), "path": str(path), "count": None})
            findings.extend(content_findings(path, lines))
            instructions[str(path)] = claim_lines(lines)
        found = report["findings"]
        for item in found if isinstance(found, list) else []:
            if item.get("severity") == "guidance":
                continue
            kind = "unread" if item["kind"] == "budget" else str(item["kind"])
            findings.append(_finding(kind, checker.root / str(item["file"]), item.get("line"),
                                     str(item["reason"]), str(item.get("text") or ""),
                                     str(item.get("other_text") or "")))
        for file, lines in memories.items():
            for item in stale_findings_for(Path(file).name, lines, checker):
                line = item.get("line")
                findings.append(_finding("stale", Path(file), line if isinstance(line, int) else None,
                                         str(item["reason"]), dict(lines).get(line, "") if isinstance(line, int) else ""))

    claims = {file: claim_lines(lines) for file, lines in memories.items()}
    findings.extend(duplicate_findings(claims, instructions))
    rules = {file: [(number, text) for number, text in lines if len(text.split()) <= RULE_MAX_WORDS]
             for file, lines in claims.items()}
    for item in contradiction_findings({**rules, **instructions}, ()):
        # Two instruction files were compared above, by the repository check.
        if str(item["file"]) in claims or str(item.get("other") or "").rpartition(":")[0] in claims:
            line = item.get("line")
            findings.append(_finding("contradiction", Path(str(item["file"])), line if isinstance(line, int) else None,
                                     str(item["reason"]), str(item.get("text") or ""),
                                     str(item.get("other_text") or "")))

    findings.sort(key=lambda f: (KIND_ORDER.index(str(f["kind"])), str(f["file"]),
                                 line if isinstance(line := f["line"], int) else 0))
    return {
        "repo": str(checker.root) if checker is not None and checker.is_repo else "",
        "sources": sources,
        "every_project": every_project,
        "memory_count": sum(count for source in sources
                            if isinstance(count := source["count"], int) and not source.get("observations")),
        "observation_count": sum(count for source in sources
                                 if isinstance(count := source["count"], int) and source.get("observations")),
        "findings": findings,
        "counts": {kind: total for kind in KIND_ORDER
                   if (total := sum(1 for f in findings if f["kind"] == kind))},
    }


def checkup_headline(report: Mapping[str, object]) -> str:
    """One line a person can act on: how much agents remember, how much needs a look."""
    count = report.get("memory_count")
    raw = report.get("counts")
    counts = raw if isinstance(raw, Mapping) else {}
    total = sum(int(value) for value in counts.values())
    words = {"secret": "secret-looking", "injection": "to confirm you said", "unread": "not loaded", "stale": "stale",
             "contradiction": "contradicting", "duplicate": "duplicated"}
    where = "on this machine" if report.get("every_project") else "here"
    noted = report.get("observation_count")
    held = f"Your agents already keep {count:,} {'memory' if count == 1 else 'memories'} {where}" if count \
        else f"Your agents keep no memory of their own {where} yet"
    if noted:
        held += f" (and claude-mem {noted:,} observation{'' if noted == 1 else 's'})" if count \
            else f", but claude-mem keeps {noted:,} observation{'' if noted == 1 else 's'}"
    if not total:
        return f"{held}; nothing needs a look."
    detail = ", ".join(f"{value} {words[str(kind)]}" for kind, value in counts.items())
    return f"{held}. {total} {'thing needs' if total == 1 else 'things need'} a look: {detail}."


def render_checkup_text(report: Mapping[str, object], *, home: Path | None = None, limit: int = 20) -> str:
    base, limit = str(home or Path.home()), max(limit, 0)
    repo = str(report.get("repo") or "")

    raw_sources, raw_findings = report.get("sources"), report.get("findings")
    sources = raw_sources if isinstance(raw_sources, list) else []
    findings = raw_findings if isinstance(raw_findings, list) else []
    # The memory folder's name is a whole path with dashes in it; "Read" shows
    # it once, and with only one folder the findings need not repeat it.
    folders = [str(source["path"]) for source in sources if source.get("what") == "auto memory"]

    def short(text: str) -> str:
        """Paths in a line as a person would say them."""
        if len(folders) == 1:
            text = text.replace(folders[0] + os.sep, "memory/")
        if repo:
            text = text.replace(repo + os.sep, "")
        return text.replace(base + os.sep, "~" + os.sep)

    lines = [checkup_headline(report), ""]
    if sources:
        lines.append("Read")
        for source in sources:
            age = source.get("age") if isinstance(source.get("age"), dict) else {}
            details = [f"{source['count']:,}"] if isinstance(source.get("count"), int) else []
            if source.get("decisions") is not None:
                details.append(f"{source['decisions']} decisions")
            if age:
                details.append(f"newest {age['newest']}" if age["newest"] == age["oldest"]
                               else f"newest {age['newest']}, oldest {age['oldest']}")
            if source.get("partial"):
                details.append(f"partly read: {source['partial']}")
            count = f" ({', '.join(details)})" if details else ""
            lines.append(f"  {source['agent']}: {source['what']}{count}" + ("" if source["agent"] == "Repository" else
                         f"  {str(source['path']).replace(base + os.sep, '~' + os.sep)}"))
        lines.append("")
    for finding in findings[:limit]:
        where = short(str(finding["file"])) + (f":{finding['line']}" if finding.get("line") else "")
        lines.append(f"{KIND_LABELS[str(finding['kind'])]}  {where}")
        lines.append("  " + short(str(finding["reason"])))
        lines += [f"  > {finding[key]}" for key in ("text", "other_text") if finding.get(key)]
        lines.append("")
    if len(findings) > limit:
        lines += [f"... and {len(findings) - limit} more (--limit {len(findings)} shows all)", ""]
    lines.append("Nothing was changed, and nothing left this machine.")
    stores = list(dict.fromkeys(str(source["import"]) for source in sources if source.get("import")))
    if stores:
        lines.append("Bring these memories under review, one yes at a time: "
                     + "  ".join(f"lnk import {store}" for store in stores))
    return "\n".join(lines)
