"""Shared memory logic for Link CLI, HTTP, and MCP runtimes."""
from __future__ import annotations

import fnmatch
import json
import functools
import math
import re
import threading
import unicodedata
import urllib.parse
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .project_scope import (
    _TOKEN_FOLD_PAIRS,
    _TOKEN_MARKS,
    _compose,
    _slug_fold,
    default_project_for_target,  # noqa: F401 - re-exported; callers import it from memory
    memory_visible_for_project,
    normalize_project,
    parse_applies_when,
    slugify,
)
from .consolidate import memory_backlog_summary
from .files import atomic_write_text
from .nli import CONTRADICTION_THRESHOLD, ContradictionScorer, load_contradiction_scorer
from .provenance import add_anchors_to_page, anchors_enabled, detect_repo_root
from .commit_pin import commit_pin

from .enforce_rules import MAX_ENFORCE_RULES, parse_enforce_rule, suggest_enforce_rules
from .semantic import semantic_confidence_cap, semantic_match_points
from .security import injected_instruction_warnings, looks_like_password_note, secret_value_warnings
from .frontmatter import (
    csv_values,
    frontmatter_int,
    frontmatter_string,
    meta_tags,
    parse_frontmatter,
    update_frontmatter_fields,
    yaml_list,
)
from .mcp_verify import display_command
from .log import redact_log_references
from .operations import operation_journal
from .wiki import (
    WIKILINK_RE,
    build_backlinks,
    load_backlinks_index,
)


def _project_commit_pin(project: str) -> str:
    """The commit a project memory is true at, when it is written inside that project.

    Only a checkout of the memory's own project counts: an MCP server started
    from another folder would otherwise pin a claim to the wrong history.
    """
    if not project or not anchors_enabled():
        return ""
    root = detect_repo_root()
    if root is None or default_project_for_target(root) != project:
        return ""
    return commit_pin(root)


MEMORY_TYPES = ("preference", "decision", "project", "fact", "note", "procedure")
MEMORY_SCOPES = ("user", "project", "global")
MEMORY_VISIBILITIES = ("private", "project", "team")
MEMORY_REVIEW_STATUSES = ("pending", "reviewed", "needs_update")
MEMORY_PROPOSAL_MIN_SCORE = 70
MEMORY_RECALL_MIN_SCORE = 2
MEMORY_CONFLICT_TYPES = {"preference", "decision", "project", "fact"}
MEMORY_STOPWORDS = {
    "about",
    "after",
    "agent",
    "agents",
    "also",
    "and",
    "are",
    "because",
    "before",
    "being",
    "does",
    "done",
    "for",
    "from",
    "has",
    "have",
    "into",
    "link",
    "memory",
    "more",
    "not",
    "now",
    "our",
    "prefer",
    "prefers",
    "project",
    "should",
    "that",
    "the",
    "their",
    "this",
    "use",
    "user",
    "users",
    "want",
    "wants",
    "when",
    "with",
    "work",
}
NEGATION_TERMS = {
    "avoid",
    "disable",
    "disabled",
    "disallow",
    "dont",
    "don't",
    "never",
    "no",
    "not",
    "without",
}
# How a question is asked, not what it is about. Left in, "what is the
# branch policy" needed "what" in a memory's head to rate strong, so ordinary
# questions were capped at moderate and "where do I push" scored nothing.
MEMORY_STOPWORDS |= {
    "what", "which", "where", "when", "who", "whom", "whose", "why", "how",
    "does", "did", "can", "could", "would", "should", "shall", "will",
    "are", "was", "were", "our", "you", "your", "they", "them", "their",
    "per", "via",
}
CONFLICT_OPTION_GROUPS = {
    "branch_policy": {"develop", "direct", "feature", "main", "master", "trunk"},
    "storage_policy": {"cloud", "hosted", "local", "offline", "remote"},
    "theme": {"dark", "light", "system"},
    "install_method": {"brew", "global", "homebrew", "pipx", "system", "venv", "virtualenv"},
    "release_channel": {"github", "mcp", "pypi"},
}
CONFLICT_GROUP_CONTEXT = {
    "branch_policy": {"branch", "branches", "commit", "commits", "git", "merge", "pr", "pull", "push"},
    "storage_policy": {"agent", "agents", "backend", "data", "memory", "storage", "sync", "wiki"},
    "theme": {"background", "mode", "theme", "ui"},
    "install_method": {"install", "installer", "mcp", "package", "pip", "python", "setup"},
    "release_channel": {"package", "publish", "registry", "release", "version"},
}
MEMORY_QUERY_EQUIVALENTS = (
    {"auth", "authentication", "authorization", "login", "signin", "sign-in", "oauth", "sso"},
    {"setup", "install", "installation", "configure", "configuration", "onboarding", "bootstrap"},
    {"release", "publish", "publishing", "version", "tag", "pypi", "registry"},
    {"branch", "branches", "pr", "pull", "merge", "develop", "main"},
    {"agent", "assistant", "llm", "model", "copilot", "codex", "claude", "cursor"},
    {"memory", "remember", "recall", "preference", "context", "profile"},
    {"ui", "ux", "interface", "web", "viewer", "dashboard"},
    {"fast", "speed", "latency", "performance", "quick", "responsive"},
)
MemoryLogWriter = Callable[[str, str, str, list[str]], None]
BacklinkRebuilder = Callable[[], bool]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def default_memory_visibility(scope: str) -> str:
    """Return the safest sharing visibility for a memory scope."""
    return "project" if scope == "project" else "private"


def normalize_memory_visibility(scope: str, visibility: object | None = None) -> str:
    value = str(visibility or "").strip().lower()
    if not value:
        return default_memory_visibility(scope)
    if value not in MEMORY_VISIBILITIES:
        raise ValueError(f"visibility must be one of: {', '.join(MEMORY_VISIBILITIES)}")
    return value


def memory_title(text: str, explicit_title: str | None = None) -> str:
    if explicit_title and explicit_title.strip():
        return explicit_title.strip()
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "Memory")
    # Numbered steps ("1. Run the script ...") would otherwise title the
    # memory "1" — the enumeration marker is not the sentence.
    first_line = re.sub(r"^(?:\d+[.)]\s+|step\s+\d+\s*[:.]\s*)", "", first_line, flags=re.IGNORECASE) or first_line
    first_sentence = re.split(r"(?<=[.!?])\s+", first_line, maxsplit=1)[0].strip()
    if len(first_sentence) <= 70:
        return first_sentence.rstrip(".")
    return first_sentence[:67].rstrip() + "..."


_ASCII_TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")


def _token_unspaced(character: str) -> bool:
    """Scripts written without spaces between words.

    Han and kana, plus Thai, Lao, Tibetan, Myanmar, and Khmer. A sentence in
    any of these arrives as one run, so it is segmented into bigrams rather
    than kept as a single token nothing could ever match.
    """
    code = ord(character)
    return (
        0x0E00 <= code <= 0x0EFF      # Thai, Lao
        or 0x0F00 <= code <= 0x0FFF   # Tibetan
        or 0x1000 <= code <= 0x109F   # Myanmar
        or 0x1780 <= code <= 0x17FF   # Khmer
        or 0x3040 <= code <= 0x30FF   # kana
        or 0x3400 <= code <= 0x4DBF   # CJK ext A
        or 0x4E00 <= code <= 0x9FFF   # CJK unified
        or 0xF900 <= code <= 0xFAFF   # CJK compatibility
    )


def _substring_script(value: str) -> bool:
    """True when whole-word matching cannot work for this text.

    Scripts without spaces (see _token_unspaced) have no word boundaries, and
    Korean attaches particles to words ("배포" is written "배포는"). Such
    query words match as substrings, the way 3.x matched everything.
    """
    return any(
        _token_unspaced(character) or 0xAC00 <= ord(character) <= 0xD7AF
        or 0x1100 <= ord(character) <= 0x11FF or 0x3130 <= ord(character) <= 0x318F
        for character in value
    )


def _unicode_memory_tokens(value: str) -> set[str]:
    """Tokenize text that is not plain ASCII.

    Three things go wrong if this is skipped, and all three are invisible to
    anyone working in English:

    - Scripts without spaces (Han, kana) never split, so a whole sentence
      becomes one token that no query can match. They are cut into overlapping
      character bigrams instead - the dictionary-free approach Lucene's
      CJKAnalyzer and Elasticsearch's built-in cjk analyzer take, so
      "java C1C2C3C4" becomes java, C1C2, C2C3, C3C4. Hangul is left as whole
      words since Korean is written with spaces.
    - Accents make a word unfindable by its unaccented spelling, so
      "déploiement" and "deploiement" are different tokens. Latin accents are
      folded away. Combining marks in Indic and other scripts are vowels, not
      accents, and are kept - stripping them turns "मंगलवार" into "गलव".
    - The three-character floor is an English heuristic. Other scripts pack a
      word into one or two characters, so it would erase them wholesale.
    """
    lowered = value.lower()
    for source, replacement in _TOKEN_FOLD_PAIRS.items():
        if source in lowered:
            lowered = lowered.replace(source, replacement)
    tokens: set[str] = set()
    buffer: list[str] = []
    base_is_latin = False

    def flush() -> None:
        if not buffer:
            return
        # Recompose before slicing: NFKD splits voiced kana into base plus a
        # combining mark that also sits in the unspaced range, so slicing the
        # decomposed run cut デプロイ into デ, プ, ゙フ, ゚ロ, ロイ.
        run = _compose("".join(buffer))
        buffer.clear()
        cursor = 0
        while cursor < len(run):
            if _token_unspaced(run[cursor]):
                end = cursor
                while end < len(run) and _token_unspaced(run[end]):
                    end += 1
                block = run[cursor:end]
                if len(block) == 1:
                    tokens.add(_compose(block))
                else:
                    tokens.update(
                        _compose(block[index:index + 2]) for index in range(len(block) - 1)
                    )
                cursor = end
                continue
            end = cursor
            while end < len(run) and not _token_unspaced(run[end]):
                end += 1
            chunk = _compose(run[cursor:end])
            if len(chunk) >= (3 if chunk.isascii() else 2):
                tokens.add(chunk)
            cursor = end

    for character in unicodedata.normalize("NFKD", lowered):
        if unicodedata.category(character) in _TOKEN_MARKS:
            if not base_is_latin:
                buffer.append(character)
            continue
        if character.isalnum():
            base_is_latin = character.isascii()
            buffer.append(character)
            continue
        flush()
        base_is_latin = False
    flush()
    return tokens


# Shared with wiki full-text search, which must segment text the same way.
unicode_memory_tokens = _unicode_memory_tokens


# Two-character tokens are dropped as noise, which also dropped every
# acronym: "which CI system do we run" had nothing to match. Kept when written
# in capitals (CI, DB, PR), when a letter meets a digit (S3, K8), or when one
# of these common engineering acronyms is typed in lowercase. "go" and "it"
# stay out: they are ordinary words far more often than names.
_ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z][A-Z0-9]|[A-Za-z][0-9]|[0-9][A-Za-z])(?![A-Za-z0-9])")
_KNOWN_ACRONYMS = frozenset({
    "ci", "cd", "db", "ui", "ux", "pr", "qa", "os", "ip", "js", "ts", "ai", "ml", "vm", "s3", "k8", "tz",
})


_ACRONYM_WORD_SPLIT = re.compile(r"[^a-z0-9]+")


def _acronym_tokens(value: str) -> set[str]:
    found = {match.lower() for match in _ACRONYM_RE.findall(value)}
    # One split and a set intersection: the same [a-z0-9] word boundaries as
    # a per-acronym regex search, which cost 17 searches per field and was
    # most of a cold recall on a large store.
    found |= _KNOWN_ACRONYMS.intersection(_ACRONYM_WORD_SPLIT.split(value.lower()))
    return found


def memory_tokens(value: str) -> set[str]:
    # ASCII text needs no folding, no mark handling, and no segmentation, so
    # it keeps the original path: byte-identical tokens, no added cost.
    if value.isascii():
        words = _ASCII_TOKEN_SPLIT.split(value.lower())
        tokens = {token for token in words if len(token) >= 3}
        # The acronym split is this same split; reuse it.
        tokens |= _KNOWN_ACRONYMS.intersection(words)
        tokens |= {match.lower() for match in _ACRONYM_RE.findall(value)}
        return tokens
    return _unicode_memory_tokens(value) | _acronym_tokens(value)


def compact_memory_text(value: str) -> str:
    """Normalized word stream used as a claim's identity.

    Dedupe keys, proposal fingerprints and text-containment checks all read
    this. It used to keep only [a-z0-9], so any Japanese, Hindi, Arabic or
    Cyrillic claim compacted to the empty string: three distinct proposals
    collapsed into one and unrelated claims shared a fingerprint. ASCII text
    takes the original path byte for byte, so every stored fingerprint and
    dismissal stays valid; other scripts keep their letters, with Latin
    accents folded the same way the tokenizer folds them.
    """
    if value.isascii():
        return " ".join(
            token
            for token in re.split(r"[^a-z0-9]+", value.lower())
            if token
        )
    return " ".join(_slug_fold(value).replace("-", " ").split())


def proposal_fingerprint(memory: str) -> str:
    """Stable identity for a proposed memory across captures and sessions.

    Keyed on the normalized token stream so cosmetic differences (case,
    punctuation, whitespace) don't defeat dedup when the same claim is
    re-mined from a longer transcript of the same conversation.
    """
    import hashlib

    compact = compact_memory_text(str(memory or ""))
    return hashlib.sha256(compact.encode("utf-8")).hexdigest()[:16]


def is_interrogative(text: str) -> bool:
    """True when the sentence is a question, not a statement.

    Questions from quizzes, debugging back-and-forth, and rubber-ducking
    ("number of walkers is always fixed?") read as durable directives to the
    cue regexes because they can contain "always"/"never"; a question is
    never a preference the user asserted.
    """
    stripped = str(text or "").strip().rstrip("\"'”’)]}»")
    return stripped.endswith("?")


def significant_memory_tokens(value: str) -> set[str]:
    return {
        token
        for token in memory_tokens(value)
        if token not in MEMORY_STOPWORDS
    }


@functools.lru_cache(maxsize=131_072)
def stem_memory_token(token: str) -> str:
    """Light deterministic suffix stemming so close paraphrases still match.

    Intentionally tiny: no dictionaries, no language models, no external
    services. Enough to make "committing" match "commit" and "answers"
    match "answer" without changing Link's local-first story.
    """
    if not token.isascii():
        return token
    stem = token
    if stem.endswith("ies") and len(stem) - 3 >= 3:
        stem = stem[:-3] + "y"  # policies -> policy
    else:
        for suffix in ("ing", "ed", "es", "s"):
            if stem.endswith(suffix) and len(stem) - len(suffix) >= 3:
                stem = stem[: -len(suffix)]
                if suffix in {"ing", "ed"} and len(stem) >= 4 and stem[-1] == stem[-2] and stem[-1] not in "lsz":
                    stem = stem[:-1]  # committing -> committ -> commit
                break
    # A final silent e is dropped so both forms of a word meet:
    # license/licensed -> licens, package/packages -> packag.
    if stem.endswith("e") and len(stem) >= 5:
        stem = stem[:-1]
    return stem


def stemmed_memory_tokens(tokens: set[str]) -> set[str]:
    return {stem_memory_token(token) for token in tokens}


def memory_recall_confidence(record: Mapping[str, object], query: str) -> str:
    """Classify how strongly a recalled memory matches the query.

    Lexical recall can surface a memory on one incidental shared word. The
    confidence label lets agents treat weak matches as hints to verify with
    the user instead of facts to act on.

    - strong: the query appears verbatim in the title/TLDR, or every
      significant query token appears in the memory head (title/TLDR/tags).
    - moderate: at least half of the significant query tokens appear
      anywhere in the memory, or a significant query token appears in the
      title (the intent-bearing summary of the memory).
    - weak: everything else that still crossed the recall score floor.
    """
    q = query.lower().strip()
    significant = stemmed_memory_tokens(significant_memory_tokens(q))
    title = str(record.get("title", "")).lower()
    tldr = str(record.get("tldr", "")).lower()
    tags = " ".join(str(tag).lower() for tag in record.get("tags", []))
    trigger = str(record.get("trigger") or "").lower()
    if trigger:
        tldr = f"{tldr} {trigger}".strip()
    if q and len(q.split()) >= 2 and (_contains_phrase(title, q) or _contains_phrase(tldr, q)):
        return "strong"
    if not significant:
        return "weak"
    title_tokens = cached_stems(cached_field_tokens(title))
    head_tokens = title_tokens | cached_stems(
        cached_field_tokens(tldr) | cached_field_tokens(tags)
    )
    all_tokens = head_tokens | cached_stems(cached_field_tokens(str(record.get("body", ""))))
    # One shared content word is never strong evidence on its own: with
    # question words no longer counted, "can you deploy it" is just "deploy",
    # and a memory titled with that word is a candidate, not an answer.
    if len(significant) >= 2 and significant <= head_tokens:
        return "strong"
    matched = significant & all_tokens
    if len(matched) >= 2 and len(matched) / len(significant) >= 0.5:
        return "moderate"
    if significant & title_tokens:
        return "moderate"
    return "weak"


def _contains_phrase(text: str, phrase: str) -> bool:
    """Whole-word containment: "main" is not inside "maintain"."""
    if text.isascii() and phrase.isascii():
        return re.search(rf"(?<![A-Za-z0-9_]){re.escape(phrase)}(?![A-Za-z0-9_])", text) is not None
    if _substring_script(phrase):
        return phrase in text
    # A letter from a script without spaces is a boundary too: "vault" is a
    # whole word in "鍵はvaultに保存する".
    for match in re.finditer(re.escape(phrase), text):
        before = text[match.start() - 1] if match.start() else ""
        after = text[match.end()] if match.end() < len(text) else ""
        if not _word_character(before) and not _word_character(after):
            return True
    return False


def _word_character(character: str) -> bool:
    return bool(character) and (character.isalnum() or character == "_") and not _substring_script(character)


def expanded_memory_query_tokens(value: str) -> set[str]:
    """Return query tokens plus small local synonyms for agent-memory recall.

    This is intentionally tiny and deterministic. It catches common developer
    paraphrases without adding embeddings, model calls, or external services.
    """
    tokens = significant_memory_tokens(value)
    expanded = set(tokens)
    for group in MEMORY_QUERY_EQUIVALENTS:
        if tokens & group:
            expanded.update(group)
    return expanded


# Negation words in common spaced languages, matched as whole words.
NEGATION_WORDS_MULTILINGUAL = {
    "nunca", "jamás", "jamas", "jamais", "nicht", "nie", "niemals", "kein", "keine",
    "não", "nao", "niet", "nooit", "inte", "aldrig", "ikke",
    "не", "никогда", "нельзя", "ні", "ніколи", "nigdy",
    "नहीं", "मत", "कभी", "لا", "ليس", "أبدا", "لن", "değil", "asla",
    "không", "đừng", "tidak", "jangan", "huwag",
}
# Left out on purpose: "non", "mai" and "hindi" are also ordinary English
# words ("non-blocking", "the Hindi docs"); counting them would invent
# negations in English claims.
# Scripts written without spaces carry negation inside words, so these match
# as substrings: Japanese ない/ません/禁止/決して, Chinese 不/别/禁止/勿,
# Korean 않/못/금지/말.
NEGATION_SUBSTRINGS_UNSPACED = (
    "ない", "ません", "禁止", "決して", "するな", "不", "别", "別", "勿", "않", "못", "금지", "마세요", "말고",
)
# Everyday words that contain a marker without negating anything: 特别
# "especially", 区别 "difference", 個別 "individual", 危ない "dangerous",
# 少ない "few", 不具合 "bug", 不可欠 "essential". Removed before the check, so
# "发布前特别要运行测试" does not read as the opposite of "发布前运行测试".
_NEGATION_FALSE_COMPOUNDS = (
    "特别", "特別", "区别", "區別", "区別", "分别", "分別", "个别", "個別", "差别", "差別", "告别", "告別",
    "类别", "類別", "级别", "級別", "识别", "識別", "性别", "性別", "别名", "別名", "別途", "別々", "別の",
    "危ない", "少ない", "切ない", "仕方ない", "不具合", "不可欠", "不安", "不動産",
)


def has_negation(value: str) -> bool:
    # macOS and phones type don\u2019t, which is the same word as don't.
    value = value.replace("\u2019", "'")
    compact = compact_memory_text(value)
    tokens = set(compact.split())
    if tokens & NEGATION_TERMS:
        return True
    if re.search(r"\b(?:do not|does not|did not|should not|don't|can't|cannot)\b", value, re.IGNORECASE):
        return True
    if tokens & NEGATION_WORDS_MULTILINGUAL:
        return True
    padded = f" {compact} "
    if " ne " in padded and " pas " in padded:
        return True  # French ne ... pas
    if value.isascii():
        return False
    stripped = value
    for compound in _NEGATION_FALSE_COMPOUNDS:
        if compound in stripped:
            stripped = stripped.replace(compound, " ")
    return any(cue in stripped for cue in NEGATION_SUBSTRINGS_UNSPACED)


# Options that are only options inside a phrase. Bare, "release" and
# "development" turned "release notes" and "local development" into branch
# policies, and supersession then archived unrelated memories.
CONFLICT_QUALIFIED_OPTIONS = {
    "branch_policy": {
        "release": re.compile(r"\breleases?\s+branch", re.IGNORECASE),
        "development": re.compile(r"\bdevelopment\s+branch", re.IGNORECASE),
    },
}


def _extract_option_groups(value: str) -> dict[str, set[str]]:
    tokens = memory_tokens(value)
    groups: dict[str, set[str]] = {}
    for group, options in CONFLICT_OPTION_GROUPS.items():
        matches = tokens & options
        for option, phrase in CONFLICT_QUALIFIED_OPTIONS.get(group, {}).items():
            if phrase.search(value):
                matches = matches | {option}
        if matches:
            groups[group] = matches
    return groups


def _extract_preference_pairs(value: str) -> list[tuple[set[str], set[str]]]:
    pairs: list[tuple[set[str], set[str]]] = []
    patterns = (
        r"\bprefer(?:s|red)?\s+(?P<preferred>.+?)\s+over\s+(?P<rejected>.+?)(?:[.;]|$)",
        r"\buse\s+(?P<preferred>.+?)\s+instead\s+of\s+(?P<rejected>.+?)(?:[.;]|$)",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, value, flags=re.IGNORECASE):
            preferred = significant_memory_tokens(match.group("preferred"))
            rejected = significant_memory_tokens(match.group("rejected"))
            if preferred and rejected:
                pairs.append((preferred, rejected))
    return pairs


def slim_memory(record: Mapping[str, object]) -> dict[str, object]:
    return {key: value for key, value in record.items() if key not in {"body", "context", "evidence"}}


def memory_claim_text(record: Mapping[str, object]) -> str:
    """The memory's core claim: head fields plus the `## Memory` section.

    Similarity checks (duplicates, conflicts, echoes) must compare claims,
    not whole pages: the page template's boilerplate sections dilute token
    overlap and let real duplicates and contradictions slip through.
    """
    return " ".join([
        str(record.get("title") or ""),
        str(record.get("tldr") or ""),
        str(record.get("snippet") or ""),
        procedure_steps_excerpt(str(record.get("body") or ""), max_chars=1200),
    ])


def procedure_steps_excerpt(body: str, max_chars: int = 800) -> str:
    """Bounded steps text for a procedure memory (its Memory section)."""
    text = str(body or "")
    marker = "## Memory"
    start = text.find(marker)
    if start >= 0:
        start += len(marker)
        end = text.find("\n## ", start)
        text = text[start:end] if end > start else text[start:]
    text = text.strip()
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + " …"
    return text


def memory_quarantined(record: Mapping[str, object]) -> bool:
    """An imported memory nobody on this machine has reviewed yet.

    Team-sync brings teammates' memories in with `imported_from: team` and
    `review_status: pending`. Until the user reviews one it is their
    teammate's claim, not theirs: it shows in the review inbox, and recall,
    briefs and the write gates leave it alone.
    """
    if not str(record.get("imported_from") or "").strip():
        return False
    return str(record.get("review_status") or "pending").lower() in {"pending", "needs_review"}


def is_active_memory(record: Mapping[str, object]) -> bool:
    return (
        str(record.get("status") or "active").lower() not in {"archived", "stale"}
        and not memory_expired(record)
        and not memory_quarantined(record)
    )


def _parse_date_field(value: object, field: str) -> date | None:
    text = str(value or "").strip().strip('"')
    if not text:
        return None
    if not DATE_RE.match(text):
        raise ValueError(f"{field} must use YYYY-MM-DD")
    return date.fromisoformat(text)


def _parse_review_date(value: object) -> date | None:
    return _parse_date_field(value, "review_after")


def _parse_expires_date(value: object) -> date | None:
    return _parse_date_field(value, "expires_at")


def _today(today: str | None = None) -> date:
    return _parse_review_date(today) if today else date.today()


# Trust lifecycle: how long each memory type stays trusted before Link asks
# the user to reconfirm it (months). Project context rots fastest — repos
# change tooling in weeks; decisions and stable facts hold the longest.
# Review re-arms the window; nothing is ever archived or hidden by age —
# an aged memory is *labeled* due for review, honestly, on every surface.
MEMORY_REVIEW_INTERVAL_MONTHS: dict[str, int] = {
    "preference": 6,
    "decision": 12,
    "fact": 12,
    "note": 6,
    "procedure": 6,
    "project": 3,
}
DEFAULT_REVIEW_INTERVAL_MONTHS = 6


def _add_months(base: date, months: int) -> date:
    month_index = base.month - 1 + months
    year = base.year + month_index // 12
    month = month_index % 12 + 1
    # Clamp the day for short months (Jan 31 + 1 month -> Feb 28).
    day = min(base.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                         31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def default_review_after(memory_type: str, from_date: str | None = None) -> str:
    """The date this memory type should be reconfirmed, from from_date/today."""
    interval = MEMORY_REVIEW_INTERVAL_MONTHS.get(
        str(memory_type or "").strip().lower(), DEFAULT_REVIEW_INTERVAL_MONTHS
    )
    base = _today(str(from_date)[:10] if from_date else None)
    return _add_months(base, interval).isoformat()


def memory_active_at(record: Mapping[str, object], as_of: str) -> bool:
    """Whether this memory was active on a given YYYY-MM-DD date.

    Reconstructs history from existing lifecycle fields: capture date,
    archive date (supersession archives the predecessor), and expiry.
    Archived records without an archive date cannot be placed in time and
    are treated as inactive.
    """
    day = _parse_date_field(as_of, "as_of")
    captured = _memory_date(record.get("date_captured"))
    if captured is not None and captured.date() > day:
        return False
    status = str(record.get("status") or "active").lower()
    if status == "archived":
        archived = _memory_date(record.get("archived_at"))
        if archived is None or archived.date() <= day:
            return False
    elif status == "stale":
        # Nothing records when a memory went stale, so it cannot be placed
        # in time; like an undated archive, it is treated as inactive.
        return False
    if memory_expired(record, today=as_of):
        return False
    if memory_quarantined(record):
        return False
    return True


def memory_expired(record: Mapping[str, object], today: str | None = None) -> bool:
    """Return true when a memory has passed its optional expiry date."""
    try:
        expires = _parse_expires_date(record.get("expires_at"))
    except ValueError:
        return False
    return expires is not None and expires <= _today(today)


def extract_tldr(body: str) -> str:
    match = re.search(r">\s*\*\*TLDR:\*\*\s*(.+)", body)
    return match.group(1).strip() if match else ""


def first_body_snippet(body: str) -> str:
    for line in body.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith(">"):
            return stripped[:200]
    return ""


def _heading_title(body: str) -> str:
    match = re.search(r"^#\s+(.+)", body, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _frontmatter_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def memory_record_from_page(wiki_dir: Path, path: Path, include_body: bool = True) -> dict[str, object]:
    wiki_root = wiki_dir.expanduser().resolve()
    path = path.expanduser().resolve()
    text = path.read_text(encoding="utf-8", errors="replace")
    meta, body = parse_frontmatter(text)
    title = meta.get("title") or _heading_title(body) or memory_title(body) or path.stem
    scope = str(meta.get("scope") or "user").lower()
    try:
        visibility = normalize_memory_visibility(scope, meta.get("visibility"))
    except ValueError:
        visibility = str(meta.get("visibility") or "")
    record: dict[str, object] = {
        "name": path.stem,
        "path": f"wiki/{path.relative_to(wiki_root).as_posix()}",
        "title": title,
        "memory_type": meta.get("memory_type") or "note",
        "scope": scope,
        "visibility": visibility,
        "project": normalize_project(str(meta.get("project", ""))),
        "status": meta.get("status") or "active",
        "date_captured": meta.get("date_captured", ""),
        "updated_at": meta.get("updated_at", ""),
        "update_count": meta.get("update_count", "0"),
        "last_update_source": meta.get("last_update_source", ""),
        "archived_at": meta.get("archived_at", ""),
        "archive_reason": meta.get("archive_reason", ""),
        "restored_at": meta.get("restored_at", ""),
        "source": meta.get("source", ""),
        "review_status": meta.get("review_status") or "pending",
        "reviewed_at": meta.get("reviewed_at", ""),
        "review_after": meta.get("review_after", ""),
        "expires_at": meta.get("expires_at", ""),
        "review_note": meta.get("review_note", ""),
        "trigger": str(meta.get("trigger") or ""),
        "context": str(meta.get("context") or ""),
        "applies_when": str(meta.get("applies_when") or ""),
        "supersedes": str(meta.get("supersedes") or ""),
        "superseded_by": str(meta.get("superseded_by") or ""),
        "imported_from": str(meta.get("imported_from") or "").strip(),
        "originally_imported_from": str(meta.get("originally_imported_from") or "").strip(),
        # The words a memory was made from, and where an imported one came
        # from (capture.memory_provenance); checked by lnk stale --imports.
        "evidence": str(meta.get("evidence") or ""),
        "origin": str(meta.get("origin") or "").strip(),
        "origin_revision": str(meta.get("origin_revision") or "").strip(),
        # `<commit>@<root>` the claim was true at (commit_pin.py).
        "commit": str(meta.get("commit") or "").strip(),
        # file:line anchors added when the memory was written inside a repo
        # (provenance.py); checked by lnk stale and the recall packet.
        "anchors": _frontmatter_string_list(meta.get("anchors")),
        # Reviewed rules checked before the agent's tool calls (tool_hooks).
        "enforce": _frontmatter_string_list(meta.get("enforce")),
        "enforce_active": _frontmatter_string_list(meta.get("enforce_active")),
        "tags": meta_tags(meta.get("tags", "")),
        "tldr": extract_tldr(body),
        "snippet": first_body_snippet(body),
    }
    if include_body:
        record["body"] = body
    return record


# Parsed records per memories directory, keyed by file path and reused while
# the file's (mtime_ns, size, inode) is unchanged. Every CLI command, MCP call
# and viewer page reads the whole store; re-parsing 20,000 files cost ~1.3 s
# per call. An edit, an atomic replace or a new file changes the key, so a
# stale record is never served.
_RECORD_CACHE: dict[str, dict[str, tuple[tuple[int, int, int], dict[str, object]]]] = {}
_RECORD_CACHE_LOCK = threading.Lock()


def memory_records(wiki_dir: Path, include_body: bool = True) -> list[dict[str, object]]:
    memories_dir = wiki_dir / "memories"
    if not memories_dir.exists():
        return []
    cache_key = str(memories_dir.resolve())
    with _RECORD_CACHE_LOCK:
        cached = _RECORD_CACHE.get(cache_key, {})
    fresh: dict[str, tuple[tuple[int, int, int], dict[str, object]]] = {}
    records: list[dict[str, object]] = []
    for path in sorted(memories_dir.rglob("*.md")):
        if path.name.startswith("."):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        signature = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        entry = cached.get(str(path))
        if entry is not None and entry[0] == signature:
            record = entry[1]
        else:
            try:
                record = memory_record_from_page(wiki_dir, path, include_body=True)
            except OSError:
                continue
        fresh[str(path)] = (signature, record)
        # Callers get their own dict; the cached one is never handed out.
        if include_body:
            records.append(dict(record))
        else:
            records.append({key: value for key, value in record.items() if key != "body"})
    with _RECORD_CACHE_LOCK:
        _RECORD_CACHE[cache_key] = fresh
    return records


def memory_review_issues(
    record: Mapping[str, object],
    review_command: str = "review-memory",
    today: str | None = None,
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    status = str(record.get("status") or "active").lower()
    review_status = str(record.get("review_status") or "pending").lower()
    memory_type = str(record.get("memory_type") or "")
    scope = str(record.get("scope") or "")
    visibility = str(record.get("visibility") or default_memory_visibility(scope))

    if review_status in {"pending", "needs_review"}:
        issues.append({
            "code": "pending_review",
            "severity": "medium",
            "message": "Memory has not been reviewed by the user.",
            "suggested_action": f"Confirm it is still accurate, then run {review_command}.",
        })
    elif review_status == "needs_update":
        issues.append({
            "code": "needs_update",
            "severity": "high",
            "message": "Memory is marked as needing an update.",
            "suggested_action": "Edit the memory page or archive it if it is no longer useful.",
        })
    elif review_status not in MEMORY_REVIEW_STATUSES:
        issues.append({
            "code": "invalid_review_status",
            "severity": "high",
            "message": f"Unknown review_status: {review_status}.",
            "suggested_action": "Use pending, reviewed, or needs_update.",
        })
    enforce_value = record.get("enforce")
    for rule in enforce_value if isinstance(enforce_value, list) else []:
        try:
            parse_enforce_rule(str(rule))
        except ValueError as exc:
            issues.append({
                "code": "invalid_enforce_rule",
                "severity": "high",
                "message": f"Enforce rule {rule!r} is not valid and is ignored: {exc}",
                "suggested_action": "Fix or remove it with `lnk enforce <memory> ...`.",
            })
    review_after = str(record.get("review_after") or "").strip()
    if review_after:
        try:
            due = _parse_review_date(review_after)
        except ValueError as exc:
            issues.append({
                "code": "invalid_review_after",
                "severity": "high",
                "message": str(exc),
                "suggested_action": "Use a YYYY-MM-DD date or remove review_after.",
            })
        else:
            if status == "active" and due is not None and due <= _today(today):
                issues.append({
                    "code": "review_due",
                    "severity": "medium",
                    "message": f"Memory review is due after {review_after}.",
                    "suggested_action": f"Confirm it is still accurate, then run {review_command}.",
                })
    elif status == "active":
        # Trust lifecycle: memories written before review scheduling existed
        # still age. From the last review (or capture), each type has a
        # trusted window; past it, the memory is honestly labeled due —
        # never hidden, never archived by age.
        base_value = (str(record.get("reviewed_at") or "") or str(record.get("date_captured") or ""))[:10]
        if DATE_RE.match(base_value):
            interval = MEMORY_REVIEW_INTERVAL_MONTHS.get(memory_type, DEFAULT_REVIEW_INTERVAL_MONTHS)
            aged_due = _add_months(date.fromisoformat(base_value), interval)
            if aged_due <= _today(today):
                issues.append({
                    "code": "review_due",
                    "severity": "medium",
                    "message": (
                        f"Memory has aged past its {interval}-month trust window "
                        f"(last confirmed {base_value})."
                    ),
                    "suggested_action": f"Confirm it is still accurate, then run {review_command}.",
                })

    expires_at = str(record.get("expires_at") or "").strip()
    if expires_at:
        try:
            expires = _parse_expires_date(expires_at)
        except ValueError as exc:
            issues.append({
                "code": "invalid_expires_at",
                "severity": "high",
                "message": str(exc),
                "suggested_action": "Use a YYYY-MM-DD date or remove expires_at.",
            })
        else:
            if status == "active" and expires is not None and expires <= _today(today):
                issues.append({
                    "code": "expired",
                    "severity": "high",
                    "message": f"Memory expired at {expires_at} and is excluded from default recall.",
                    "suggested_action": "Update it with a new expiry date, archive it, or delete it after confirmation.",
                })

    applies_when = str(record.get("applies_when") or "").strip()
    if applies_when:
        try:
            parse_applies_when(applies_when)
        except ValueError:
            issues.append({
                "code": "invalid_applies_when",
                "severity": "high",
                "message": (
                    f"applies_when has invalid syntax: {applies_when!r}. The memory is treated "
                    "as out of context everywhere until the condition is fixed."
                ),
                "suggested_action": (
                    "Edit the memory frontmatter to use project:<slug>, path:<glob>, or "
                    "task:<phrase> conditions (comma-separated), or remove applies_when."
                ),
            })

    if status == "stale":
        issues.append({
            "code": "stale_status",
            "severity": "high",
            "message": "Memory is marked stale and is excluded from default recall.",
            "suggested_action": "Archive it, restore it, or update the memory text.",
        })
    if memory_type not in MEMORY_TYPES:
        issues.append({
            "code": "invalid_memory_type",
            "severity": "high",
            "message": f"Unknown memory_type: {memory_type or 'missing'}.",
            "suggested_action": f"Use one of: {', '.join(MEMORY_TYPES)}.",
        })
    if scope not in MEMORY_SCOPES:
        issues.append({
            "code": "invalid_scope",
            "severity": "high",
            "message": f"Unknown scope: {scope or 'missing'}.",
            "suggested_action": f"Use one of: {', '.join(MEMORY_SCOPES)}.",
        })
    if visibility not in MEMORY_VISIBILITIES:
        issues.append({
            "code": "invalid_visibility",
            "severity": "high",
            "message": f"Unknown visibility: {visibility or 'missing'}.",
            "suggested_action": f"Use one of: {', '.join(MEMORY_VISIBILITIES)}.",
        })
    if not str(record.get("source") or "").strip():
        issues.append({
            "code": "missing_source",
            "severity": "medium",
            "message": "Memory has no source metadata.",
            "suggested_action": "Add source metadata so future agents know why this memory exists.",
        })
    if not str(record.get("date_captured") or "").strip():
        issues.append({
            "code": "missing_date_captured",
            "severity": "medium",
            "message": "Memory has no date_captured metadata.",
            "suggested_action": "Add the capture timestamp or recreate the memory.",
        })
    if not (str(record.get("tldr") or "").strip() or str(record.get("snippet") or "").strip()):
        issues.append({
            "code": "missing_summary",
            "severity": "medium",
            "message": "Memory has no usable summary.",
            "suggested_action": "Add a TLDR line or a clear first paragraph.",
        })
    return issues


def _tool_name(command: str) -> str:
    return command.replace("-", "_")


def _cli_command(command: str) -> str:
    return command.replace("_", "-")


def _memory_action(
    *,
    kind: str,
    label: str,
    description: str,
    command: str,
    tool: str,
    arguments: Mapping[str, object],
    priority: str,
) -> dict[str, object]:
    return {
        "kind": kind,
        "label": label,
        "description": description,
        "command": command,
        "tool": tool,
        "arguments": dict(arguments),
        "priority": priority,
    }


def memory_action_hints(
    record: Mapping[str, object],
    issues: Iterable[Mapping[str, str]] | None = None,
    review_command: str = "review-memory",
    command_target: str | Path = ".",
) -> list[dict[str, object]]:
    """Return ordered actions for resolving or auditing one memory."""
    name = str(record.get("name") or "")
    path = str(record.get("path") or f"wiki/memories/{name}.md")
    status = str(record.get("status") or "active").lower()
    issue_list = [dict(issue) for issue in issues] if issues is not None else memory_review_issues(record, review_command)
    issue_codes = {str(issue.get("code") or "") for issue in issue_list}
    review_cli = _cli_command(review_command)
    review_tool = _tool_name(review_command)
    actions: list[dict[str, object]] = []
    seen: set[str] = set()

    def add(action: dict[str, object]) -> None:
        kind = str(action["kind"])
        if kind in seen:
            return
        actions.append(action)
        seen.add(kind)

    if status == "archived":
        add(_memory_action(
            kind="restore",
            label="Restore",
            description="Restore this archived memory to active recall if it is valid again.",
            command=_shell_words("python3", "link.py", "restore-memory", name, command_target),
            tool="restore_memory",
            arguments={"identifier": name},
            priority="high",
        ))
        add(_memory_action(
            kind="explain",
            label="Explain",
            description="Inspect why this memory exists before restoring it.",
            command=_shell_words("python3", "link.py", "explain-memory", name, command_target),
            tool="explain_memory",
            arguments={"identifier": name},
            priority="medium",
        ))
        add(_memory_action(
            kind="forget",
            label="Forget",
            description="Permanently delete only after explicit user confirmation.",
            command=_shell_words("python3", "link.py", "forget-memory", name, command_target, "--confirm"),
            tool="forget_memory",
            arguments={"identifier": name, "confirm": True},
            priority="low",
        ))
        return actions

    if issue_codes & {
        "invalid_review_status",
        "invalid_review_after",
        "invalid_expires_at",
        "invalid_memory_type",
        "invalid_scope",
        "missing_source",
        "missing_date_captured",
    }:
        add(_memory_action(
            kind="edit_metadata",
            label="Edit metadata",
            description="Fix the Markdown frontmatter, then run review again.",
            command=f'$EDITOR "{path}"',
            tool="edit_memory_file",
            arguments={"path": path},
            priority="high",
        ))
    if issue_codes & {"needs_update", "missing_summary"}:
        add(_memory_action(
            kind="update",
            label="Update",
            description="Merge corrected memory text and reset review to pending.",
            command=_shell_words("python3", "link.py", "update-memory", name, "new detail", command_target),
            tool="update_memory",
            arguments={"identifier": name, "memory": "new detail"},
            priority="high",
        ))
    if issue_codes & {"stale_status", "expired"}:
        reason = "expired" if "expired" in issue_codes else "stale"
        add(_memory_action(
            kind="archive",
            label="Archive",
            description="Archive this memory so default recall ignores it.",
            command=_shell_words("python3", "link.py", "archive-memory", name, command_target, "--reason", reason),
            tool="archive_memory",
            arguments={"identifier": name, "reason": reason},
            priority="high",
        ))
    if issue_codes & {"pending_review", "review_due"} and not any(
        issue.get("severity") == "high" for issue in issue_list
    ):
        add(_memory_action(
            kind="review",
            label="Review",
            description="Mark this memory reviewed after the user confirms it is accurate.",
            command=_shell_words("python3", "link.py", review_cli, name, command_target),
            tool=review_tool,
            arguments={"identifier": name},
            priority="high",
        ))

    add(_memory_action(
        kind="explain",
        label="Explain",
        description="Audit provenance, graph links, lifecycle, and review state.",
        command=_shell_words("python3", "link.py", "explain-memory", name, command_target),
        tool="explain_memory",
        arguments={"identifier": name},
        priority="medium",
    ))
    if "update" not in seen:
        add(_memory_action(
            kind="update",
            label="Update",
            description="Merge a corrected detail into this memory.",
            command=_shell_words("python3", "link.py", "update-memory", name, "new detail", command_target),
            tool="update_memory",
            arguments={"identifier": name, "memory": "new detail"},
            priority="medium",
        ))
    if "archive" not in seen:
        add(_memory_action(
            kind="archive",
            label="Archive",
            description="Hide this memory from default recall without deleting the Markdown file.",
            command=_shell_words("python3", "link.py", "archive-memory", name, command_target, "--reason", "why"),
            tool="archive_memory",
            arguments={"identifier": name, "reason": "why"},
            priority="medium",
        ))
    add(_memory_action(
        kind="forget",
        label="Forget",
        description="Permanently delete only after explicit user confirmation.",
        command=_shell_words("python3", "link.py", "forget-memory", name, command_target, "--confirm"),
        tool="forget_memory",
        arguments={"identifier": name, "confirm": True},
        priority="low",
    ))
    return actions


def primary_memory_action(actions: Iterable[Mapping[str, object]]) -> dict[str, object] | None:
    action_list = [dict(action) for action in actions]
    if not action_list:
        return None
    for action in action_list:
        if str(action.get("priority") or "") == "high":
            return action
    return action_list[0]


def memory_log_entries(
    wiki_dir: Path,
    record: Mapping[str, object],
    limit: int = 8,
) -> list[str]:
    try:
        parsed_limit = int(limit)
    except (TypeError, ValueError):
        parsed_limit = 8
    limit = max(1, min(parsed_limit, 50))
    log_path = wiki_dir / "log.md"
    if not log_path.exists():
        return []
    text = log_path.read_text(encoding="utf-8", errors="replace")
    name = str(record.get("name") or "")
    needles = {name, str(record.get("title") or "")}
    if name:
        needles.add(f"memories/{name}.md")
    needles = {needle.lower() for needle in needles if needle}
    blocks = [block.strip() for block in re.split(r"\n---\n", text) if block.strip()]
    matches = [
        block for block in blocks
        if any(needle in block.lower() for needle in needles)
    ]
    return matches[-limit:]


def extract_wikilinks(text: str) -> list[str]:
    links: list[str] = []
    for match in WIKILINK_RE.finditer(text):
        target = match.group(1).strip()
        if target and target not in links:
            links.append(target)
    return links


def recall_state(
    record: Mapping[str, object],
    issues: list[Mapping[str, str]],
) -> dict[str, object]:
    default_enabled = is_active_memory(record)
    high_issues = [issue for issue in issues if str(issue.get("severity") or "") == "high"]
    if memory_quarantined(record):
        state = "quarantined"
        reason = (
            f"Imported from {record.get('imported_from')} memory and not reviewed on this machine; "
            "recall leaves it out until you review it."
        )
    elif not default_enabled:
        state = "disabled"
        if memory_expired(record):
            reason = f"Memory expired at {record.get('expires_at')}; default recall excludes expired memories."
        else:
            reason = f"Memory status is {record.get('status')}; default recall excludes archived and stale memories."
    elif high_issues:
        state = "unsafe"
        reason = "Memory is active but has high-severity quality issues."
    elif issues:
        state = "needs_review"
        reason = "Memory is active but still needs review or stronger metadata."
    else:
        state = "ready"
        reason = "Memory is active, reviewed, and has no detected quality issues."
    return {
        "default_enabled": default_enabled,
        "state": state,
        "reason": reason,
    }


def memory_explanation(
    wiki_dir: Path,
    identifier: str,
    records: Iterable[Mapping[str, object]] | None = None,
    review_command: str = "review-memory",
    backlinks_body_only: bool = True,
    command_target: str | Path = ".",
) -> dict[str, object]:
    record_list = [dict(record) for record in records] if records is not None else memory_records(wiki_dir)
    page_path, resolved_record, error = resolve_memory_page(wiki_dir, identifier, records=record_list)
    if error:
        raise ValueError(error)
    assert page_path is not None and resolved_record is not None

    record = next(
        (
            item for item in record_list
            if str(item.get("name") or "") == str(resolved_record.get("name") or "")
        ),
        dict(resolved_record),
    )
    text = page_path.read_text(encoding="utf-8", errors="replace")
    _, body = parse_frontmatter(text)
    issues = memory_review_issues(record, review_command=review_command)
    actions = memory_action_hints(
        record,
        issues=issues,
        review_command=review_command,
        command_target=command_target,
    )
    backlinks, backlinks_error = load_backlinks_index(wiki_dir / "_backlinks.json")
    if backlinks_error:
        backlinks = build_backlinks(wiki_dir, body_only=backlinks_body_only)
    name = str(record["name"])
    graph = {
        "forward": sorted(backlinks.get("forward", {}).get(name, [])),
        "inbound": sorted(backlinks.get("backlinks", {}).get(name, [])),
        "wikilinks": extract_wikilinks(body),
    }
    lineage: list[dict[str, str]] = []
    by_name = {str(item.get("name") or ""): item for item in record_list}
    seen_chain: set[str] = set()
    cursor = record
    while cursor is not None and str(cursor.get("supersedes") or "") and len(lineage) < 10:
        previous_name = str(cursor.get("supersedes"))
        if previous_name in seen_chain:
            break
        seen_chain.add(previous_name)
        previous = by_name.get(previous_name)
        lineage.insert(0, {
            "name": previous_name,
            "title": str(previous.get("title")) if previous else "",
            "status": str(previous.get("status")) if previous else "missing",
            "relation": "superseded",
        })
        cursor = previous
    lineage.append({
        "name": name,
        "title": str(record.get("title") or ""),
        "status": str(record.get("status") or "active"),
        "relation": "current" if not str(record.get("superseded_by") or "") else "superseded",
    })
    cursor = record
    while cursor is not None and str(cursor.get("superseded_by") or "") and len(lineage) < 12:
        next_name = str(cursor.get("superseded_by"))
        if next_name in seen_chain:
            break
        seen_chain.add(next_name)
        successor = by_name.get(next_name)
        lineage.append({
            "name": next_name,
            "title": str(successor.get("title")) if successor else "",
            "status": str(successor.get("status")) if successor else "missing",
            "relation": "successor",
        })
        cursor = successor

    return {
        "found": True,
        "memory": slim_memory(record),
        "lineage": lineage if len(lineage) > 1 else [],
        "recall": recall_state(record, issues),
        "rules": {"in_force": rules_in_force(record), "carried": carries_rules(record)},
        "review": {
            "status": record.get("review_status", "pending"),
            "reviewed_at": record.get("reviewed_at", ""),
            "review_note": record.get("review_note", ""),
            "issues": issues,
            "issue_count": len(issues),
            "actions": actions,
            "primary_action": primary_memory_action(actions),
        },
        "provenance": {
            "source": record.get("source", ""),
            "date_captured": record.get("date_captured", ""),
            "path": record.get("path", ""),
            "evidence": record.get("evidence", ""),
            "origin": record.get("origin", ""),
            "origin_revision": record.get("origin_revision", ""),
            "commit": record.get("commit", ""),
            "imported_from": record.get("imported_from", ""),
            "originally_imported_from": record.get("originally_imported_from", ""),
        },
        "lifecycle": {
            "status": record.get("status", "active"),
            "archived_at": record.get("archived_at", ""),
            "archive_reason": record.get("archive_reason", ""),
            "restored_at": record.get("restored_at", ""),
            "expires_at": record.get("expires_at", ""),
        },
        "graph": graph,
        "log_entries": memory_log_entries(wiki_dir, record),
        "body": body,
    }


def _closest_memory_names(needle: str, records: Iterable[Mapping[str, object]], limit: int = 3) -> list[str]:
    """Names of memories whose name or title holds every word of a phrase that matched none exactly.

    A wrong guess is only ever named, never acted on: archive, forget and update still need the exact name.
    """
    words = [word for word in re.findall(r"[a-z0-9]+", needle.lower()) if len(word) > 1]
    if not words or "/" in needle or needle.endswith(".md"):
        return []
    names: list[str] = []
    for record in records:
        name = str(record.get("name") or "")
        haystack = set(re.findall(r"[a-z0-9]+", f"{name} {record.get('title') or ''}".lower()))
        if name and all(word in haystack for word in words):
            names.append(name)
    return sorted(names)[:limit]


def resolve_memory_page(
    wiki_dir: Path,
    identifier: str,
    records: Iterable[Mapping[str, object]] | None = None,
    max_identifier_len: int | None = None,
) -> tuple[Path | None, dict[str, object] | None, str | None]:
    needle = str(identifier or "").strip()
    if max_identifier_len is not None:
        needle = needle[:max_identifier_len]
    if not needle:
        return None, None, "memory name or title is required"

    memories_dir = wiki_dir / "memories"
    direct_candidates: list[Path] = []
    raw_path = Path(needle)
    if raw_path.suffix == ".md" or "/" in needle:
        rel = Path(needle.removeprefix("wiki/"))
        direct_candidates.append((wiki_dir / rel).resolve())
        direct_candidates.append((memories_dir / raw_path.name).resolve())
    else:
        direct_candidates.append((memories_dir / f"{needle}.md").resolve())
        direct_candidates.append((memories_dir / f"{slugify(needle)}.md").resolve())

    record_list = [dict(record) for record in records] if records is not None else None
    memories_root = memories_dir.resolve()
    for candidate in direct_candidates:
        try:
            candidate.relative_to(memories_root)
        except ValueError:
            continue
        if candidate.exists() and candidate.is_file():
            if record_list is None:
                return candidate, memory_record_from_page(wiki_dir, candidate), None
            record = next(
                (record for record in record_list if str(record.get("name") or "") == candidate.stem),
                None,
            )
            return candidate, dict(record) if record else None, None

    lowered = needle.lower()
    slug = slugify(needle)
    if record_list is None:
        record_list = memory_records(wiki_dir)
    matches = [
        dict(record) for record in record_list
        if lowered in {str(record.get("name") or "").lower(), str(record.get("title") or "").lower()}
        or slug == str(record.get("name") or "").lower()
    ]
    if len(matches) > 1:
        names = ", ".join(str(record.get("name") or "") for record in matches[:5])
        return None, None, f"memory identifier is ambiguous: {names}"
    if not matches:
        close = _closest_memory_names(needle, record_list)
        hint = f". Did you mean: {', '.join(close)}?" if close else ""
        return None, None, f"memory not found: {identifier}{hint}"
    record = matches[0]
    return wiki_dir / str(record["path"]).removeprefix("wiki/"), record, None


def unique_page_path(directory: Path, slug: str) -> Path:
    candidate = directory / f"{slug}.md"
    index = 2
    while candidate.exists():
        candidate = directory / f"{slug}-{index}.md"
        index += 1
    return candidate


def write_default_index(index_path: Path) -> None:
    atomic_write_text(
        index_path,
        "# Link Wiki Index\n\n"
        "> Last updated: not yet ingested | 0 pages | 0 sources\n\n"
        "## Categories\n\n"
        "## Recent\n\n"
        "| Date | Operation | Pages Touched |\n"
        "|------|-----------|---------------|\n",
    )


def update_memory_index(
    index_path: Path,
    page_name: str,
    title: str,
    summary: str,
    memory_type: str,
    scope: str,
) -> None:
    if not index_path.exists():
        write_default_index(index_path)
    text = index_path.read_text(encoding="utf-8", errors="replace")
    if f"[[{page_name}]]" in text:
        return
    entry = f"- [[{page_name}]] - {summary} {memory_type} · {scope}\n"
    if "### memories" in text:
        pattern = re.compile(r"(### memories\n)(.*?)(?=\n### |\n## Recent|\Z)", flags=re.DOTALL)
        text = pattern.sub(lambda m: m.group(1) + m.group(2).rstrip() + "\n" + entry, text, count=1)
    elif "\n## Recent" in text:
        text = text.replace("\n## Recent", f"\n### memories\n{entry}\n## Recent", 1)
    else:
        text = text.rstrip() + f"\n\n### memories\n{entry}"
    atomic_write_text(index_path, text)


def remove_memory_from_index(index_path: Path, page_name: str) -> bool:
    if not index_path.exists():
        return False
    text = index_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    filtered = [line for line in lines if f"[[{page_name}]]" not in line]
    if len(filtered) == len(lines):
        return False
    atomic_write_text(index_path, "\n".join(filtered).rstrip() + "\n")
    return True


def replace_markdown_body(text: str, body: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            return text[:end + 4] + "\n\n" + body.strip() + "\n"
    return body.strip() + "\n"


def memory_summary_line(text: str) -> str:
    """The one-line claim shown as a memory's TLDR (same rule as writes)."""
    summary = text.strip().splitlines()[0].strip() if text.strip() else ""
    if len(summary) > 180:
        summary = summary[:177].rstrip() + "..."
    return summary


def title_restates_claim(title: str, claim: str) -> bool:
    """Whether a memory's title is its old claim rather than a label.

    Titles are derived from the first sentence when none is given, so most
    titles say what the memory claimed ("We deploy with Python 3.11"). When
    the claim changes, such a title would keep asserting the old value.
    """
    title_key = compact_memory_text(title)
    claim_key = compact_memory_text(claim)
    return bool(title_key) and bool(claim_key) and (
        claim_key.startswith(title_key)
        or title_key == compact_memory_text(memory_title(claim))
    )


_ADDITIVE_UPDATE_RE = re.compile(
    r"^\s*(?:also|additionally|in addition|plus|another|and also|as well as|furthermore|moreover|p\.?s\.?)\b"
    r"|\b(?:too|as well)\s*[.!]?\s*$",
    re.IGNORECASE,
)


def _update_adds_to_claim(update_text: str) -> bool:
    """True when an update says it adds to the claim rather than replacing it."""
    first_line = update_text.strip().splitlines()[0] if update_text.strip() else ""
    return bool(_ADDITIVE_UPDATE_RE.search(first_line))


def rewrite_memory_head(body: str, old_title: str, new_text: str) -> tuple[str, str | None]:
    """Point a memory's TLDR (and a claim-shaped title) at its latest text.

    Recall, briefs, duplicate and conflict checks all read the head, so an
    update that only appended to the body left agents reading the old claim.
    The full history stays in the Memory section.
    """
    summary = memory_summary_line(new_text)
    if not summary:
        return body, None
    old_tldr = extract_tldr(body)
    new_title: str | None = None
    if title_restates_claim(old_title, old_tldr or old_title):
        candidate = memory_title(new_text)
        if candidate and candidate != old_title:
            new_title = candidate
    tldr_re = re.compile(r"(>\s*\*\*TLDR:\*\*\s*)(.+)")
    if tldr_re.search(body):
        body = tldr_re.sub(lambda match: match.group(1) + summary, body, count=1)
    if new_title:
        # Only the page's own heading, above its first section: a page with
        # no H1 must not have a heading inside an appended update renamed.
        section = re.search(r"^##\s", body, flags=re.MULTILINE)
        head_end = section.start() if section else len(body)
        head, rest = body[:head_end], body[head_end:]
        renamed = re.sub(r"^#\s+.+$", lambda _match: f"# {new_title}", head, count=1, flags=re.MULTILINE)
        if renamed == head:
            new_title = None
        body = renamed + rest
    return body, new_title


def append_memory_update(body: str, update_text: str, timestamp: str, source: str) -> str:
    source_label = source.strip() or "manual"
    update_block = f"Update ({timestamp}, {source_label}):\n\n{update_text.strip()}"
    pattern = re.compile(r"(## Memory\n)(.*?)(?=\n## |\Z)", flags=re.DOTALL)
    match = pattern.search(body)
    if not match:
        return body.rstrip() + f"\n\n## Memory\n\n{update_block}\n"
    existing = match.group(2).rstrip()
    merged = (existing + "\n\n" if existing else "") + update_block + "\n\n"
    return body[:match.start(2)] + merged + body[match.end(2):]


def set_memory_status(
    wiki_dir: Path,
    identifier: str,
    status: str,
    reason: str | None,
    timestamp: str,
    records: Iterable[Mapping[str, object]] | None = None,
    log_writer: MemoryLogWriter | None = None,
) -> dict[str, object]:
    page_path, record, error = resolve_memory_page(wiki_dir, identifier, records=records)
    if error:
        raise ValueError(error)
    assert page_path is not None and record is not None

    current_status = str(record.get("status") or "active")
    clean_reason = reason.strip() if reason else ""
    if status == "archived":
        updates = {
            "status": "archived",
            "archived_at": f'"{timestamp}"',
        }
        if clean_reason:
            updates["archive_reason"] = f'"{frontmatter_string(clean_reason)}"'
        remove = {"restored_at"}
        operation = "archive-memory"
    elif status == "active":
        updates = {
            "status": "active",
            "restored_at": f'"{timestamp}"',
        }
        remove = {"archived_at", "archive_reason"}
        operation = "restore-memory"
    else:
        raise ValueError("unsupported memory status")

    changed = current_status != status
    if changed:
        with operation_journal(
            wiki_dir,
            operation,
            str(record["title"]),
            timestamp=timestamp,
            paths=[f"wiki/memories/{page_path.name}", "wiki/log.md"],
        ):
            text = page_path.read_text(encoding="utf-8", errors="replace")
            atomic_write_text(page_path, update_frontmatter_fields(text, updates, remove=remove))
            if log_writer:
                log_lines = [
                    f"Updated: memories/{page_path.name}",
                    f"Previous status: {current_status}",
                    f"New status: {status}",
                ]
                if clean_reason:
                    log_lines.append(f"Reason: {clean_reason}")
                log_writer(timestamp, operation, str(record["title"]), log_lines)

    return {
        "updated": changed,
        "name": record["name"],
        "path": record["path"],
        "title": record["title"],
        "previous_status": current_status,
        "status": status,
    }


def set_memory_visibility(
    wiki_dir: Path,
    identifier: str,
    visibility: str,
    timestamp: str,
    records: Iterable[Mapping[str, object]] | None = None,
    log_writer: MemoryLogWriter | None = None,
) -> dict[str, object]:
    page_path, record, error = resolve_memory_page(wiki_dir, identifier, records=records)
    if error:
        raise ValueError(error)
    assert page_path is not None and record is not None

    scope = str(record.get("scope") or "user").lower()
    clean_visibility = normalize_memory_visibility(scope, visibility)
    previous_visibility = str(record.get("visibility") or default_memory_visibility(scope))
    changed = previous_visibility != clean_visibility
    if changed:
        with operation_journal(
            wiki_dir,
            "set-memory-visibility",
            str(record["title"]),
            timestamp=timestamp,
            paths=[f"wiki/memories/{page_path.name}", "wiki/log.md"],
        ):
            text = page_path.read_text(encoding="utf-8", errors="replace")
            atomic_write_text(page_path, update_frontmatter_fields(text, {"visibility": clean_visibility}))
            if log_writer:
                log_writer(
                    timestamp,
                    "set-memory-visibility",
                    str(record["title"]),
                    [
                        f"Updated: memories/{page_path.name}",
                        f"Previous visibility: {previous_visibility}",
                        f"New visibility: {clean_visibility}",
                    ],
                )

    return {
        "updated": changed,
        "name": record["name"],
        "path": record["path"],
        "title": record["title"],
        "scope": scope,
        "previous_visibility": previous_visibility,
        "visibility": clean_visibility,
        "review_status": record.get("review_status", "pending"),
    }


def rules_in_force(record: Mapping[str, object]) -> list[str]:
    """The rules a memory enforces right now.

    A reviewed memory enforces `enforce`. One sent back to review (a rule
    added, a claim updated) keeps enforcing the rules the person already
    approved, kept in `enforce_active`, until they review again: a change
    that waits for review must never switch off what was reviewed.
    """
    if memory_quarantined(record) or not is_active_memory(record):
        return []
    status = str(record.get("review_status") or "").lower()
    if status == "reviewed":
        value = record.get("enforce")
    else:
        value = record.get("enforce_active")
    return [str(rule) for rule in value if str(rule).strip()] if isinstance(value, list) else []


def carries_rules(record: Mapping[str, object]) -> list[str]:
    """Every rule a memory carries, approved or waiting: `enforce` and `enforce_active`."""
    rules: list[str] = []
    for key in ("enforce", "enforce_active"):
        value = record.get(key)
        rules += [str(rule) for rule in value if str(rule).strip() and str(rule) not in rules] \
            if isinstance(value, list) else []
    return rules


def retire_rule_refusal(record: Mapping[str, object], action: str) -> str:
    """Why a write that would switch off a memory's rules is refused: only the person retires a rule.

    Superseding archives the old memory, and its rules with it, so an agent
    could otherwise end a rule that just stopped it by saving a memory.
    """
    name = str(record.get("name") or "")
    return (
        f"{name} enforces rules on tool calls ({'; '.join(carries_rules(record))}). Only the person can {action} "
        f"it: ask them to retire the rule themselves, with `lnk enforce {name} --clear` or `lnk archive-memory "
        f"{name}` in their own terminal, or in LinkBar."
    )


def _keep_rules_active(record: Mapping[str, object], updates: dict[str, object], remove: set[str]) -> None:
    """Sending a reviewed, rule-bearing memory back to review keeps its rules in force."""
    if updates.get("review_status") != "pending":
        return
    active = rules_in_force(record)
    if active:
        updates["enforce_active"] = active
        remove.discard("enforce_active")


def set_memory_enforce(
    wiki_dir: Path,
    identifier: str,
    rules: Iterable[str],
    timestamp: str,
    records: Iterable[Mapping[str, object]] | None = None,
    log_writer: MemoryLogWriter | None = None,
) -> dict[str, object]:
    """Set (or with no rules, clear) the rules a memory enforces on tool calls.

    A new rule puts the memory back into review: it acts only after a
    person approves it. Rules the person already approved keep acting
    meanwhile. Removing rules needs no review.
    """
    page_path, record, error = resolve_memory_page(wiki_dir, identifier, records=records)
    if error:
        raise ValueError(error)
    assert page_path is not None and record is not None
    if memory_quarantined(record) or not is_active_memory(record):
        raise ValueError("only an active memory you have reviewed can enforce rules")
    clean = [parse_enforce_rule(str(rule)).text() for rule in rules if str(rule).strip()]
    if len(clean) > MAX_ENFORCE_RULES:
        raise ValueError(f"at most {MAX_ENFORCE_RULES} enforce rules per memory")
    enforce_value = record.get("enforce")
    previous = [str(rule) for rule in enforce_value] if isinstance(enforce_value, list) else []
    changed = clean != previous
    needs_review = changed and bool(set(clean) - set(previous))
    if changed:
        with operation_journal(
            wiki_dir,
            "set-memory-enforce",
            str(record["title"]),
            timestamp=timestamp,
            paths=[f"wiki/memories/{page_path.name}", "wiki/log.md"],
        ):
            text = page_path.read_text(encoding="utf-8", errors="replace")
            updates: dict[str, object] = {"enforce": clean} if clean else {}
            remove = {"enforce", "enforce_active"} if not clean else set()
            if needs_review:
                updates["review_status"] = "pending"
                remove |= {"reviewed_at"}
                _keep_rules_active(record, updates, remove)
            elif clean:
                # Only removals: whatever still holds is the new list.
                active = [rule for rule in rules_in_force(record) if rule in clean]
                if str(record.get("review_status") or "").lower() != "reviewed" and active:
                    updates["enforce_active"] = active
                else:
                    remove.add("enforce_active")
            atomic_write_text(page_path, update_frontmatter_fields(text, updates, remove=remove))
            if log_writer:
                log_writer(
                    timestamp,
                    "set-memory-enforce",
                    str(record["title"]),
                    [f"Updated: memories/{page_path.name}"]
                    + [f"Rule: {rule}" for rule in clean]
                    + ([] if clean else ["Rules cleared"])
                    + (["New review status: pending (new rules act after review; approved ones keep acting)"]
                       if needs_review else []),
                )
    _, updated, _ = resolve_memory_page(wiki_dir, str(record["name"]))
    return {
        "updated": changed,
        "name": record["name"],
        "path": record["path"],
        "title": record["title"],
        "enforce": clean,
        "previous_enforce": previous,
        "in_force": rules_in_force(updated or record),
        "review_status": "pending" if needs_review else record.get("review_status", "pending"),
        "active": bool(clean) and not needs_review and str(record.get("review_status")) == "reviewed",
    }

def forget_memory_page(
    wiki_dir: Path,
    identifier: str,
    confirm: bool = False,
    records: Iterable[Mapping[str, object]] | None = None,
    log_writer: MemoryLogWriter | None = None,
    timestamp: str = "",
    rebuild_backlinks: Callable[[], bool] | None = None,
) -> dict[str, object]:
    page_path, record, error = resolve_memory_page(wiki_dir, identifier, records=records)
    if error:
        return {
            "forgotten": False,
            "found": False,
            "error": error,
            "confirmation_required": False,
        }
    assert page_path is not None and record is not None

    payload: dict[str, object] = {
        "forgotten": False,
        "found": True,
        "name": record["name"],
        "path": record["path"],
        "title": record["title"],
        "confirmation_required": not confirm,
    }
    if not confirm:
        return payload

    with operation_journal(
        wiki_dir,
        "forget-memory",
        str(record["title"]),
        timestamp=timestamp,
        paths=[f"wiki/memories/{page_path.name}", "wiki/index.md", "wiki/_backlinks.json", "wiki/log.md"],
    ):
        page_path.unlink()
        index_updated = remove_memory_from_index(wiki_dir / "index.md", page_path.stem)
        backlinks_rebuilt = rebuild_backlinks() if rebuild_backlinks else False
        if log_writer:
            log_writer(
                timestamp,
                "forget-memory",
                f"Forgot memory {payload['path']}",
                [
                    f"Title: {payload['title']}",
                    "Deleted memory page only; memory body was not logged.",
                ],
            )
    redaction = redact_log_references(
        wiki_dir,
        [str(record.get("title") or ""), str(record.get("name") or "")],
        timestamp,
        "Forgot a memory; its title is removed from past log entries.",
        page=page_path.stem,
    )
    from .forget import drop_cached_copies, remaining_copies
    from .usage import forget_in_usage

    forget_in_usage(wiki_dir.parent, page_path.stem)
    drop_cached_copies(wiki_dir.parent, page_path.stem)
    payload.update({
        "forgotten": True,
        "confirmation_required": False,
        "index_updated": index_updated,
        "backlinks_rebuilt": bool(backlinks_rebuilt),
        "log_redaction": redaction,
        "remaining_copies": remaining_copies(wiki_dir.parent, record),
    })
    return payload


def mark_memory_reviewed(
    wiki_dir: Path,
    identifier: str,
    note: str | None,
    timestamp: str,
    records: Iterable[Mapping[str, object]] | None = None,
    review_command: str = "review-memory",
    log_writer: MemoryLogWriter | None = None,
) -> dict[str, object]:
    page_path, record, error = resolve_memory_page(wiki_dir, identifier, records=records)
    if error:
        raise ValueError(error)
    assert page_path is not None and record is not None

    previous_review_status = str(record.get("review_status") or "pending")
    clean_note = note.strip() if note else ""
    updates = {
        "review_status": "reviewed",
        "reviewed_at": f'"{timestamp}"',
    }
    if clean_note:
        updates["review_note"] = f'"{frontmatter_string(clean_note)}"'
    # Trust lifecycle: reviewing re-arms the trust window for another typed
    # interval — unless the user set their own future date, which is kept.
    existing_review_after = str(record.get("review_after") or "").strip()
    try:
        existing_due = _parse_review_date(existing_review_after) if existing_review_after else None
    except ValueError:
        existing_due = None
    rearmed = ""
    if existing_due is None or existing_due <= _today(str(timestamp)[:10]):
        rearmed = default_review_after(str(record.get("memory_type") or ""), from_date=timestamp)
        updates["review_after"] = f'"{rearmed}"'
    changed = previous_review_status != "reviewed" or bool(clean_note) or bool(rearmed)
    if changed:
        with operation_journal(
            wiki_dir,
            "review-memory",
            str(record["title"]),
            timestamp=timestamp,
            paths=[f"wiki/memories/{page_path.name}", "wiki/log.md"],
        ):
            text = page_path.read_text(encoding="utf-8", errors="replace")
            atomic_write_text(page_path, update_frontmatter_fields(text, updates, remove={"enforce_active"}))
            if log_writer:
                log_lines = [
                    f"Reviewed: memories/{page_path.name}",
                    f"Previous review status: {previous_review_status}",
                    "New review status: reviewed",
                ]
                if clean_note:
                    log_lines.append(f"Note: {clean_note}")
                log_writer(timestamp, "review-memory", str(record["title"]), log_lines)

    _, updated_record, _ = resolve_memory_page(wiki_dir, str(record["name"]))
    updated_record = updated_record or record
    issues = memory_review_issues(updated_record, review_command=review_command)
    return {
        "updated": changed,
        "name": record["name"],
        "path": record["path"],
        "title": record["title"],
        "previous_review_status": previous_review_status,
        "review_status": "reviewed",
        "remaining_issue_count": len(issues),
        "remaining_issues": issues,
        "rules_in_force": rules_in_force(updated_record),
    }


def update_memory_page(
    wiki_dir: Path,
    identifier: str,
    text: str,
    source: str,
    timestamp: str,
    records: Iterable[Mapping[str, object]] | None = None,
    review_command: str = "review-memory",
    allow_conflict: bool = False,
    project: str | None = None,
    log_writer: MemoryLogWriter | None = None,
    rebuild_backlinks: BacklinkRebuilder | None = None,
) -> dict[str, object]:
    clean_text = text.strip()
    if not clean_text:
        raise ValueError("memory update text required")
    clean_source = source.strip() if source else "manual"
    record_list = [dict(item) for item in records] if records is not None else memory_records(wiki_dir)
    page_path, record, error = resolve_memory_page(wiki_dir, identifier, records=record_list)
    if error:
        raise ValueError(error)
    assert page_path is not None and record is not None
    if memory_quarantined(record):
        raise ValueError("this memory was imported from your team and is waiting for review; review it first")
    if not is_active_memory(record):
        raise ValueError("cannot update archived or stale memory; restore it first")
    conflict_candidates = memory_conflict_candidates(
        record_list,
        clean_text,
        str(record.get("title") or ""),
        str(record.get("memory_type") or "note"),
        str(record.get("scope") or "user"),
        project=project or str(record.get("project") or ""),
        exclude_names=[str(record.get("name") or "")],
    )
    if conflict_candidates and not allow_conflict:
        return {
            "updated": False,
            "conflict": True,
            "message": "This update may conflict with another active memory. Explain, update, or archive the conflicting memory first, or pass allow_conflict if both should coexist.",
            "name": record["name"],
            "path": record["path"],
            "title": record["title"],
            "project": record.get("project", ""),
            "conflict_candidates": conflict_candidates,
        }

    previous_review_status = str(record.get("review_status") or "pending")
    previous_update_count = frontmatter_int(record.get("update_count"))
    next_update_count = previous_update_count + 1
    original = page_path.read_text(encoding="utf-8", errors="replace")
    _, body = parse_frontmatter(original)
    updated_body = append_memory_update(body, clean_text, timestamp, clean_source)
    # An update revises the claim ("standup moved to 10:00") unless it says
    # it adds to it ("Also pin pip to 24.0"): an addition is appended and
    # leaves the claim agents read unchanged. Guessing revisions from shared
    # words missed most real ones and kept serving the stale value.
    new_title = None
    if not _update_adds_to_claim(clean_text):
        updated_body, new_title = rewrite_memory_head(
            updated_body, str(record.get("title") or ""), clean_text
        )
    updates: dict[str, object] = {
        "updated_at": f'"{timestamp}"',
        "update_count": str(next_update_count),
        "last_update_source": f'"{frontmatter_string(clean_source)}"',
        "review_status": "pending",
    }
    if new_title:
        updates["title"] = f'"{frontmatter_string(new_title)}"'
    remove = {"reviewed_at", "review_note"}
    # The revised claim is true at today's commit, not the one the first
    # version was written at. Outside the project's checkout there is no
    # commit to say, and keeping the old one would call a fresh claim old.
    if str(record.get("scope") or "") == "project":
        pin = _project_commit_pin(normalize_project(str(record.get("project") or "")))
        if pin:
            updates["commit"] = f'"{pin}"'
        elif record.get("commit"):
            remove.add("commit")
    _keep_rules_active(record, updates, remove)
    imported_from = str(record.get("imported_from") or "").strip()
    if imported_from:
        # The person reviewed this import and is now changing it: it is their
        # claim from here on. Keeping `imported_from` would put it back in
        # quarantine the moment the update resets review to pending.
        updates["originally_imported_from"] = frontmatter_string(imported_from)
        remove.add("imported_from")
    updated_text = update_frontmatter_fields(original, updates, remove=remove)
    with operation_journal(
        wiki_dir,
        "update-memory",
        str(record["title"]),
        timestamp=timestamp,
        paths=[f"wiki/memories/{page_path.name}", "wiki/_backlinks.json", "wiki/log.md"],
    ):
        atomic_write_text(page_path, add_anchors_to_page(replace_markdown_body(updated_text, updated_body), clean_text))
        if log_writer:
            log_writer(
                timestamp,
                "update-memory",
                str(record["title"]),
                [
                    f"Updated: memories/{page_path.name}",
                    f"Previous review status: {previous_review_status}",
                    "New review status: pending",
                    f"Update count: {next_update_count}",
                    f"Source: {clean_source}",
                ] + ([f"Title now: {new_title}"] if new_title else []),
            )
        backlinks_rebuilt = rebuild_backlinks() if rebuild_backlinks else False

    _, updated_record, _ = resolve_memory_page(wiki_dir, str(record["name"]))
    updated_record = updated_record or record
    issues = memory_review_issues(updated_record, review_command=review_command)
    return {
        "updated": True,
        "name": updated_record["name"],
        "path": updated_record["path"],
        "title": updated_record["title"],
        "project": updated_record.get("project", ""),
        "previous_review_status": previous_review_status,
        "review_status": updated_record.get("review_status", "pending"),
        "updated_at": timestamp,
        "update_count": next_update_count,
        "source": clean_source,
        "remaining_issue_count": len(issues),
        "remaining_issues": issues,
        "backlinks_rebuilt": bool(backlinks_rebuilt),
        "conflict_override": bool(conflict_candidates and allow_conflict),
        "conflict_candidates": conflict_candidates,
    }


def write_memory_page(
    wiki_dir: Path,
    text: str,
    title: str | None,
    memory_type: str,
    scope: str,
    tags: str | None,
    source: str,
    timestamp: str,
    project: str | None = None,
    visibility: str | None = None,
    review_after: str | None = None,
    expires_at: str | None = None,
    trigger: str | None = None,
    applies_when: str | None = None,
    supersedes: str | None = None,
    context: str | None = None,
    records: Iterable[Mapping[str, object]] | None = None,
    allow_duplicate: bool = False,
    allow_conflict: bool = False,
    allow_secret: bool = False,
    log_writer: MemoryLogWriter | None = None,
    rebuild_backlinks: BacklinkRebuilder | None = None,
    # Rules checked before the agent's tool calls once the memory is reviewed.
    enforce: Iterable[str] | None = None,
    # A ContradictionScorer, None to skip, or "auto" to use the local model
    # when it is set up. Typed loosely for callers that pass keyword dicts.
    contradiction_scorer: object = "auto",
    # True only when the person named the project themselves. Callers also
    # pass a default project (the workspace or cwd repo name) on every write,
    # and that default must never turn a user-wide memory into a project one.
    project_explicit: bool = False,
) -> dict[str, object]:
    if memory_type not in MEMORY_TYPES:
        raise ValueError(f"memory_type must be one of: {', '.join(MEMORY_TYPES)}")
    if scope not in MEMORY_SCOPES:
        raise ValueError(f"scope must be one of: {', '.join(MEMORY_SCOPES)}")
    clean_trigger = " ".join(str(trigger or "").split())
    if clean_trigger and len(clean_trigger) > 200:
        raise ValueError("trigger must be 200 characters or fewer")
    # Retrieval context: surrounding text from the memory's origin. It helps
    # recall find the memory but is never part of the claim, so it needs no
    # review-visible section — frontmatter only, bounded like LoCoMo's
    # measured +/-1-neighbor window.
    clean_context = " ".join(str(context or "").split())
    if len(clean_context) > 600:
        clean_context = clean_context[:600].rsplit(" ", 1)[0].strip()
    clean_enforce = [parse_enforce_rule(str(rule)).text() for rule in (enforce or []) if str(rule).strip()]
    if len(clean_enforce) > MAX_ENFORCE_RULES:
        raise ValueError(f"at most {MAX_ENFORCE_RULES} enforce rules per memory")
    clean_applies_when = " ".join(str(applies_when or "").split())
    if clean_applies_when:
        if len(clean_applies_when) > 200:
            raise ValueError("applies_when must be 200 characters or fewer")
        parse_applies_when(clean_applies_when)
    clean_visibility = normalize_memory_visibility(scope, visibility)

    clean_text = text.strip()
    if not clean_text:
        raise ValueError("memory text required")
    if not allow_secret:
        # Memory pages are plain files injected into every connected agent's
        # session; a credential saved here leaks by design. Refuse loudly.
        secret_labels = secret_value_warnings(f"{clean_text}\n{title or ''}")
        password_hint = looks_like_password_note(clean_text)
        if password_hint:
            secret_labels.append(password_hint)
        if secret_labels:
            return {
                "created": False,
                "secret": True,
                "secret_warnings": secret_labels,
                "message": (
                    "This looks like a secret (" + ", ".join(secret_labels) + "). "
                    "Memory is plain Markdown read by every connected agent — keep "
                    "credentials in a password manager. If this is truly not a "
                    "secret, rerun with --allow-secret."
                ),
            }
    clean_source = source.strip() if source is not None else ""
    clean_review_after = str(review_after or "").strip()
    if clean_review_after:
        _parse_review_date(clean_review_after)
    else:
        # Trust lifecycle: every memory gets a review window at birth, sized
        # by type. Review re-arms it; passing review_after overrides it.
        clean_review_after = default_review_after(memory_type, from_date=timestamp)
    clean_expires_at = str(expires_at or "").strip()
    if clean_expires_at:
        _parse_expires_date(clean_expires_at)
    # Naming a project means the memory belongs to it. The project used to be
    # dropped silently unless --scope project was also given, so
    # `remember "Use ruff" --project api` saved a user-wide memory.
    scope_inferred = False
    if project_explicit and normalize_project(project) and scope == "user":
        scope = "project"
        scope_inferred = True
    clean_project = normalize_project(project) if scope == "project" else ""
    derived_title = title
    if not (derived_title and derived_title.strip()) and memory_type == "procedure" and clean_trigger:
        derived_title = clean_trigger
    memory_title_value = memory_title(clean_text, derived_title)
    summary = memory_summary_line(clean_text)
    record_list = [dict(record) for record in records] if records is not None else memory_records(wiki_dir)
    superseded_path: Path | None = None
    superseded_record: dict[str, object] | None = None
    if supersedes:
        superseded_path, superseded_record, supersede_error = resolve_memory_page(
            wiki_dir, supersedes, records=record_list
        )
        if supersede_error:
            raise ValueError(f"supersedes: {supersede_error}")
        assert superseded_path is not None and superseded_record is not None
        if not is_active_memory(superseded_record):
            raise ValueError("supersedes target must be an active memory")
        if carries_rules(superseded_record):
            raise ValueError(retire_rule_refusal(superseded_record, "supersede"))
    superseded_name = str(superseded_record.get("name")) if superseded_record else ""
    conflict_candidates = memory_conflict_candidates(
        record_list,
        clean_text,
        title,
        memory_type,
        scope,
        project=clean_project,
    )
    if superseded_name:
        conflict_candidates = [
            candidate for candidate in conflict_candidates
            if str(candidate.get("name")) != superseded_name
        ]
    if conflict_candidates and not allow_conflict:
        return {
            "created": False,
            "conflict": True,
            "message": (
                "This memory may conflict with an active memory. If it replaces an outdated "
                "memory, rerun with supersedes=<name> to archive the old one with lineage; "
                "review or update the existing memory, or pass allow_conflict if both should coexist."
            ),
            "title": memory_title_value,
            "memory_type": memory_type,
            "scope": scope,
            "visibility": clean_visibility,
            "project": clean_project,
            "conflict_candidates": conflict_candidates,
        }

    duplicate_candidates = memory_duplicate_candidates(
        record_list,
        clean_text,
        title,
        memory_type,
        scope,
        project=clean_project,
    )
    if superseded_name:
        duplicate_candidates = [
            candidate for candidate in duplicate_candidates
            if str(candidate.get("name")) != superseded_name
        ]
    # A claim cannot be both the same and opposing: records already identified
    # as conflicts are handled by the conflict path (with supersede guidance)
    # and must not also block the write as duplicates.
    conflict_names = {str(candidate.get("name")) for candidate in conflict_candidates}
    duplicate_candidates = [
        candidate for candidate in duplicate_candidates
        if str(candidate.get("name")) not in conflict_names
    ]
    if duplicate_candidates and not allow_duplicate:
        # The same sentence with a different number or name in it is a
        # changed fact, not a repeat. Notes skip conflict detection, so this
        # is where a plain `remember` of a new value lands: say how to
        # replace the old one instead of only calling it a duplicate.
        new_values = claim_values(clean_text)
        by_name = {str(record.get("name") or ""): record for record in record_list}
        changed_value = ""
        for candidate in duplicate_candidates:
            saved = by_name.get(str(candidate.get("name") or ""))
            saved_values = claim_values(str(saved.get("tldr") or "")) if saved else set()
            if new_values and saved_values and new_values != saved_values:
                changed_value = str(candidate.get("name") or "")
                break
        return {
            "created": False,
            "duplicate": True,
            "changed_value": changed_value,
            "message": (
                f"A similar active memory holds a different value. If this replaces it, rerun with "
                f"supersedes={changed_value} to archive the old one with lineage; pass allow_duplicate "
                "only if both should stand."
                if changed_value else
                "Similar active memory already exists. Review or update the existing memory, or pass "
                "allow_duplicate if this is intentional."
            ),
            "title": memory_title_value,
            "memory_type": memory_type,
            "scope": scope,
            "visibility": clean_visibility,
            "project": clean_project,
            "candidates": duplicate_candidates,
        }
    # Meaning-level check, only when the user set up the local NLI model:
    # flag (never block) stored claims this one may contradict, so review
    # catches what the word rules above cannot see.
    scorer = load_contradiction_scorer() if contradiction_scorer == "auto" else contradiction_scorer
    possible_contradictions: list[dict[str, object]] = []
    if callable(scorer):
        possible_contradictions = nli_contradiction_flags(
            record_list, clean_text, title, memory_type, scope, clean_project,
            scorer,  # type: ignore[arg-type]  # callable() checked; signature is the caller's contract
            exclude_names={str(c.get("name")) for c in conflict_candidates} | {superseded_name or ""},
        )
    memories_dir = wiki_dir / "memories"
    memories_dir.mkdir(parents=True, exist_ok=True)
    page_path = unique_page_path(memories_dir, slugify(memory_title_value))
    page_name = page_path.stem
    tag_values = ["memory", memory_type]
    for tag in csv_values(tags):
        slug_tag = slugify(tag, fallback="")
        if slug_tag and slug_tag not in tag_values:
            tag_values.append(slug_tag)
    project_line = f'project: "{frontmatter_string(clean_project)}"\n' if clean_project else ""
    review_after_line = f'review_after: "{frontmatter_string(clean_review_after)}"\n' if clean_review_after else ""
    expires_at_line = f'expires_at: "{frontmatter_string(clean_expires_at)}"\n' if clean_expires_at else ""
    trigger_line = f'trigger: "{frontmatter_string(clean_trigger)}"\n' if clean_trigger else ""
    applies_when_line = (
        f'applies_when: "{frontmatter_string(clean_applies_when)}"\n' if clean_applies_when else ""
    )
    supersedes_line = f'supersedes: "{frontmatter_string(superseded_name)}"\n' if superseded_name else ""
    context_line = f'context: "{frontmatter_string(clean_context)}"\n' if clean_context else ""
    review_note_line = ""
    if possible_contradictions:
        disputed = ", ".join(str(flag["name"]) for flag in possible_contradictions)
        review_note_line = (
            f'review_note: "{frontmatter_string(f"May contradict {disputed} (local NLI); review before relying on either.")}"\n'
        )


    if memory_type == "procedure":
        use_when = (
            f"- {clean_trigger}" if clean_trigger
            else "- An agent starts a task this procedure covers."
        )
        use_when += "\n- Follow the steps in order; confirm with the user before deviating."
    else:
        use_when = (
            f"- An agent needs relevant {scope} context for future work.\n"
            f"- A future answer depends on this {memory_type}."
        )

    page = f"""---
type: memory
title: "{frontmatter_string(memory_title_value)}"
memory_type: {memory_type}
scope: {scope}
visibility: {clean_visibility}
{project_line}status: active
date_captured: "{timestamp}"
source: "{frontmatter_string(clean_source)}"
review_status: pending
{review_after_line}{expires_at_line}{trigger_line}{applies_when_line}{supersedes_line}{context_line}{review_note_line}reviewed_at: ""
tags: {yaml_list(tag_values)}
---

# {memory_title_value}

> **TLDR:** {summary}

## Memory

{clean_text}

## Use This When

{use_when}

## Source

{clean_source}
"""
    journal_paths = [f"wiki/memories/{page_path.name}", "wiki/index.md", "wiki/_backlinks.json", "wiki/log.md"]
    if superseded_path is not None:
        journal_paths.insert(1, f"wiki/memories/{superseded_path.name}")
    with operation_journal(
        wiki_dir,
        "remember",
        memory_title_value,
        timestamp=timestamp,
        paths=journal_paths,
    ):
        page = add_anchors_to_page(page, f"{clean_text}\n{clean_context}")
        pin = _project_commit_pin(clean_project) if scope == "project" else ""
        if pin:
            page = update_frontmatter_fields(page, {"commit": f'"{pin}"'})
        if clean_enforce:
            page = update_frontmatter_fields(page, {"enforce": clean_enforce})
        atomic_write_text(page_path, page)
        if superseded_path is not None and superseded_record is not None:
            # Supersession is one atomic story: the successor records what it
            # replaces, and the predecessor is archived with forward lineage
            # instead of silently coexisting or being deleted.
            old_text = superseded_path.read_text(encoding="utf-8", errors="replace")
            atomic_write_text(superseded_path, update_frontmatter_fields(
                old_text,
                {
                    "status": "archived",
                    "archived_at": f'"{timestamp}"',
                    "archive_reason": f'"{frontmatter_string(f"superseded by {page_name}")}"',
                    "superseded_by": f'"{frontmatter_string(page_name)}"',
                },
                remove={"restored_at"},
            ))
        update_memory_index(wiki_dir / "index.md", page_name, memory_title_value, summary, memory_type, scope)
        if log_writer:
            log_lines = [
                f"Created: memories/{page_path.name}",
                f"Type: {memory_type}",
                f"Scope: {scope}",
                f"Visibility: {clean_visibility}",
            ]
            if superseded_name:
                log_lines.append(f"Supersedes: {superseded_name} (archived)")
            log_writer(
                timestamp,
                "remember",
                memory_title_value,
                log_lines,
            )
        backlinks_rebuilt = rebuild_backlinks() if rebuild_backlinks else False
    return {
        "created": True,
        "enforce": clean_enforce,
        # A constraint naming a command can become an enforced rule; the
        # person decides (lnk enforce), Link never enables one on its own.
        "enforce_suggestions": [] if clean_enforce else suggest_enforce_rules(clean_text),
        "scope_inferred_from_project": scope_inferred,
        "supersedes": superseded_name,
        "name": page_name,
        "path": f"wiki/memories/{page_path.name}",
        "title": memory_title_value,
        "memory_type": memory_type,
        "scope": scope,
        "visibility": clean_visibility,
        "project": clean_project,
        "review_after": clean_review_after,
        "expires_at": clean_expires_at,
        "backlinks_rebuilt": bool(backlinks_rebuilt),
        "duplicate_override": bool(duplicate_candidates and allow_duplicate),
        "duplicate_candidates": duplicate_candidates,
        "conflict_override": bool(conflict_candidates and allow_conflict),
        "conflict_candidates": conflict_candidates,
        "possible_contradictions": possible_contradictions,
    }


# Neighbours checked by the NLI model per write: the closest few, and only
# when their subject words overlap enough to be about the same thing.
# scripts/eval_contradiction_flags.py measures it on 20 revisions and 216
# unrelated pairs sharing a subject word: the model alone flags 107 of the
# unrelated pairs at 0.9 (it reads two different rules as mutually
# exclusive); requiring 30% subject overlap removes every one of them.
NLI_NEIGHBOURS = 5
NLI_MIN_SUBJECT_OVERLAP = 0.3


def nli_contradiction_flags(
    records: Iterable[Mapping[str, object]],
    text: str,
    title: str | None,
    memory_type: str,
    scope: str,
    project: str | None,
    scorer: ContradictionScorer,
    *,
    exclude_names: Collection[str] = (),
    limit: int = NLI_NEIGHBOURS,
) -> list[dict[str, object]]:
    """Stored memories a local NLI model reads as contradicting the new one."""
    if memory_type not in MEMORY_CONFLICT_TYPES:
        return []
    new_claim = memory_summary_line(text) or memory_title(text, title)
    new_words = cached_stems(frozenset(significant_memory_tokens(f"{memory_title(text, title)} {text}"))) - _CONFLICT_CUE_TOKENS
    project_name = normalize_project(project)
    excluded = {name for name in exclude_names if name}
    neighbours: list[tuple[float, Mapping[str, object]]] = []
    for record in records:
        name = str(record.get("name") or "")
        if name in excluded or not is_active_memory(record):
            continue
        record_type = str(record.get("memory_type") or "")
        if record_type != memory_type and {record_type, memory_type} != {"preference", "decision"}:
            continue
        if scope == "project" and not memory_visible_for_project(record, project_name):
            continue
        head = f"{record.get('title') or ''} {record.get('tldr') or ''}"
        head_words = cached_stems(frozenset(significant_memory_tokens(head))) - _CONFLICT_CUE_TOKENS
        union = new_words | head_words
        overlap = len(new_words & head_words) / len(union) if union else 0.0
        if overlap >= NLI_MIN_SUBJECT_OVERLAP:
            neighbours.append((overlap, record))
    neighbours.sort(key=lambda item: -item[0])
    chosen = [record for _, record in neighbours[:limit]]
    if not chosen:
        return []
    try:
        probabilities = scorer([(str(r.get("tldr") or r.get("title") or ""), new_claim) for r in chosen])
    except Exception:
        return []  # a model failure must never break a save
    flags = []
    for record, probability in zip(chosen, probabilities):
        if probability >= CONTRADICTION_THRESHOLD:
            flags.append({
                "name": str(record.get("name") or ""),
                "title": str(record.get("title") or ""),
                "probability": round(float(probability), 3),
            })
    return flags


def memory_inbox(
    records: Iterable[Mapping[str, object]],
    limit: int = 20,
    include_archived: bool = False,
    review_command: str = "review-memory",
    project: str | None = None,
    command_target: str | Path = ".",
) -> dict[str, object]:
    limit = max(1, min(limit, 50))
    project_name = normalize_project(project)
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    items: list[dict[str, object]] = []
    for record in records:
        if not memory_visible_for_project(record, project_name):
            continue
        if not include_archived and str(record.get("status") or "").lower() == "archived":
            continue
        issues = memory_review_issues(record, review_command=review_command)
        if not issues:
            continue
        item = slim_memory(record)
        item["issues"] = issues
        item["issue_count"] = len(issues)
        item["actions"] = memory_action_hints(
            record,
            issues=issues,
            review_command=review_command,
            command_target=command_target,
        )
        item["primary_action"] = primary_memory_action(item["actions"])
        item["highest_severity"] = min(
            (issue["severity"] for issue in issues),
            key=lambda severity: severity_rank.get(severity, 9),
        )
        items.append(item)
    items.sort(key=lambda item: (
        severity_rank.get(str(item["highest_severity"]), 9),
        -int(item["issue_count"]),
        str(item.get("date_captured") or ""),
        str(item.get("title") or "").lower(),
    ))
    counts_by_severity: dict[str, int] = {}
    for item in items:
        severity = str(item["highest_severity"])
        counts_by_severity[severity] = counts_by_severity.get(severity, 0) + 1
    return {
        "review_count": len(items),
        "counts_by_severity": counts_by_severity,
        "include_archived": include_archived,
        "project": project_name,
        "next_actions": [
            item["primary_action"]
            for item in items[:limit]
            if item.get("primary_action")
        ],
        "items": items[:limit],
    }


def count_values(records: Iterable[Mapping[str, object]], field: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        value = str(record.get(field) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def top_tags(records: Iterable[Mapping[str, object]], limit: int = 12) -> list[dict[str, object]]:
    counts: dict[str, int] = {}
    skip = {"memory", *MEMORY_TYPES}
    for record in records:
        for tag in record.get("tags", []):
            tag_text = str(tag).strip()
            if not tag_text or tag_text in skip:
                continue
            counts[tag_text] = counts.get(tag_text, 0) + 1
    return [
        {"tag": tag, "count": count}
        for tag, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    ]


def recent_memories(records: Iterable[Mapping[str, object]]) -> list[dict[str, object]]:
    return sorted(
        (dict(record) for record in records),
        key=lambda record: (
            str(record.get("date_captured") or ""),
            str(record.get("title") or "").lower(),
        ),
        reverse=True,
    )


def memory_profile(
    records: Iterable[Mapping[str, object]],
    limit: int = 10,
    review_command: str = "review-memory",
    project: str | None = None,
) -> dict[str, object]:
    limit = max(1, min(limit, 50))
    project_name = normalize_project(project)
    record_list = [
        dict(record)
        for record in records
        if memory_visible_for_project(record, project_name)
    ]
    active_records = [record for record in record_list if is_active_memory(record)]
    archived_records = [
        record for record in record_list
        if str(record.get("status") or "").lower() == "archived"
    ]
    recent = [slim_memory(record) for record in recent_memories(active_records)]

    def typed(memory_type: str) -> list[dict[str, object]]:
        return [
            slim_memory(record)
            for record in recent_memories(active_records)
            if str(record.get("memory_type") or "") == memory_type
        ][:limit]

    return {
        "memory_count": len(record_list),
        "active_count": len(active_records),
        "review_count": memory_inbox(record_list, limit=limit, review_command=review_command)["review_count"],
        "project": project_name,
        "by_type": count_values(record_list, "memory_type"),
        "by_scope": count_values(record_list, "scope"),
        "by_visibility": count_values(record_list, "visibility"),
        "by_project": count_values(
            [
                record
                for record in record_list
                if str(record.get("scope") or "") == "project"
                and normalize_project(str(record.get("project") or ""))
            ],
            "project",
        ),
        "by_status": count_values(record_list, "status"),
        "top_tags": top_tags(record_list),
        "recent": recent[:limit],
        "preferences": typed("preference"),
        "decisions": typed("decision"),
        "projects": typed("project"),
        "archived": [slim_memory(record) for record in recent_memories(archived_records)][:limit],
    }


def memory_audit_report(
    profile: Mapping[str, object],
    inbox: Mapping[str, object],
    captures: Mapping[str, object],
    next_actions: Iterable[Mapping[str, object]],
    project: str | None = None,
) -> dict[str, object]:
    """Build the shared memory/capture risk report for CLI, HTTP, and MCP."""
    project_name = normalize_project(project)
    review_count = int(inbox.get("review_count") or 0)
    capture_count = int(captures.get("count") or 0)
    capture_warning_count = int(captures.get("warning_count") or 0)
    capture_read_warning_count = int(captures.get("read_warning_count") or 0)
    risk_factors: list[dict[str, object]] = []
    if review_count:
        risk_factors.append({
            "code": "memory_review_backlog",
            "count": review_count,
            "message": f"{review_count} memory item(s) need review or cleanup.",
        })
    if capture_count:
        risk_factors.append({
            "code": "raw_capture_backlog",
            "count": capture_count,
            "message": f"{capture_count} raw capture(s) are waiting for review.",
        })
    if capture_warning_count:
        risk_factors.append({
            "code": "capture_secret_warnings",
            "count": capture_warning_count,
            "message": f"{capture_warning_count} raw capture(s) contain secret-looking values.",
        })
    if capture_read_warning_count:
        risk_factors.append({
            "code": "capture_read_warnings",
            "count": capture_read_warning_count,
            "message": f"{capture_read_warning_count} raw capture(s) could not be read.",
        })
    return {
        "status": "needs_attention" if risk_factors else "healthy",
        "project": project_name,
        "profile": dict(profile),
        "inbox": dict(inbox),
        "captures": dict(captures),
        "risk_factors": risk_factors,
        "next_actions": [dict(action) for action in next_actions],
    }


def memory_audit_next_actions(
    *,
    mode: str,
    inbox: Mapping[str, object],
    captures: Mapping[str, object],
    risk_factors: Iterable[Mapping[str, object]] = (),
    project: str | None = None,
    root: object = ".",
) -> list[dict[str, object]]:
    """Build runtime-specific next actions for a shared memory audit report."""
    project_name = normalize_project(project)
    review_recommended = bool(inbox.get("review_count"))
    capture_recommended = bool(captures.get("count") or captures.get("read_warning_count"))
    risks = list(risk_factors)

    if mode == "cli":
        project_args = ["--project", project_name] if project_name else []
        return [
            {
                "label": "Review memory inbox",
                "command": display_command(["lnk", "memory-inbox", str(root), *project_args]),
                "recommended": review_recommended,
            },
            {
                "label": "Review raw captures",
                "command": display_command(["lnk", "capture-inbox", str(root), *project_args]),
                "recommended": capture_recommended,
            },
            {
                "label": "Run doctor",
                "command": display_command(["lnk", "doctor", str(root)]),
                "recommended": not risks,
            },
        ]

    if mode == "mcp":
        project_arg = f', project="{project_name}"' if project_name else ""
        capture_command = f"capture_inbox({project_arg.lstrip(', ')})" if project_arg else "capture_inbox()"
        return [
            {
                "label": "Review memory inbox",
                "tool": "memory_inbox",
                "command": f"memory_inbox(include_archived=true{project_arg})",
                "recommended": review_recommended,
            },
            {
                "label": "Review raw captures",
                "tool": "capture_inbox",
                "command": capture_command,
                "recommended": capture_recommended,
            },
            {
                "label": "Explain a memory",
                "tool": "explain_memory",
                "command": 'explain_memory(identifier="<memory-name>")',
                "recommended": False,
            },
        ]

    if mode == "web":
        project_query = f"?project={urllib.parse.quote(project_name, safe='')}" if project_name else ""
        project_args = ["--project", project_name] if project_name else []
        return [
            {
                "label": "Review memory inbox",
                "detail": "Review pending, stale, invalid, or underspecified memories.",
                "href": f"/inbox{project_query}",
                "command": display_command(["lnk", "memory-inbox", str(root), *project_args]),
                "recommended": review_recommended,
            },
            {
                "label": "Review raw captures",
                "detail": "Accept, redact, or delete saved proposal-only raw captures.",
                "href": f"/captures{project_query}",
                "command": display_command(["lnk", "capture-inbox", str(root), *project_args]),
                "recommended": capture_recommended,
            },
            {
                "label": "Run doctor",
                "detail": "Check graph, source, memory, raw capture, and secret hygiene.",
                "href": "",
                "command": display_command(["lnk", "doctor", str(root)]),
                "recommended": not risks,
            },
        ]

    raise ValueError(f"Unsupported memory audit action mode: {mode}")


def add_capture_review_to_brief(
    payload: Mapping[str, object],
    captures: Mapping[str, object],
    command_target: str | Path = ".",
) -> dict[str, object]:
    """Attach raw-capture review state, backlog signal, and guidance to a brief."""
    result = dict(payload)
    capture_payload = dict(captures)
    guidance = [str(item) for item in result.get("agent_guidance", [])]
    result["captures"] = capture_payload
    capture_count = int(capture_payload.get("count") or 0)
    warning_count = int(capture_payload.get("warning_count") or 0)
    read_warning_count = int(capture_payload.get("read_warning_count") or 0)
    if capture_count:
        plural = "s" if capture_count != 1 else ""
        guidance.append(
            f"Review {capture_count} saved raw capture{plural} before accepting or deleting capture state."
        )
    if warning_count:
        guidance.append("Redact raw captures with secret warnings before sharing snippets or using their contents.")
    if read_warning_count:
        guidance.append("Fix unreadable raw captures before deciding whether capture memory should be accepted or deleted.")
    review = result.get("review") if isinstance(result.get("review"), Mapping) else {}
    backlog = memory_backlog_summary(
        capture_count=capture_count,
        needs_review_count=int(review.get("count") or 0),
        command_target=command_target,
    )
    result["backlog"] = backlog
    if backlog.get("backlog"):
        guidance.append(
            "The memory backlog is above threshold; offer the user a short consolidation pass "
            f"({backlog.get('command')} prints a read-only plan with approve/discard commands)."
        )
    result["agent_guidance"] = guidance
    return result


# How the agent should answer, format, cite or behave: preferences that hold
# for every task rather than for a topic.
_STANDING_PREFERENCE_RE = re.compile(
    r"\b(?:answers?|repl(?:y|ies)|respon(?:d|ses?)|explain|explanations?|tone|concise|verbose|brief|"
    r"short|terse|cite|citations?|sources?|format(?:ting)?|markdown|bullets?|emoji|language|english|"
    r"ask (?:me|before)|confirm before|summar(?:y|ies|ize)|code comments?)\b",
    re.IGNORECASE,
)
STANDING_BRIEF_SLOTS = 2


def standing_preferences(
    records: Iterable[Mapping[str, object]],
    project: str | None = None,
    limit: int = STANDING_BRIEF_SLOTS,
) -> list[Mapping[str, object]]:
    """Active, unconditional user preferences about how the agent behaves.

    Reviewed ones first, then most recent. A preference fenced with
    applies_when is conditional by definition and is left to task recall.
    """
    project_name = normalize_project(project)
    found: list[Mapping[str, object]] = []
    for record in recent_memories(list(records)):
        if str(record.get("memory_type") or "") != "preference":
            continue
        if str(record.get("scope") or "user") != "user" or str(record.get("applies_when") or "").strip():
            continue
        if not is_active_memory(record) or not memory_visible_for_project(record, project_name):
            continue
        head = f"{record.get('title') or ''} {record.get('tldr') or ''}"
        if _STANDING_PREFERENCE_RE.search(head):
            found.append(record)
    found.sort(key=lambda record: str(record.get("review_status") or "") != "reviewed")
    return found[:limit]


def memory_brief(
    records: Iterable[Mapping[str, object]],
    query: str = "",
    limit: int = 6,
    review_command: str = "review-memory",
    project: str | None = None,
    command_target: str | Path = ".",
    semantic_scores: Mapping[str, float] | None = None,
    context_path: str | None = None,
) -> dict[str, object]:
    """Return the compact memory payload an agent should read before work."""
    limit = max(1, min(limit, 20))
    q = query.strip()
    project_name = normalize_project(project)
    record_list = [
        dict(record)
        for record in records
        if memory_visible_for_project(record, project_name)
    ]
    profile = memory_profile(record_list, limit=limit, review_command=review_command, project=project_name)
    # The brief goes to agents: a teammate's memory nobody here has reviewed
    # stays out of its review list, title included (memory-inbox shows it).
    inbox = memory_inbox(
        [record for record in record_list if not memory_quarantined(record)],
        limit=limit,
        review_command=review_command,
        command_target=command_target,
    )

    if q:
        relevant = recall_memories(
            record_list, q, limit=limit, project=project_name,
            semantic_scores=semantic_scores, context_path=context_path,
        )
        selection = "query"
    else:
        relevant = []
        seen: set[str] = set()
        # Standing preferences first: how the user wants answers shaped
        # applies to every task yet shares no words with any of them, so
        # task recall never finds it and recency alone let it fall out of a
        # five-item brief (found by the behavioral A/B harness).
        for record in standing_preferences(record_list, project=project_name, limit=min(STANDING_BRIEF_SLOTS, limit)):
            relevant.append(slim_memory(record))
            seen.add(str(record.get("name") or ""))
        for memory_type in ("preference", "decision", "project"):
            if len(relevant) >= limit:
                break
            for record in recent_memories(record_list):
                name = str(record.get("name") or "")
                if name in seen:
                    continue
                if not is_active_memory(record):
                    continue
                if str(record.get("memory_type") or "") != memory_type:
                    continue
                if memory_applicability(
                    record, query="", project=project_name, context_path=context_path
                ) == "out_of_context":
                    # Conditional memories stay out of startup briefs unless
                    # their context matches; they surface via task recall.
                    continue
                relevant.append(slim_memory(record))
                seen.add(name)
                if len(relevant) >= limit:
                    break
            if len(relevant) >= limit:
                break
        if len(relevant) < limit:
            for record in recent_memories(record_list):
                name = str(record.get("name") or "")
                if name in seen or not is_active_memory(record):
                    continue
                if memory_applicability(
                    record, query="", project=project_name, context_path=context_path
                ) == "out_of_context":
                    continue
                relevant.append(slim_memory(record))
                seen.add(name)
                if len(relevant) >= limit:
                    break
        selection = "startup"

    guidance = [
        "Use relevant_memories as durable local context before answering or coding.",
        # Agents follow a stale instruction over the code in front of them
        # unless told which wins; one sentence of precedence reverses that.
        "When a memory or instruction file disagrees with the current code, the code wins: "
        "follow the code, say what disagrees, and suggest the user update the memory.",
        # Named for both surfaces: the default MCP surface has no
        # explain_memory or propose_memories tools, so naming those sent
        # agents looking for tools that were not there.
        "Before relying on a surprising, stale, or high-impact memory, explain it "
        "(MCP review action=explain, or lnk explain-memory).",
        "Only write memory after explicit user approval; propose candidates first "
        "(MCP admin action=propose_memories, or lnk propose-memories).",
        "If a new memory duplicates an existing one, update the existing memory instead of creating another page.",
    ]
    if inbox["review_count"]:
        guidance.insert(
            1,
            "Some memories need review; treat them as provisional when they affect an important decision.",
        )

    return {
        "query": q,
        "project": project_name,
        "selection": selection,
        "profile": profile,
        "relevant_count": len(relevant),
        "relevant_memories": relevant,
        "review": {
            "count": inbox["review_count"],
            "counts_by_severity": inbox["counts_by_severity"],
            "items": inbox["items"],
        },
        "agent_guidance": guidance,
    }


# Inflections that turn one word into another form of itself. Matching a
# query word against a field used plain substring tests, which found real
# forms ("package" in "packages") but also noise: "main" inside "domain",
# "the" inside "theme", "how" inside "show". A word now matches a field token
# only when they are equal or differ by one of these endings.
_INFLECTION_SUFFIXES = frozenset({
    "s", "es", "d", "ed", "ing", "er", "ers", "ion", "ions", "ment", "ments", "ly", "al",
})


def _same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < 3 or not long_.startswith(short):
        return False
    return long_[len(short):] in _INFLECTION_SUFFIXES


@functools.lru_cache(maxsize=65_536)
def _word_forms(token: str) -> frozenset[str]:
    """Every string that _same_word would accept for this token."""
    forms = {token + suffix for suffix in _INFLECTION_SUFFIXES}
    for suffix in _INFLECTION_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            forms.add(token[: -len(suffix)])
    return frozenset(forms)


def _field_has_word(field_tokens: set[str] | frozenset[str], token: str) -> bool:
    if token in field_tokens:
        return True
    if len(token) < 3:
        return False
    return not field_tokens.isdisjoint(_word_forms(token))


def _plural_forms(token: str) -> tuple[str, ...]:
    forms = [token + "s", token + "es"]
    if token.endswith("es"):
        forms.append(token[:-2])
    if token.endswith("s"):
        forms.append(token[:-1])
    return tuple(forms)


def _field_has_exact_word(field_tokens: set[str], token: str) -> bool:
    """The word itself or its plural: "commit" and "commits" are one word."""
    return token in field_tokens or any(form in field_tokens for form in _plural_forms(token))


@functools.lru_cache(maxsize=1024)
def _query_terms(q: str) -> tuple[tuple[str, ...], frozenset[str], frozenset[str]]:
    """A query's words, content words and expansions, computed once per query."""
    tokens = tuple(token for token in re.split(r"\W+", q) if len(token) >= 3 or token in _KNOWN_ACRONYMS)
    return tokens, frozenset(significant_memory_tokens(q)), frozenset(expanded_memory_query_tokens(q))


def covering_memory(query: str, ranked: Sequence[Mapping[str, object]]) -> Mapping[str, object] | None:
    """The memory that answers the part of the question the top one says nothing about.

    "Which database client library should the new service import?" ranks a
    logging-library memory first on "library" and "new", with the database
    memory below it. Two content words the top memory's head lacks and
    another's head has is the test: one shared word is usually coincidence.
    As in score_memory, a word in the title counts for more: it settles a tie.
    """
    if len(ranked) < 2:
        return None

    def head(memory: Mapping[str, object]) -> frozenset[str]:
        return cached_field_tokens(
            " ".join(str(memory.get(field) or "") for field in ("title", "tldr", "trigger")))

    top = head(ranked[0])
    missing = [word for word in _query_terms(query.lower().strip())[1] if not _field_has_word(top, word)]
    best: Mapping[str, object] | None = None
    best_cover = (1, len(missing))
    for memory in ranked[1:]:
        if memory.get("applicability") == "out_of_context":
            continue
        words = head(memory)
        title = cached_field_tokens(str(memory.get("title") or ""))
        cover = (sum(1 for word in missing if _field_has_word(words, word)),
                 sum(1 for word in missing if _field_has_word(title, word)))
        if cover > best_cover:
            best, best_cover = memory, cover
    return best


@functools.lru_cache(maxsize=1024)
def _query_vocabulary(q: str) -> frozenset[str]:
    """Every word form a record must contain for score_memory to be non-zero.

    Used to skip records that share nothing with the query before scoring
    them. Covers exact words, inflected forms, plurals, stems and the small
    synonym groups, so skipping never changes a score.
    """
    tokens, significant, expanded = _query_terms(q)
    vocabulary: set[str] = set(tokens) | set(significant) | set(expanded)
    for token in list(vocabulary):
        vocabulary |= _word_forms(token)
        vocabulary |= set(_plural_forms(token))
        vocabulary.add(stem_memory_token(token))
    return frozenset(vocabulary)


# Stores smaller than this carry too little signal for document frequency
# to mean anything; every word is weighted 1.0 there.
IDF_MIN_RECORDS = 20


def query_word_weights(records: Sequence[Mapping[str, object]], query: str) -> dict[str, float]:
    """How much each query word should count, from how rare it is here.

    A word in nearly every memory ("service", "new", "library" in a small
    store) says little about which memory is meant; a rare one ("database",
    "vault") says a lot. Weights run from 0.5 for a word in every memory to
    1.5 for a word in one. Computed per query over the candidate records,
    offline and deterministic.
    """
    words = {token for token in re.split(r"\W+", query.lower()) if len(token) >= 3}
    words |= significant_memory_tokens(query)
    if len(records) < IDF_MIN_RECORDS or not words:
        return {}
    document_frequency = dict.fromkeys(words, 0)
    for record in records:
        present = _record_word_set(record)
        for word in words:
            if word in present or stem_memory_token(word) in present:
                document_frequency[word] += 1
    total = len(records)
    scale = math.log(total + 1)
    weights: dict[str, float] = {}
    for word, frequency in document_frequency.items():
        rarity = math.log((total + 1) / (frequency + 1)) / scale if scale else 0.0
        weights[word] = 0.5 + min(1.0, max(0.0, rarity))
    return weights


def _record_tags(record: Mapping[str, object]) -> list[object]:
    tags = record.get("tags")
    return list(tags) if isinstance(tags, (list, tuple, set)) else []


_WORD_SET_FIELDS = ("title", "tldr", "trigger", "body", "context")


def _record_word_set(record: Mapping[str, object]) -> frozenset[str]:
    # Keyed on the field text itself, so an edited memory gets a new entry
    # and recall does not rebuild the same union for every record twice.
    key = tuple(str(record.get(field) or "") for field in _WORD_SET_FIELDS)
    return _word_set_of(key + (" ".join(str(tag) for tag in _record_tags(record)),))


@functools.lru_cache(maxsize=131_072)
def _word_set_of(fields: tuple[str, ...]) -> frozenset[str]:
    tokens: frozenset[str] = frozenset()
    for value in fields:
        if value:
            tokens |= cached_field_tokens(value)
    return tokens | cached_stems(tokens)


@functools.lru_cache(maxsize=262_144)
def cached_field_tokens(text: str) -> frozenset[str]:
    return frozenset(memory_tokens(text))


@functools.lru_cache(maxsize=262_144)
def cached_stems(tokens: frozenset[str]) -> frozenset[str]:
    return frozenset(stemmed_memory_tokens(set(tokens)))


def score_memory(
    record: Mapping[str, object],
    query: str,
    word_weights: Mapping[str, float] | None = None,
) -> int:
    weight = word_weights or {}
    q = query.lower().strip()
    tokens, significant_tokens, expanded_tokens = _query_terms(q)
    title = str(record.get("title", "")).lower()
    tldr = str(record.get("tldr", "")).lower()
    body = str(record.get("body", "")).lower()
    tags = " ".join(str(tag).lower() for tag in record.get("tags", []))
    # A procedure's trigger phrase describes when it applies; score it like
    # the intent-bearing head fields so task-shaped queries find recipes.
    trigger = str(record.get("trigger") or "").lower()
    if trigger:
        tldr = f"{tldr} {trigger}".strip()
    # Retrieval context: text from around the memory's origin (neighboring
    # dialogue turns, surrounding notes). It helps recall FIND the memory but
    # is never part of the claim — echoes, duplicates, and conflicts compare
    # claims only (memory_claim_text), and slim output drops it. Measured on
    # LoCoMo: indexing turns with +/-1 neighbors lifts hit@10 0.685 -> 0.749.
    context = str(record.get("context") or "").lower()
    if context:
        body = f"{body} {context}".strip()
    # Tokenized once per distinct field text, not once per query: the
    # record cache hands back the same string objects, whose hashes Python
    # keeps, so these lookups cost almost nothing after the first query.
    title_tokens = set(cached_field_tokens(str(record.get("title", ""))))
    tldr_tokens = set(cached_field_tokens(str(record.get("tldr", ""))))
    if trigger:
        tldr_tokens |= cached_field_tokens(str(record.get("trigger") or ""))
    body_tokens = set(cached_field_tokens(str(record.get("body", ""))))
    if context:
        body_tokens |= cached_field_tokens(str(record.get("context") or ""))
    tags_tokens = set(cached_field_tokens(tags))
    score = 0
    if q and _contains_phrase(title, q):
        score += 20
    if q and (_contains_phrase(tldr, q) or (trigger and _contains_phrase(trigger, q))):
        score += 12
    if q and _contains_phrase(tags, q):
        score += 8
    if q and _contains_phrase(body, q):
        score += 4
    substring_tokens = {token for token in significant_tokens if _substring_script(token)}
    for token in substring_tokens:
        token_points = (
            (6 if token in title else 0) + (4 if token in tldr else 0)
            + (3 if token in tags else 0) + (1 if token in body else 0)
        )
        score += round(token_points * weight.get(token, 1.0))
    for token in tokens:
        if token in MEMORY_STOPWORDS or token in substring_tokens:
            continue
        # Exact words carry full weight; another form of the word ("required"
        # for "require") counts a little less, so an exact match wins a tie.
        token_points = 0
        if _field_has_exact_word(title_tokens, token):
            token_points += 6
        elif _field_has_word(title_tokens, token):
            token_points += 4
        if _field_has_exact_word(tldr_tokens, token):
            token_points += 4
        elif _field_has_word(tldr_tokens, token):
            token_points += 3
        if _field_has_exact_word(tags_tokens, token):
            token_points += 3
        elif _field_has_word(tags_tokens, token):
            token_points += 2
        if token in body_tokens:
            token_points += 1
        score += round(token_points * weight.get(token, 1.0))
    if significant_tokens:
        head_text = f"{title} {tldr} {tags}"
        found_head = {token for token in substring_tokens if token in head_text}
        found_any = found_head | {token for token in substring_tokens if token in body}
        searchable = title_tokens | tldr_tokens | tags_tokens | body_tokens | found_any
        if significant_tokens <= searchable:
            score += 8
        if significant_tokens <= (title_tokens | tldr_tokens | tags_tokens | found_head):
            score += 10
    for token in expanded_tokens - set(tokens):
        if token in title_tokens:
            score += 4
        if token in tldr_tokens:
            score += 3
        if token in tags_tokens:
            score += 2
        if token in body_tokens:
            score += 1
    # Stemmed pass: catch close paraphrases ("committing" vs "commit push")
    # that raw token equality misses, at lower weight than exact hits.
    exact_all = title_tokens | tldr_tokens | tags_tokens | body_tokens
    stemmed_head = cached_stems(frozenset(title_tokens | tldr_tokens | tags_tokens))
    stemmed_body = cached_stems(frozenset(body_tokens))
    for token in significant_tokens:
        if token in exact_all:
            continue
        stem = stem_memory_token(token)
        if stem in stemmed_head:
            score += 3
        elif stem in stemmed_body:
            score += 1
    return score


def _memory_date(value: object) -> datetime | None:
    text = str(value or "").strip().strip('"')
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(f"{text}T00:00:00+00:00")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def memory_temporal_boost(record: Mapping[str, object], as_of: str | None = None) -> int:
    """Score current, reviewed memories above old or stale memories.

    With `as_of`, "current" means current on that date: a memory archived
    since then was active when asked about, so it is not penalised for
    today's status, and its age is measured from that date. Penalising it
    made point-in-time recall rank the answer below unrelated memories.
    """
    boost = 0
    if str(record.get("review_status") or "").lower() == "reviewed":
        boost += 3
    if str(record.get("review_status") or "").lower() == "needs_update":
        boost -= 6
    as_of_day = _parse_date_field(as_of, "as_of") if as_of else None
    if as_of and as_of_day is not None:
        if not memory_active_at(record, as_of):
            boost -= 12
        reference = datetime.combine(as_of_day, datetime.min.time(), tzinfo=timezone.utc)
    else:
        if not is_active_memory(record):
            boost -= 12
        reference = datetime.now(timezone.utc)
    parsed = (
        _memory_date(record.get("updated_at"))
        or _memory_date(record.get("reviewed_at"))
        or _memory_date(record.get("date_captured"))
    )
    if parsed is not None:
        age_days = (reference - parsed).days
        if age_days <= 30:
            boost += 4
        elif age_days <= 180:
            boost += 2
        elif age_days > 730:
            boost -= 2
    memory_type = str(record.get("memory_type") or "").lower()
    if memory_type in {"preference", "decision", "project", "procedure"}:
        boost += 1
    return boost


def memory_rank_score(
    record: Mapping[str, object],
    match_score: int,
    project: str | None = None,
    salience: Mapping[str, int] | None = None,
    as_of: str | None = None,
) -> int:
    rank_score = match_score
    project_name = normalize_project(project)
    record_scope = str(record.get("scope") or "").lower()
    record_project = normalize_project(str(record.get("project") or ""))
    if project_name and record_scope == "project" and record_project == project_name:
        rank_score += 6
    rank_score += memory_temporal_boost(record, as_of=as_of)
    if salience:
        # Bounded on purpose: usage separates near-equals, it does not outrank
        # a better match. See usage.usage_salience.
        rank_score += salience.get(str(record.get("name") or ""), 0)
    return max(1, rank_score)


def list_recipes(
    records: Iterable[Mapping[str, object]],
    project: str | None = None,
    limit: int = 50,
) -> list[dict[str, object]]:
    """Active procedure memories, newest first, with their triggers."""
    project_name = normalize_project(project)
    recipes = [
        slim_memory(record) | {"steps": procedure_steps_excerpt(str(record.get("body") or ""))}
        for record in records
        if str(record.get("memory_type") or "") == "procedure"
        and is_active_memory(record)
        and memory_visible_for_project(record, project_name)
    ]
    recipes.sort(key=lambda item: str(item.get("updated_at") or item.get("date_captured") or ""), reverse=True)
    return recipes[: max(1, min(limit, 50))]


def render_recipes_text(recipes: Sequence[Mapping[str, object]], target: object = ".") -> tuple[int, str]:
    lines = ["Link recipes (procedural memory)"]
    if not recipes:
        lines.extend([
            "",
            "No recipes yet. Save one after a multi-step task:",
            f"  {display_command(['lnk', 'remember', '<steps>', str(target), '--type', 'procedure', '--trigger', '<when to use>'])}",
        ])
        return 0, "\n".join(lines)
    lines.append(f"{len(recipes)} recipe{'s' if len(recipes) != 1 else ''}")
    for recipe in recipes:
        lines.append("")
        lines.append(f"- {recipe.get('title')}")
        trigger = str(recipe.get("trigger") or "").strip()
        if trigger:
            lines.append(f"  When: {trigger}")
        lines.append(f"  {recipe.get('path')}")
        steps = str(recipe.get("steps") or "").strip()
        if steps:
            preview = steps.splitlines()[0][:100]
            lines.append(f"  First step: {preview}")
    return 0, "\n".join(lines)


def _annotate_recall_hit(
    record: Mapping[str, object],
    lexical_score: int,
    semantic_match: Mapping[str, float] | None,
    applicability: str,
    *,
    rank_score: int,
    score: int,
    query: str,
    severity_rank: Mapping[str, int],
) -> dict[str, object]:
    lexical_hit = lexical_score >= MEMORY_RECALL_MIN_SCORE
    issues = memory_review_issues(record)
    slim = slim_memory(record)
    slim["score"] = score
    slim["rank_score"] = rank_score
    if applicability != "unconditional":
        slim["applicability"] = applicability
    slim["match"] = (
        "hybrid" if (lexical_hit and semantic_match) else ("semantic" if semantic_match else "lexical")
    )
    if semantic_match:
        slim["semantic_similarity"] = float(semantic_match.get("cosine") or 0.0)
    # A match with no lexical evidence is honest about its basis: a
    # close paraphrase is at most moderate confidence, never strong.
    slim["confidence"] = (
        memory_recall_confidence(record, query) if lexical_hit else semantic_confidence_cap(semantic_match)
    )
    if str(record.get("memory_type") or "") == "procedure":
        # The steps are the value of a recipe; carry a bounded excerpt
        # so agents can follow it without another file read.
        slim["steps"] = procedure_steps_excerpt(str(record.get("body") or ""))
    slim["recall"] = recall_state(record, issues)
    slim["review_issue_count"] = len(issues)
    slim["highest_review_severity"] = (
        "none" if not issues else
        min(
            (str(issue.get("severity") or "low") for issue in issues),
            key=lambda severity: severity_rank.get(severity, 9),
        )
    )
    return slim


def recall_memories(
    records: Iterable[Mapping[str, object]],
    query: str,
    limit: int = 10,
    include_archived: bool = False,
    project: str | None = None,
    semantic_scores: Mapping[str, Mapping[str, float]] | None = None,
    salience: Mapping[str, int] | None = None,
    context_path: str | None = None,
    as_of: str | None = None,
    memory_type: str | None = None,
) -> list[dict[str, object]]:
    q = query.strip()
    if not q:
        return []
    if as_of:
        _parse_date_field(as_of, "as_of")
    project_name = normalize_project(project)
    candidates: list[tuple[int, int, str, str, tuple]] = []
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    records_by_name: dict[str, Mapping[str, object]] = {}
    record_list = list(records)
    word_weights = query_word_weights(record_list, q)
    # Substring-matched scripts cannot be prefiltered by word forms.
    query_vocabulary = frozenset() if _substring_script(q) else _query_vocabulary(q.lower())
    for record in record_list:
        records_by_name[str(record.get("name") or "")] = record
        if not memory_visible_for_project(record, project_name):
            continue
        if memory_type and str(record.get("memory_type") or "") != memory_type:
            continue
        if as_of:
            # Temporal recall: reconstruct what was active on that date from
            # lifecycle fields (capture, supersession/archive, expiry).
            if not memory_active_at(record, as_of):
                continue
        elif not include_archived and not is_active_memory(record):
            continue
        semantic_match = None
        if semantic_scores:
            semantic_match = semantic_scores.get(str(record.get("name") or ""))
        if (
            query_vocabulary
            and semantic_match is None
            and _record_word_set(record).isdisjoint(query_vocabulary)
        ):
            continue  # shares no word form with the query: its score is 0
        lexical_score = score_memory(record, q, word_weights)
        score = lexical_score + semantic_match_points(semantic_match)
        if score >= MEMORY_RECALL_MIN_SCORE:
            rank_score = memory_rank_score(record, score, project=project_name, salience=salience, as_of=as_of)
            applicability = memory_applicability(
                record, query=q, project=project_name, context_path=context_path
            )
            if applicability == "matched":
                rank_score += 4
            elif applicability == "out_of_context":
                # Conditional memory outside its context: still findable,
                # but demoted and labeled so agents do not apply it blindly.
                rank_score = max(1, rank_score - 10)
            recency = str(record.get("updated_at") or record.get("date_captured") or "")
            candidates.append((rank_score, score, recency, str(record.get("title")).lower(),
                               (record, lexical_score, semantic_match, applicability)))
    candidates.sort(key=lambda item: item[3])
    candidates.sort(key=lambda item: item[2], reverse=True)
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    # Only what can be returned is annotated: confidence, review issues and
    # the slim copy cost more than scoring, and a large store has thousands
    # of candidates for a common word. The contradiction check reads the
    # head, so the head is always annotated too.
    ranked = [
        _annotate_recall_hit(*detail, rank_score=rank_score, score=score, query=q, severity_rank=severity_rank)
        for rank_score, score, _recency, _title, detail in candidates[:max(limit, CONTRADICTION_RERANK_DEPTH)]
    ]
    if not as_of and not include_archived:
        ranked = _demote_contradicted(ranked, records_by_name)
    return ranked[:limit]


# Only the head of the ranking is checked: that is what agents read, and it
# keeps the pairwise check to at most a few lexical comparisons per query.
CONTRADICTION_RERANK_DEPTH = 5


def _memory_recency(record: Mapping[str, object]) -> str:
    return str(record.get("updated_at") or record.get("date_captured") or "")


def _demote_contradicted(
    ranked: list[dict[str, object]],
    records_by_name: Mapping[str, Mapping[str, object]],
) -> list[dict[str, object]]:
    """Keep the newer of two contradicting memories above the older one.

    Supersession archives an old claim, but contradictions still reach the
    store: a revision the conflict gate did not recognise, or one saved with
    allow_conflict. When two top results contradict each other, the older is
    labelled `contradicted_by` the newer and placed right after it, so an
    agent reading the packet meets the current claim first and is told the
    other one is disputed. Lexical only: no model load on the recall path.
    """
    head = ranked[:CONTRADICTION_RERANK_DEPTH]
    if len(head) < 2:
        return ranked
    for i in range(len(head)):
        for j in range(i + 1, len(head)):
            upper, lower = head[i], head[j]
            upper_record = records_by_name.get(str(upper.get("name") or ""))
            lower_record = records_by_name.get(str(lower.get("name") or ""))
            if upper_record is None or lower_record is None:
                continue
            if not _records_contradict(upper_record, lower_record):
                continue
            older, newer = (
                (upper, lower) if _memory_recency(upper_record) < _memory_recency(lower_record)
                else (lower, upper)
            )
            older["contradicted_by"] = str(newer.get("name") or "")
            if older is upper:
                head[i], head[j] = lower, upper
    return head + ranked[CONTRADICTION_RERANK_DEPTH:]


def _no_embedder(_texts: list[str]) -> list[list[float]]:
    return []


def _records_contradict(a: Mapping[str, object], b: Mapping[str, object]) -> bool:
    """Whether either memory, read as a new claim, conflicts with the other.

    Both directions: a revision usually names the value it replaced ("moved
    from 8080 to 8443"), so only the revision, read against the original,
    shows the contradiction.
    """
    for claim, other in ((a, b), (b, a)):
        if str(claim.get("memory_type") or "") not in MEMORY_CONFLICT_TYPES:
            continue
        if memory_conflict_candidates(
            [other],
            memory_claim_text(claim),
            str(claim.get("title") or ""),
            str(claim.get("memory_type") or "note"),
            str(claim.get("scope") or "user"),
            project=str(claim.get("project") or ""),
            embedder=_no_embedder,
        ):
            return True
    return False


def memory_applicability(
    record: Mapping[str, object],
    *,
    query: str = "",
    project: str | None = None,
    context_path: str | None = None,
) -> str:
    """Deterministically judge whether a memory applies in this context.

    Returns "unconditional" (no applies_when), "matched" (any condition
    matches: OR semantics), or "out_of_context". Conditions the current
    context cannot evaluate (a path: condition with no known path) simply
    do not match; they never raise.
    """
    try:
        conditions = parse_applies_when(record.get("applies_when"))
    except ValueError:
        # Fail closed: a malformed condition string is still a fence the
        # user wrote. Treating it as unconditional would silently apply the
        # memory everywhere — the exact mis-scoping applies_when prevents.
        # memory_review_issues flags the syntax error for repair.
        return "out_of_context"
    if not conditions:
        return "unconditional"
    query_tokens = stemmed_memory_tokens(significant_memory_tokens(query))
    for kind, argument in conditions:
        if kind == "project" and normalize_project(argument) and (
            normalize_project(argument) == normalize_project(project or "")
        ):
            return "matched"
        if kind == "path" and context_path:
            if fnmatch.fnmatch(str(context_path).lower(), argument.lower()):
                return "matched"
        if kind == "task" and query_tokens:
            condition_tokens = stemmed_memory_tokens(significant_memory_tokens(argument))
            if condition_tokens and condition_tokens <= query_tokens:
                return "matched"
    return "out_of_context"


ECHO_CONTAINMENT = 0.7


# Words agents use when restating stored memory back into a transcript
# ("Per your saved preference...", "Just confirming what we already know").
# They never count as content novelty when deciding echo vs update.
_ECHO_FRAMING_TOKENS = stemmed_memory_tokens({
    "per", "saved", "save", "preference", "prefer", "confirming", "confirm",
    "just", "know", "known", "already", "noted", "note", "again", "keep",
    "keeping", "following", "follow", "memory", "link", "says", "say",
    "session", "still", "remember", "reminder",
})


def is_existing_memory_echo(
    records: Iterable[Mapping[str, object]],
    text: str,
    threshold: float = ECHO_CONTAINMENT,
) -> bool:
    """True when `text` mostly restates an existing active memory.

    Duplicate detection uses symmetric overlap, which framing words dilute
    ("Per your saved preference, we decided ..."). Echo detection asks the
    asymmetric question instead: are most of an existing memory's significant
    tokens contained in the candidate text? That is the shape of an agent
    repeating stored memory back into the transcript.
    """
    candidate_tokens = stemmed_memory_tokens(significant_memory_tokens(text))
    if not candidate_tokens:
        return False
    candidate_negated = has_negation(text)
    for record in records:
        if not is_active_memory(record):
            continue
        # Compare against the memory's core claim (title + TLDR, and the
        # `## Memory` section), not the whole page: template sections would
        # dilute containment and let restatements through.
        views = [
            " ".join([str(record.get("title") or ""), str(record.get("tldr") or "")]),
            procedure_steps_excerpt(str(record.get("body") or ""), max_chars=600),
        ]
        # A candidate that flips the stored claim's polarity ("does not use
        # Ruff anymore" over "uses Ruff") is a revision, not a restatement —
        # containment would swallow the update and let the stale memory live
        # forever (found by the hygiene benchmark's revision track).
        if candidate_negated != has_negation(views[0]):
            continue
        for view in views:
            view_tokens = stemmed_memory_tokens(significant_memory_tokens(view))
            if len(view_tokens) < 4:
                continue
            containment = len(view_tokens & candidate_tokens) / len(view_tokens)
            if containment >= threshold:
                # Updates add content; echoes add framing. A candidate that
                # covers the stored claim AND brings several new content
                # tokens ("ships only from release/* branches after
                # sign-off") is a revision the conflict detector must see —
                # not a restatement to swallow (hygiene benchmark, revision
                # track: polarity can't separate these when the original
                # claim also carries a negation like "only").
                novel = candidate_tokens - view_tokens - _ECHO_FRAMING_TOKENS
                if len(novel) >= 3:
                    continue
                return True
            # Mirrored test: a partial restatement contains little of the
            # full claim, but nearly all of ITS OWN tokens live inside the
            # claim — it adds nothing new, so it is still an echo.
            if len(candidate_tokens) >= 4:
                reverse = len(view_tokens & candidate_tokens) / len(candidate_tokens)
                if reverse >= 0.8:
                    return True
    return False


ABSTENTION_CONFIDENCES = {"", "weak"}


def recall_abstention(results: list[dict[str, object]]) -> dict[str, object]:
    """An explicit don't-know signal for a recall result set.

    LongMemEval-style abstention: when someone asks about something the
    memory never contained, the correct behavior is to say so — not to let
    an agent dress a weak match up as an answer. Link already computes the
    evidence (confidence labels, match kinds); this makes the verdict
    first-class so every surface can pass it to the agent.

    recommended=True means: no memory here is strong enough to assert from.
    """
    if not results:
        return {
            "recommended": True,
            "reason": "no matching memories",
            "guidance": "Say the memory does not contain this rather than guessing.",
        }
    top = results[0]
    confidence = str(top.get("confidence") or "")
    if confidence in ABSTENTION_CONFIDENCES:
        return {
            "recommended": True,
            "reason": f"best match has {confidence or 'no'} confidence",
            "guidance": (
                "Treat matches as hints only; say the memory has nothing "
                "reliable on this rather than asserting from a weak match."
            ),
        }
    return {"recommended": False, "reason": f"best match confidence: {confidence}"}


def memory_duplicate_candidates(
    records: Iterable[Mapping[str, object]],
    text: str,
    title: str | None,
    memory_type: str,
    scope: str,
    project: str | None = None,
    limit: int = 3,
) -> list[dict[str, object]]:
    title_value = memory_title(text, title)
    # Empty fallback: a title that slugs to nothing (emoji-only, say) must not
    # read as "the same slug" as every other such memory.
    new_slug = slugify(title_value, fallback="")
    new_title = compact_memory_text(title_value)
    new_body = compact_memory_text(text)
    new_tokens = memory_tokens(f"{title_value} {text}")
    new_negated = has_negation(f"{title_value} {text}")
    project_name = normalize_project(project)
    candidates: list[tuple[int, dict[str, object]]] = []

    for record in records:
        if not is_active_memory(record):
            continue
        if scope == "project" and not memory_visible_for_project(record, project_name):
            continue
        reasons: list[str] = []
        score = 0
        record_title = compact_memory_text(str(record.get("title") or ""))
        claim_text = memory_claim_text(record)
        record_text = compact_memory_text(claim_text)
        record_tokens = memory_tokens(claim_text)

        if new_slug and str(record.get("name") or "") == new_slug:
            score = max(score, 100)
            reasons.append("same_slug")
        if new_title and record_title == new_title:
            score = max(score, 96)
            reasons.append("same_title")
        if len(new_body) >= 40 and new_body in record_text and not (
                NEGATION_TERMS & set(record_text.partition(new_body)[0].split()[-3:])):
            score = max(score, 94)
            reasons.append("same_memory_text")

        overlap = sorted(new_tokens & record_tokens)
        union = new_tokens | record_tokens
        overlap_ratio = (len(overlap) / len(union)) if union else 0.0
        same_kind = (
            str(record.get("memory_type") or "") == memory_type
            and str(record.get("scope") or "") == scope
        )
        # "Never use tabs here" shares every other word with "Always use tabs
        # here". That is the opposite rule, for the conflict check to report:
        # called a duplicate, a change of mind was dropped without a word.
        if same_kind and len(overlap) >= 5 and overlap_ratio >= 0.72 and new_negated == has_negation(claim_text):
            score = max(score, min(92, int(70 + overlap_ratio * 25)))
            reasons.append("high_token_overlap")

        if score < 85:
            continue
        candidate = slim_memory(record)
        candidate["duplicate_score"] = min(score, 100)
        candidate["duplicate_reasons"] = reasons
        candidate["matching_terms"] = overlap[:12]
        candidates.append((int(candidate["duplicate_score"]), candidate))

    candidates.sort(key=lambda item: (-item[0], str(item[1]["title"]).lower()))
    return [candidate for _, candidate in candidates[:limit]]


# Memory boilerplate: tokens that appear in most stored claims ("decision",
# "project", "prefers", ...) and would connect unrelated memories if they
# counted as evidence of a shared subject.
# Written as words and passed through the stemmer, so a stemmer change can
# never silently stop these from matching (dropping a final "e" once turned
# "anymore" into "anymor" and let it count as shared subject).
_CONFLICT_CUE_TOKENS = {
    stem_memory_token(word) for word in (
        "decision", "decided", "decide", "project", "team", "user", "prefer",
        "use", "agent", "memory", "through", "now", "anymore",
    )
}

# Semantic revision tier: lexically disjoint revisions ("SQLite with FTS"
# revised as "DuckDB files") share no subject tokens, so no token rule can
# see them. When the local embedding tier is installed, revision-cued text
# is also compared by meaning. Calibrated on the hygiene fixture with
# model2vec: true revisions score 0.60-0.82, unrelated pairs <= 0.18.
SEMANTIC_REVISION_THRESHOLD = 0.55
_conflict_embedder_cache: list[object] = []


def _default_conflict_embedder() -> Callable[[list[str]], list[list[float]]] | None:
    """Memoized local embedder for conflict checks; None when tier absent."""
    if _conflict_embedder_cache:
        cached = _conflict_embedder_cache[0]
        return cached if callable(cached) else None
    try:
        from .semantic import load_embedder
        embedder = load_embedder()
    except Exception:
        embedder = None
    _conflict_embedder_cache.append(embedder)
    return embedder


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0


# Versions, ports, sizes, counts: the values a claim can change while its
# subject stays the same. The tokenizer drops tokens shorter than three
# characters, so "3.11" -> "3.12" was invisible to every lexical rule.
_VALUE_RE = re.compile(r"(?<![\w.])v?(\d+(?:[.:]\d+)*)(?![\w])", re.IGNORECASE)


def claim_values(text: str) -> set[str]:
    return {match.group(1) for match in _VALUE_RE.finditer(text)}


# What a revision says has stopped being true: "does not prefer small
# standalone commits anymore", "no longer deploy on Fridays".
_NEGATED_OBJECT_RES = (
    re.compile(
        r"\b(?:does not|do not|don't|doesn't|did not|didn't|is not|isn't|are not|aren't|not)\s+"
        r"(?P<obj>[^.;:!?]+?)\s+(?:anymore|any more)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bno longer\s+(?P<obj>[^.;:!?]+)", re.IGNORECASE),
)


# A revision usually names what it replaced: "moved from 8080 to 8443",
# "Buildkite replaced Jenkins", "instead of 3", "took over from Priya",
# "on Wednesday, not Thursday". Those words are the old value.
_VALUE_WORD = r"[\w./:@+-]+"
# "from X to Y" names a replaced value only after a verb of change: "copy the
# database from staging to prod" moves data and replaces nothing.
_CHANGE_VERB = (
    r"(?:mov(?:e|ed|es|ing)|migrat(?:e|ed|es|ing)|switch(?:ed|es|ing)?|chang(?:e|ed|es|ing)|"
    r"upgrad(?:e|ed|es|ing)|downgrad(?:e|ed|es|ing)|rais(?:e|ed|es|ing)|lower(?:ed|s|ing)?|"
    r"increas(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|bump(?:ed|s|ing)?|go|goes|going|gone|went|shift(?:ed|s|ing)?|"
    r"convert(?:ed|s|ing)?|ported|transition(?:ed|s|ing)?|updat(?:e|ed|es|ing)|reduc(?:e|ed|es|ing)|cut)"
)
_TRANSITION_OLD_RES = (
    re.compile(
        rf"\b{_CHANGE_VERB}\b[^.;]*?\bfrom\s+(?:the\s+)?(?:port\s+|node\s+|version\s+)?({_VALUE_WORD})\s+to\b",
        re.IGNORECASE,
    ),
    re.compile(rf"\b{_VALUE_WORD}\s+(?:replaced|replaces|supersedes)\s+({_VALUE_WORD})", re.IGNORECASE),
    re.compile(rf"\binstead of\s+({_VALUE_WORD})", re.IGNORECASE),
    re.compile(rf"\b(?:took over|switched|moved|migrated)\b[^.;]*?\bfrom\s+({_VALUE_WORD})\s*[.;,]?\s*$", re.IGNORECASE),
    re.compile(rf",\s*not\s+({_VALUE_WORD})\s*[.;]?\s*$", re.IGNORECASE),
)


# Words that say how a thing runs, not which thing it is: "The API runs on
# Node 18" and "API servers now use Node 20" are one subject.
_GENERIC_SUBJECT_STEMS = frozenset(stem_memory_token(word) for word in (
    "run", "runs", "running", "use", "uses", "using", "used", "now", "currently", "still",
    "server", "servers", "service", "services", "host", "hosted", "hosts", "live", "lives",
    "power", "powered", "powers", "serve", "serves", "sit", "sits", "stay", "stays", "set", "pinned",
))


def _subject_words_only(tokens: set[str], other: set[str]) -> set[str]:
    """Words naming a subject in `tokens` but not `other` (values, cues and generic verbs aside)."""
    return {
        token for token in tokens - other
        if not _VALUE_RE.fullmatch(token)
        and stem_memory_token(token) not in _CONFLICT_CUE_TOKENS
        and stem_memory_token(token) not in _GENERIC_SUBJECT_STEMS
    }


def transition_old_values(text: str) -> set[str]:
    """Values a revision says it replaced, lowercased."""
    olds: set[str] = set()
    for pattern in _TRANSITION_OLD_RES:
        for match in pattern.finditer(text.strip()):
            word = match.group(1).strip(".,;:").lower()
            if word:
                olds.add(word)
    return olds


def negated_claim_tokens(text: str) -> set[str]:
    """Stemmed content words of what the text says is no longer true."""
    words: set[str] = set()
    text = text.replace("\u2019", "'")
    for pattern in _NEGATED_OBJECT_RES:
        for match in pattern.finditer(text):
            words |= stemmed_memory_tokens(significant_memory_tokens(match.group("obj")))
    return words - _CONFLICT_CUE_TOKENS


def memory_conflict_candidates(
    records: Iterable[Mapping[str, object]],
    text: str,
    title: str | None,
    memory_type: str,
    scope: str,
    project: str | None = None,
    limit: int = 3,
    exclude_names: Iterable[str] | None = None,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
) -> list[dict[str, object]]:
    """Find active memories that may contradict the proposed memory.

    `embedder` overrides the lazily-loaded semantic tier (tests inject a
    deterministic stub); when the tier is absent, detection is purely
    lexical and fully deterministic.
    """
    if memory_type not in MEMORY_CONFLICT_TYPES:
        return []

    title_value = memory_title(text, title)
    new_text = f"{title_value} {text}"
    new_all_tokens = memory_tokens(new_text)
    new_tokens = significant_memory_tokens(new_text)
    new_negated = has_negation(new_text)
    new_groups = _extract_option_groups(new_text)
    new_pairs = _extract_preference_pairs(new_text)
    replaced_values = transition_old_values(text)
    # The value a revision states now: "from 8080 to 8443" is about 8443.
    new_values = claim_values(new_text) - replaced_values
    negated_object = negated_claim_tokens(text)
    project_name = normalize_project(project)
    excluded = {name for name in (exclude_names or []) if name}
    candidates: list[tuple[int, dict[str, object]]] = []
    semantic_pool: list[tuple[Mapping[str, object], str, list[str]]] = []

    for record in records:
        name = str(record.get("name") or "")
        if name in excluded or not is_active_memory(record):
            continue
        if scope == "project" and not memory_visible_for_project(record, project_name):
            continue
        record_type = str(record.get("memory_type") or "")
        record_scope = str(record.get("scope") or "")
        # Preferences and decisions cross-match: "we decided X" is often
        # revised as "we don't do X anymore" (a preference-shaped sentence),
        # and a type boundary here would let the contradiction coexist. The
        # same classification jitter moves scope (preference->user,
        # decision->project), so the cross-pair skips the scope gate too.
        type_cross = {record_type, memory_type} == {"preference", "decision"}
        if record_type != memory_type and not type_cross:
            continue
        if scope != record_scope and "global" not in {scope, record_scope} and not type_cross:
            continue

        record_text = memory_claim_text(record)
        record_all_tokens = memory_tokens(record_text)
        record_tokens = significant_memory_tokens(record_text)
        overlap = sorted(new_tokens & record_tokens)
        union = new_tokens | record_tokens
        overlap_ratio = (len(overlap) / len(union)) if union else 0.0
        reasons: list[str] = []
        score = 0

        if new_negated != has_negation(record_text):
            # The negation word is the difference under test, not shared
            # subject; counting it kept short claims ("Never use Ruff" vs
            # "Use Ruff for linting") below the overlap threshold.
            new_subject = new_tokens - NEGATION_TERMS
            record_subject = record_tokens - NEGATION_TERMS
            subject_overlap = new_subject & record_subject
            subject_union = new_subject | record_subject
            subject_ratio = len(subject_overlap) / len(subject_union) if subject_union else 0.0
            if subject_overlap and subject_ratio >= 0.45:
                score = max(score, 92)
                reasons.append("opposite_negation")

        # Same subject, different value: "We deploy with Python 3.11" and
        # "We deploy with Python 3.12", "API listens on 8080" and "on 9090".
        # The subject must match closely (every rule above ignores numbers),
        # and the values must be disjoint, so "Node 20 for the api" never
        # meets "Node 18 for the worker".
        # Transition shape: the new text names what it replaced, and this
        # memory states exactly that on the same subject. "Staging moved
        # from port 8080 to 8443" revises "The staging server listens on
        # port 8080"; "Buildkite replaced Jenkins for CI" revises "Our CI
        # runs on Jenkins".
        if replaced_values:
            record_words = memory_tokens(record_text) | {value.lower() for value in claim_values(record_text)}
            record_lower = record_text.lower()
            stated_old = {
                value for value in replaced_values
                if value in record_words or re.search(rf"(?<![\w.]){re.escape(value)}(?![\w])", record_lower)
            }
            if stated_old:
                subject = [
                    token for token in overlap
                    if stem_memory_token(token) not in _CONFLICT_CUE_TOKENS and token not in replaced_values
                ]
                if subject:
                    score = max(score, 90)
                    reasons.append("replaces_stated_value")

        record_values = claim_values(record_text)
        if new_values and record_values and not (new_values & record_values):
            subject = [token for token in overlap if stem_memory_token(token) not in _CONFLICT_CUE_TOKENS]
            # Two claims about different things can share half their words
            # ("Node 20 runs the api" / "Node 18 runs the worker"). When each
            # names something the other does not, they are two subjects with
            # two values, not one subject that changed value.
            new_only = _subject_words_only(new_tokens, record_tokens)
            record_only = _subject_words_only(record_tokens, new_tokens)
            if len(subject) >= 2 and overlap_ratio >= 0.5 and not (new_only and record_only):
                score = max(score, 89)
                reasons.append("changed_value")

        # Revision shape: the new text carries a negation or revision cue
        # ("... does not X anymore; we now Y") and covers most of the
        # record's head claim (title + TLDR). Symmetric ratio misses this —
        # revisions legitimately add replacement content — and negation-XOR
        # misses it when the original claim also contains a negation.
        revision_cue = new_negated or bool(
            re.search(r"\b(?:anymore|no longer|instead of|replace[sd]?|settled on)\b", new_text, re.IGNORECASE)
        )
        # Negated-object shape: the revision names what stopped being true,
        # and that phrase is most of the way inside this memory's head. A
        # long original head ("prefers small, focused commits and pull
        # requests whose description ...") kept head coverage too low for
        # the rule below, though the revision negates its core.
        if negated_object and len(negated_object) >= 2:
            head_words = stemmed_memory_tokens(significant_memory_tokens(
                " ".join([str(record.get("title") or ""), str(record.get("tldr") or "")])
            ))
            hit = negated_object & head_words
            # A memory that already says the same thing stopped being true
            # agrees with the text; that is a restatement, not a conflict.
            already_negated = negated_claim_tokens(
                " ".join([str(record.get("title") or ""), str(record.get("tldr") or "")])
            )
            restates = len(negated_object & already_negated) >= max(2, int(0.6 * len(negated_object)))
            if not restates and len(hit) >= 2 and len(hit) / len(negated_object) >= 0.6:
                score = max(score, 90)
                reasons.append("negates_existing_claim")

        if revision_cue:
            head_tokens = stemmed_memory_tokens(significant_memory_tokens(
                " ".join([str(record.get("title") or ""), str(record.get("tldr") or "")])
            )) - _CONFLICT_CUE_TOKENS
            new_stemmed = stemmed_memory_tokens(new_tokens) - _CONFLICT_CUE_TOKENS
            head_overlap = head_tokens & new_stemmed
            coverage = len(head_overlap) / len(head_tokens) if head_tokens else 0.0
            # Two shapes: a short head mostly covered (>= 0.5), or a detailed
            # head where the revision hits >= 3 subject tokens at >= 0.4 —
            # originals often carry specifics ("fixtures", "parametrize",
            # "before noon") the revision legitimately drops.
            if len(head_tokens) >= 3 and (
                (len(head_overlap) >= 2 and coverage >= 0.5)
                or (len(head_overlap) >= 3 and coverage >= 0.4)
            ):
                score = max(score, 90)
                reasons.append("revises_existing_claim")

        record_groups = _extract_option_groups(record_text)
        for group, new_options in new_groups.items():
            record_options = record_groups.get(group)
            if not record_options:
                continue
            if new_options == record_options:
                continue
            # Ambiguous memories that mention multiple options without a clear
            # preference are left for review instead of automatic conflict.
            if len(new_options) > 1 or len(record_options) > 1:
                continue
            context = CONFLICT_GROUP_CONTEXT.get(group, set())
            context_matches = (
                not context
                or (
                    bool(new_all_tokens & context)
                    and bool(record_all_tokens & context)
                )
            )
            # Boilerplate overlap ("decided", "decision") is not evidence of
            # a shared subject — it once connected "API listens on port 8080
            # in local development" to a squash-merge rule via the branch
            # word "development" (found by the hygiene benchmark).
            meaningful_overlap = [
                token for token in overlap
                if stem_memory_token(token) not in _CONFLICT_CUE_TOKENS
            ]
            # Both texts must be about the group's subject. Option words are
            # ordinary English ("release notes", "local development"), and
            # two shared words alone once archived a Docker Compose memory
            # because a rollback note mentioned a "release".
            if context_matches and (not context or meaningful_overlap):
                score = max(score, 88)
                reasons.append(f"different_{group}")

        record_pairs = _extract_preference_pairs(record_text)
        for new_preferred, new_rejected in new_pairs:
            for record_preferred, record_rejected in record_pairs:
                if (new_preferred & record_rejected) and (new_rejected & record_preferred):
                    score = max(score, 97)
                    reasons.append("reversed_preference")

        if score < 85:
            # Semantic tier: a revision-cued claim with no lexical link may
            # still revise this record by meaning ("SQLite with FTS" ->
            # "DuckDB files"). Compared in one batch after the loop.
            if revision_cue:
                # Claim vs claim: titles are short editorial labels that
                # dilute meaning-similarity, so they stay out of the vectors.
                record_claim = str(record.get("tldr") or "") or record_text
                semantic_pool.append((record, record_claim, overlap))
            continue
        candidate = slim_memory(record)
        candidate["conflict_score"] = min(score, 100)
        candidate["conflict_reasons"] = sorted(set(reasons))
        candidate["matching_terms"] = overlap[:12]
        candidates.append((int(candidate["conflict_score"]), candidate))

    if semantic_pool:
        active_embedder = embedder if embedder is not None else _default_conflict_embedder()
        if active_embedder is not None:
            try:
                vectors = active_embedder([text] + [claim for _, claim, _ in semantic_pool])
            except Exception:
                vectors = []
            if len(vectors) == len(semantic_pool) + 1:
                new_vector = vectors[0]
                for (record, _, overlap), vector in zip(semantic_pool, vectors[1:]):
                    if _cosine_similarity(new_vector, vector) < SEMANTIC_REVISION_THRESHOLD:
                        continue
                    candidate = slim_memory(record)
                    candidate["conflict_score"] = 86
                    candidate["conflict_reasons"] = ["semantic_revision"]
                    candidate["matching_terms"] = overlap[:12]
                    candidates.append((86, candidate))

    candidates.sort(key=lambda item: (-item[0], str(item[1]["title"]).lower()))
    return [candidate for _, candidate in candidates[:limit]]


MERGE_TOKEN_JACCARD_THRESHOLD = 0.45
MERGE_MIN_SHARED_TOKENS = 4
MERGE_SEMANTIC_THRESHOLD = 0.70  # stricter than revisions: merging asserts sameness


def memory_merge_candidates(
    records: Iterable[Mapping[str, object]],
    *,
    limit: int = 10,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
) -> list[dict[str, object]]:
    """Pairs of active memories that likely say the same thing.

    Write-time duplicate refusal blocks strong duplicates at creation, but
    accepted memories drift into overlap over months ("short PR
    descriptions" saved twice with different wording a quarter apart).
    Suggestions only — merging is always the human's call:

    - same memory_type and scope only (cross-type overlap is the conflict
      detector's business, not a merge)
    - opposite polarity is excluded (that is a contradiction, not a merge)
    - pairs already linked by supersede lineage are excluded
    - survivor = the reviewed one, else the more recently captured one
    """
    active = [
        record for record in records
        if is_active_memory(record) and str(record.get("name") or "")
    ]
    token_sets = {
        str(record.get("name")): stemmed_memory_tokens(
            significant_memory_tokens(memory_claim_text(record))
        )
        for record in active
    }
    lineage: set[tuple[str, str]] = set()
    for record in active:
        name = str(record.get("name"))
        for key in ("supersedes", "superseded_by"):
            other = str(record.get(key) or "").strip()
            if other:
                lineage.add((name, other))
                lineage.add((other, name))

    pairs: list[tuple[float, Mapping[str, object], Mapping[str, object], str]] = []
    semantic_pool: list[tuple[Mapping[str, object], Mapping[str, object]]] = []
    for i, first in enumerate(active):
        for second in active[i + 1:]:
            if str(first.get("memory_type")) != str(second.get("memory_type")):
                continue
            if str(first.get("scope")) != str(second.get("scope")):
                continue
            name_a, name_b = str(first.get("name")), str(second.get("name"))
            if (name_a, name_b) in lineage:
                continue
            claim_a = str(first.get("tldr") or "") or memory_claim_text(first)
            claim_b = str(second.get("tldr") or "") or memory_claim_text(second)
            if has_negation(claim_a) != has_negation(claim_b):
                continue
            tokens_a, tokens_b = token_sets[name_a], token_sets[name_b]
            shared = tokens_a & tokens_b
            union = tokens_a | tokens_b
            jaccard = len(shared) / len(union) if union else 0.0
            if len(shared) >= MERGE_MIN_SHARED_TOKENS and jaccard >= MERGE_TOKEN_JACCARD_THRESHOLD:
                pairs.append((jaccard, first, second, "token_overlap"))
            elif union:
                semantic_pool.append((first, second))

    if semantic_pool:
        active_embedder = embedder if embedder is not None else _default_conflict_embedder()
        if active_embedder is not None:
            texts: list[str] = []
            for first, second in semantic_pool:
                texts.append(str(first.get("tldr") or "") or memory_claim_text(first))
                texts.append(str(second.get("tldr") or "") or memory_claim_text(second))
            try:
                vectors = active_embedder(texts)
            except Exception:
                vectors = []
            if len(vectors) == len(texts):
                for index, (first, second) in enumerate(semantic_pool):
                    similarity = _cosine_similarity(vectors[2 * index], vectors[2 * index + 1])
                    if similarity >= MERGE_SEMANTIC_THRESHOLD:
                        pairs.append((similarity, first, second, "semantic"))

    def _reviewed(record: Mapping[str, object]) -> bool:
        return str(record.get("review_status") or "") == "reviewed"

    candidates: list[dict[str, object]] = []
    for similarity, first, second, reason in sorted(pairs, key=lambda item: -item[0]):
        survivor, absorbed = first, second
        if _reviewed(second) and not _reviewed(first):
            survivor, absorbed = second, first
        elif _reviewed(first) == _reviewed(second):
            if str(second.get("date_captured") or "") > str(first.get("date_captured") or ""):
                survivor, absorbed = second, first
        candidates.append({
            "survivor": str(survivor.get("name")),
            "survivor_title": str(survivor.get("title") or ""),
            "absorbed": str(absorbed.get("name")),
            "absorbed_title": str(absorbed.get("title") or ""),
            "absorbed_claim": str(absorbed.get("tldr") or "")[:240],
            "similarity": round(similarity, 3),
            "reason": reason,
        })
    return candidates[:max(1, min(limit, 25))]


# A turn this long is a brief written for one task, or something pasted: of
# one developer's 3,685 turns, those under 300 characters were typed and nearly
# all over 400 were structured text.
BRIEF_TURN_CHARS = 400


def brief_segments(text: str) -> set[str]:
    """Sentences that appear only in long user turns of a session transcript.

    Text without `User:` turns (a note, an imported file) has none.
    """
    turns = re.split(r"(?m)^User: ", text)[1:]
    long_turns = [turn for turn in turns if len(turn.strip()) > BRIEF_TURN_CHARS]
    short_turns = [turn for turn in turns if len(turn.strip()) <= BRIEF_TURN_CHARS]
    return (
        {segment for turn in long_turns for segment in memory_proposal_segments(turn)}
        - {segment for turn in short_turns for segment in memory_proposal_segments(turn)}
    )


def memory_proposal_segments(text: str) -> list[str]:
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    segments: list[str] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line).strip()
        line = re.sub(r"^(?:user|human|me|assistant|codex|agent)\s*:\s*", "", line, flags=re.IGNORECASE)
        if not line:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            sentence = sentence.strip()
            if 18 <= len(sentence) <= 500:
                segments.append(sentence)
    return segments


_LEFTOVER_FIRST_PERSON_RE = re.compile(r"\b(?:I|I'm|I've|I'd|I'll|my|me|mine|myself|we|we're|we've|our|ours|us)\b")


def normalize_proposed_memory(text: str, memory_type: str) -> str:
    value = text.strip()
    value = re.sub(r"^please remember(?: that)?\s+", "", value, flags=re.IGNORECASE)
    # Durability lead-ins earn the proposal but are noise in the stored
    # claim: "From now on I only push to develop" should live (and title)
    # as "I only push to develop".
    value = re.sub(r"^(?:from now on|going forward|starting now|starting today)[,\s]+", "", value, flags=re.IGNORECASE)
    if value and value[0].islower():
        value = value[0].upper() + value[1:]
    replacements = [
        (r"^i prefer\b", "User prefers"),
        (r"^i like\b", "User likes"),
        (r"^i want\b", "User wants"),
        (r"^i need\b", "User needs"),
        (r"^i do not want\b", "User does not want"),
        (r"^i don't want\b", "User does not want"),
        (r"^i am\b", "User is"),
        (r"^i work\b", "User works"),
        (r"^my\b", "User's"),
        (r"^we decided\b", "Project decided"),
        (r"^we agreed\b", "Project agreed"),
        (r"^we chose\b", "Project chose"),
        (r"^we settled\b", "Project settled"),
    ]
    own_words = value
    for pattern, replacement in replacements:
        value = re.sub(pattern, replacement, value, count=1, flags=re.IGNORECASE)
    if value != own_words and _LEFTOVER_FIRST_PERSON_RE.search(value):
        # Only the opening was reworded: "User's name is Sam and I work at
        # Acme" speaks as two people. The person's own sentence is clearer.
        value = own_words
    if memory_type == "decision" and value.lower().startswith("decision:"):
        value = value.split(":", 1)[1].strip()
        value = "Project decided " + value[0].lower() + value[1:] if value else "Project decision"
    if value and value[-1] not in ".!?":
        value += "."
    return value


def proposal_title(memory: str, memory_type: str) -> str:
    title = memory.strip().rstrip(".")
    title = re.sub(r"^(?:User|Project|Team)\s+", "", title, flags=re.IGNORECASE)
    title = re.sub(r"^prefers\b", "Prefer", title, flags=re.IGNORECASE)
    title = re.sub(r"^wants\b", "Want", title, flags=re.IGNORECASE)
    title = re.sub(r"^needs\b", "Need", title, flags=re.IGNORECASE)
    title = re.sub(r"^decided(?: to)?\b", "Decision:", title, flags=re.IGNORECASE)
    title = re.sub(r"^agreed(?: to)?\b", "Decision:", title, flags=re.IGNORECASE)
    title = re.sub(r"^chose\b", "Decision:", title, flags=re.IGNORECASE)
    if memory_type == "project" and not title.lower().startswith("project"):
        title = f"Project {title[0].lower()}{title[1:]}" if title else "Project memory"
    if len(title) <= 70:
        return title or "Memory proposal"
    return title[:67].rstrip() + "..."


def _shell_words(*parts: object) -> str:
    words = [str(part) for part in parts if str(part) != ""]
    if not words:
        return ""
    if len(words) >= 2 and words[0].startswith("python") and words[1] == "link.py":
        return display_command(["link", *words[2:]])
    return display_command(words)


def memory_proposal_action(proposal: Mapping[str, object], *, command_target: str | Path = ".") -> dict[str, object]:
    """Return the safest next action for a memory proposal."""
    memory = str(proposal.get("memory") or "")
    title = str(proposal.get("title") or proposal_title(memory, str(proposal.get("memory_type") or "note")))
    memory_type = str(proposal.get("memory_type") or "note")
    scope = str(proposal.get("scope") or "user")
    visibility = str(proposal.get("visibility") or default_memory_visibility(scope))
    source = str(proposal.get("source") or "proposal")
    project = str(proposal.get("project") or "")
    duplicate_candidates = proposal.get("duplicate_candidates")
    conflict_candidates = proposal.get("conflict_candidates")
    duplicate_list = duplicate_candidates if isinstance(duplicate_candidates, list) else []
    conflict_list = conflict_candidates if isinstance(conflict_candidates, list) else []

    if duplicate_list:
        first = duplicate_list[0] if isinstance(duplicate_list[0], Mapping) else {}
        identifier = str(first.get("name") or first.get("title") or "")
        command_parts: list[object] = [
            "python3",
            "link.py",
            "update-memory",
            identifier,
            memory,
            command_target,
            "--source",
            source,
        ]
        if project:
            command_parts.extend(["--project", project])
        command = _shell_words(*command_parts)
        args: dict[str, object] = {"identifier": identifier, "memory": memory, "source": source}
        if project:
            args["project"] = project
        action = _memory_action(
            kind="update",
            label="Update existing memory",
            description="A strong duplicate exists; update it instead of creating another memory.",
            command=command,
            tool="update_memory",
            arguments=args,
            priority="high",
        )
        action["prompt"] = f'Approve by asking: update memory {identifier} with "{memory}"'
        return action

    if conflict_list:
        first = conflict_list[0] if isinstance(conflict_list[0], Mapping) else {}
        identifier = str(first.get("name") or first.get("title") or "")
        action = _memory_action(
            kind="review_conflict",
            label="Review conflict",
            description="A likely conflicting memory exists; inspect it before saving or archiving anything.",
            command=_shell_words("python3", "link.py", "explain-memory", identifier, command_target),
            tool="explain_memory",
            arguments={"identifier": identifier},
            priority="high",
        )
        action["prompt"] = f"Review possible conflict with {identifier} before saving this proposal."
        return action

    command_parts = [
        "python3",
        "link.py",
        "remember",
        memory,
        command_target,
        "--title",
        title,
        "--type",
        memory_type,
        "--scope",
        scope,
        "--visibility",
        visibility,
        "--source",
        source,
    ]
    args = {
        "memory": memory,
        "title": title,
        "memory_type": memory_type,
        "scope": scope,
        "visibility": visibility,
        "source": source,
    }
    if project:
        command_parts.extend(["--project", project])
        args["project"] = project
    # Retrieval context rides the structured paths (MCP tool arguments,
    # accept-capture) but stays out of the paste-ready shell command —
    # a 600-char quoted blob would make the command unusable.
    proposal_context = str(proposal.get("context") or "").strip()
    if proposal_context:
        args["context"] = proposal_context
    action = _memory_action(
        kind="remember",
        label="Remember",
        description="Create a new durable memory after the user approves this proposal.",
        command=_shell_words(*command_parts),
        tool="remember_memory",
        arguments=args,
        priority="high",
    )
    action["prompt"] = f"Approve by asking: remember that {memory}"
    return action


_PREAMBLE_INTERJECTIONS = re.compile(
    r"^(?:hey|hi|hello|ok|okay|oh|so|well|also|btw|alright|great|thanks|thank you|yeah|actually|anyway)"
    r"[,!.:\s]+",
    re.IGNORECASE,
)


def _preamble_trim_candidates(text: str) -> list[str]:
    """Trim variants of a segment, most-trimmed first.

    Conversational lead-ins ("hey, before we start — ...") should not become
    part of a durable memory. A trimmed variant is only used when it still
    classifies on its own; otherwise the full text wins.
    """
    stripped = text.strip()
    plain = stripped
    for _ in range(3):
        trimmed = _PREAMBLE_INTERJECTIONS.sub("", plain, count=1).strip()
        if trimmed == plain or not trimmed:
            break
        plain = trimmed
    candidates: list[str] = []
    for dash in ("—", "–"):
        head, sep, tail = plain.partition(dash)
        if sep and tail.strip() and len(head.strip()) <= 60:
            candidates.append(tail.strip())
            break
    if plain != stripped:
        candidates.append(plain)
    candidates.append(stripped)
    return candidates


# Bare absolutes ("always", "never", "do not") only signal a preference when
# the sentence is anchored to the user's own voice. Without the anchor they
# match hearsay the user merely pasted — quiz questions, quoted advice, another
# AI's prose ("People on Reddit emphasize... never accept...") — and the
# pipeline attributes someone else's words to the user (found in dogfooding).
_BARE_ABSOLUTE_CUE = r"\b(?:please\s+)?(?:always|never|avoid|do not|don't)\b"
# "please" counts as voice: a bare "Please always ask before deleting" is the
# user addressing the agent directly, not quoted third-party advice.
_FIRST_PERSON_RE = re.compile(r"\b(?:i|we|my|our|me|us|user|human|please)\b")
# Imperative-initial absolutes ("Never push to main directly") are commands
# addressed to the agent; pasted hearsay puts a third-party subject before
# the absolute ("reviewers never accept...", "teams always benefit...").
_IMPERATIVE_ABSOLUTE_RE = re.compile(
    r"^(?:no,?\s+)?(?:please\s+)?(?:always|never|avoid|do not|don't)\b|;\s*(?:please\s+)?(?:always|never)\b")


# Measured on real developer sessions: 58 proposals from 12 transcripts, 3
# worth keeping. The junk fell into a handful of shapes, each rejected here
# before a segment can classify as memory.
_REQUEST_TO_AGENT_RE = re.compile(r"\b(?:want|wants|need|needs|would like)\s+(?:you|u|ya)\s+to\b")
# "I want to know / see / win ..." is an intention for this conversation.
_INTENTION_RE = re.compile(
    r"\b(?:i|we|user)\s+(?:want|wants|need|needs)\s+to\s+"
    r"(?:know|see|win|try|check|understand|learn|confirm|be|have|get|make sure|figure|find|look)\b"
)
_THROWAWAY_RE = re.compile(r"\b(?:lol|lmao|haha+|jk|rofl)\b|^(?:what if|let'?s say|lets say|suppose|imagine)\b|\bwhat if\b")
# Link's own brief lines ("Deploy day (decision · user)") pasted back into a
# session: an echo of stored memory, not something new.
_LINK_LISTING_RE = re.compile(
    r"·\s*(?:user|project|global)\)|\((?:prefe|decis|proje|proced|fact|note)\w*\s*·"
    r"|\((?:prefe|decis|proje|proced)\w*\.?\s*$"
)
# Instructions about the work at hand rather than a standing rule: an
# imperative "do not" that points at this task's things.
_TASK_IMPERATIVE_RE = re.compile(r"^(?:no,?\s+)?(?:please\s+)?(?:do not|don't|dont|avoid)\b")
_TASK_DEIXIS_RE = re.compile(
    r"\b(?:this|these|that|those|here|now|yet|current|currently|anything|any|it|our|us|we|"
    r"earlier|above|below|merely|simply|just|prematurely|the project|the repo|the files?)\b"
)
_DURABILITY_RE = re.compile(
    r"\b(?:from now on|going forward|in (?:the )?future|every time|whenever|as a rule|in general|"
    r"by default|ever again|ever)\b"
)
# Someone else's habit, not the user's rule: "she never knows", "they always".
# "it" is left out: "it should never happen on Fridays" is the user's rule.
_THIRD_PARTY_ABSOLUTE_RE = re.compile(r"\b(?:she|he|they)\s+(?:\w+\s+)?(?:never|always)\b")
# "always stays", "never being included": describing how something behaves,
# not a rule about what to do. A sentence that opens with always/never is an
# imperative ("Always show the full diff", "Never show emoji") and is exempt.
_STATIVE_ABSOLUTE_RE = re.compile(
    r"\b(?:never|always)\s+(?:stay|stays|remain|remains|is|are|was|were|be|being|been|seem|seems|"
    r"know|knows|happen|happens|get|gets|show|shows|work|works)\b"
)
# "I want a ...", "user wants the ...", "we do not want another ...": a
# deliverable for this conversation. Standing wants are phrased about a
# practice ("I want tests for every change"), not an article-led object.
_TASK_GOAL_RE = re.compile(
    r"\b(?:i|we|user)\s+(?:do not |don't |dont )?(?:want|wants)\s+"
    r"(?:a|an|the|all|everything|it|this|that|these|like|something|some|more|another|to)\b"
)
_TIME_BOUND_RE = re.compile(r"\b(?:today|tomorrow|tonight|yesterday|right now|at the moment)\b")
# Cut off mid-thought: the transcript window or the person stopped here.
_CUT_OFF_RE = re.compile(r"(?:\u2026|\.\.\.)[.\s]*$")
# A shell prompt, a Link command, or a field of Link's own output.
_TERMINAL_RE = re.compile(
    r"^\S+@\S+.*[%$#]\s|^[%$]\s|\b(?:lnk\w*|link\.py)\s+[a-z-]+\s+[\"'\u201c]|\s--[a-z][a-z-]+\b.*\s--[a-z]"
    r"|^(?:title|path|saved|created|tldr|scope|type)\s*:\s|\"\"\"|\\\\n",
    re.IGNORECASE,
)
# What someone wants or needs is a request unless it says how often: "I need a
# jacket", "I want finished copy", against "I want a test for every bug".
_WANT_RE = re.compile(r"\b(?:i|we|user|human)\s+(?:really |just |also |still |do not |don'?t |does not )*(?:want|need)s?\b")
_REPEATED_RE = re.compile(r"\b(?:every|each)\s+\w+")
# Liking the thing on the screen, or an idea, is a reaction to it.
_REACTION_RE = re.compile(
    r"\b(?:i|we|user)\s+(?:really |also )?likes?\s+(?:the|teh|this|that|these|those|it|how|what|your|last|all)\b")
# A question typed without its mark, and an order to go and look.
_ASKING_RE = re.compile(
    r"^(?:(?:should|shall|can|could|would|will|did|do|does|is|are|was|were|have|has)\s+(?:i|we|you|it|this|that|the|they|u)\b"
    r"|(?:figure out|find out|check|look|see|explain|tell me|show me)\s+(?:why|how|what|if|whether|where|when)\b"
    r"|(?:why|how|what|where|when did|who|which)\b)"
)
_RECALLING_RE = re.compile(r"\b(?:i|we) thought\b|^wait\b|\bdon'?t worry\b")
# "always", "never" and "every time" appear as often in complaints and results
# ("it says no every time") as in rules. A rule tells someone what to do: it
# opens with a verb, says should or must, or speaks as "I" or "we".
_CUE_RE = re.compile(r"\b(?:always|never|every time|as a rule|by default)\b")
_MODAL_RE = re.compile(
    r"\b(?:should|must|shall|needs? to|ha(?:ve|s) to|make sure|no need to)\b"
    r"|\b(?:i|we|user|agents?|project|team)\s+(?:\w+\s+){0,2}?(?:always|never|only|prefers?|wants?|likes?)\b"
    r"|\b(?:always|never),?\s+(?:i|we)\b"
)
_LEADING_CLAUSE_RE = re.compile(
    r"^(?:(?:and|but|also|then|no|yes|ok|please|as a rule|by default|from now on|going forward)\b[,\s]*)+"
    r"|^(?:every time|whenever|when|if|in|on|for|before|after)\b[^,]{2,80},\s*"
)
_NOT_A_VERB_RE = re.compile(
    r"^(?:it|its|it's|this|that|these|those|the|a|an|they|he|she|you|there|here|what|which|who|on|in|at|for|from|with|of|"
    r"because|since|so|not|just|all|some|most|my|our|your|their|\w+ing|\w+ed)\b"
)


def _past_leading_clauses(lower: str) -> str:
    """"for python, always use type hints" -> "always use type hints"."""
    text = lower
    for _ in range(3):
        trimmed = _LEADING_CLAUSE_RE.sub("", text, count=1)
        if trimmed == text:
            break
        text = trimmed
    return text


def tells_what_to_do(lower: str) -> bool:
    """Whether a sentence directs, rather than reports. Expects lower case."""
    if _MODAL_RE.search(lower):
        return True
    # "Releases ship from main; never deploy from a feature branch."
    if re.search(r"[;:,\u2014]\s*(?:and |so )?(?:please )?(?:always|never)\s+\w", lower):
        return True
    text = _past_leading_clauses(lower)
    if re.match(r"(?:always|never|avoid|do not|don't|dont)\b", text):
        return True
    words = text.split()
    if len(words) < 2 or _NOT_A_VERB_RE.match(text):
        return False
    # An imperative puts its object next ("use the small model"); a subject
    # puts its verb there ("deploys run", "search is slow").
    return not re.match(r"(?:is|are|was|were|has|have|had|does|do|did|will|would|can|could|\w+ed)\b", words[1])


# "I don't know / have / care ...": a state of mind or of the work, not a rule.
_STATE_RE = re.compile(
    r"\b(?:i|we|user)\s+(?:still |really |also )?(?:do not|don'?t|does not|doesn'?t|did not|didn'?t)\s+(?:even |really )?"
    r"(?:know|have|see|understand|remember|recall|care|mind|believe|think|agree|get|find|need)\b"
)
# "I can always cut it later" is an option, not a habit.
_OPTION_RE = re.compile(r"\b(?:can|could)\s+always\b|\b(?:i|we|you)\s+(?:can|could)\b[^.;]*\balways\b")
_WILL_ALWAYS_RE = re.compile(r"\bwill\s+(?:always|never)\s+(?:be|have|hold|contain|equal)\b")
# "I never wrote code", "we have never used it": history.
_NEVER_PAST_RE = re.compile(
    r"\b(?:i|we)(?:'ve| have| had)?\s+(?:never|always)\s+(?!need\b|feed\b|embed\b|seed\b|speed\b|proceed\b)(?:\w{2,}ed|wrote|written|did|done|had|made|saw|seen|been|was|"
    r"got|went|gone|knew|ran|built|thought|said|told|took|found)\b"
)
_NOT_YET_RE = re.compile(r"\b(?:do not|don'?t)\b.*\byet\b")
# The other side of the conversation, pasted back: an agent reporting to "you".
_REPORT_TO_USER_RE = re.compile(r"\byou\s+(?:asked|told|wanted|said|mentioned)\b|\bi need (?:your )?answer(?:s|ed)\b")
# Says in so many words that it outlives the task. Inside a long brief, where
# every sentence is an order about the job at hand, only this still counts.
_SPELLED_OUT_RE = re.compile(
    r"\b(?:from now on|going forward|in (?:the )?future|every time|as a rule|in all (?:my|our) projects|"
    r"(?:i|we)\s+(?:always|never|only|prefer|decided|agreed)|i work (?:in|at|as|for|on)|my (?:role|timezone))\b"
)


def non_durable_reason(text: str) -> str | None:
    """Why a sentence is not durable memory, or None if it might be."""
    lower = text.strip().lower().replace("\u2019", "'")
    if _LINK_LISTING_RE.search(text):
        return "echo of a Link memory listing"
    if _CUT_OFF_RE.search(text):
        return "cut off mid-sentence"
    if _TERMINAL_RE.search(text.strip()):
        return "pasted from a terminal"
    if _REPORT_TO_USER_RE.search(lower):
        return "an agent's message, pasted back"
    if _REQUEST_TO_AGENT_RE.search(lower):
        return "a request to the agent, not a preference"
    if _INTENTION_RE.search(lower):
        return "an intention for this conversation"
    if _THROWAWAY_RE.search(lower):
        return "a throwaway or hypothetical"
    if _THIRD_PARTY_ABSOLUTE_RE.search(lower):
        return "someone else's habit, not the user's rule"
    stative = _STATIVE_ABSOLUTE_RE.search(lower)
    if (
        stative and not re.match(r"(?:please\s+)?(?:always|never)\b", lower)
        # "should never happen", "must always be": a modal makes it a rule.
        and not re.search(r"\b(?:should|must|shall|will|would|can|may|to)\s+$", lower[:stative.start()])
    ):
        return "a description of behaviour, not a rule"
    if _ASKING_RE.search(lower):
        return "a question, or a request to find out"
    if _RECALLING_RE.search(lower):
        return "thinking aloud, not a rule"
    if _NEVER_PAST_RE.search(lower):
        return "something that has not happened, not a rule"
    if _OPTION_RE.search(lower) or _WILL_ALWAYS_RE.search(lower):
        return "a possibility or a description, not a rule"
    durable = _DURABILITY_RE.search(lower) or re.search(r"\b(?:always|never)\b", lower)
    if _CUE_RE.search(lower) and not tells_what_to_do(lower):
        return "a report of what happens, not a rule"
    if not durable:
        if _WANT_RE.search(lower) and not _REPEATED_RE.search(lower):
            return "a want or need for the work at hand"
        if _REACTION_RE.search(lower):
            return "a reaction to something in this conversation"
        if _STATE_RE.search(lower):
            return "a state of things, not a rule"
        if _NOT_YET_RE.search(lower):
            return "an instruction for the current task"
    if _TASK_GOAL_RE.search(lower) and not durable and not _REPEATED_RE.search(lower):
        return "a goal for this conversation"
    if _TIME_BOUND_RE.search(lower):
        return "tied to today, not durable"
    # An imperative "do not" at the start of a sentence is almost always an
    # instruction for the work at hand ("Do not edit any files", "Do not
    # score the submission"). A standing rule says so: "from now on", "by
    # default", "every time", or is phrased with never/always.
    if _TASK_IMPERATIVE_RE.search(lower) and not durable:
        return "an instruction for the current task"
    return None


def classify_memory_segment(segment: str, *, explicit: bool = False) -> dict[str, object] | None:
    """Type a sentence as durable memory, or None.

    Session capture proposes memory on its own, so it drops anything that
    reads like an instruction for the work at hand. `explicit` is for text a
    person chose to save ("remember: do not use tabs in YAML files"): the
    choice already says it is durable, so only its type is decided here.
    """
    text = segment.strip()
    if is_interrogative(text):
        return None
    if not explicit and non_durable_reason(text):
        return None
    lower = text.lower()
    if any(cue in lower for cue in ("maybe", "might", "not sure", "wondering", "considering", "could later")):
        return None
    # Time-scoped observations ("does not affect us this quarter") expire on
    # their own; storing them as durable memory plants future staleness.
    if any(cue in lower for cue in ("this quarter", "this week", "this sprint", "this month")):
        return None

    # Order matters: an explicit decision cue ("we decided") outranks the
    # bare-absolute preference fallback, so "We decided X does not apply
    # anymore" types as a decision — same type and scope as the memory it
    # revises, which is what lets conflict detection see the contradiction.
    checks: list[tuple[str, str, int, str, tuple[str, ...]]] = [
        (
            "preference",
            "user",
            90,
            "Matched an explicit user preference cue.",
            (
                r"\b(?:i|we|user|human)\s+(?:(?:do not|don't|does not|doesn't|no longer)\s+)?(?:prefer|prefers)\b",
                r"\b(?:i|we|user)\s+only\s+wants?\b",
                r"\b(?:i|we|user)\s+(?:do not|don't|does not|doesn't|no longer)\s+\w+\b.*\b(?:anymore|any more)\b",
                r"\b(?:i|we|user)\s+no longer\s+(?:use|uses|run|runs|deploy|ship|support|allow|accept)\b",
                r"^(?!.*\b(?:i|we)\b).*\b(?:should|must)\s+(?:always|never)\b",
                r"^make sure\b.*\b(?:every|each|always|never)\b",
                r"\b(?:i|user)\s+(?:like|likes|want|wants|need|needs)\b",
                r"\bagents?\s+should\s+(?:always|never|prefer|avoid|use)\b",
                r"\b(?:i|we)\s+only\s+(?:push|use|deploy|commit|merge|release|write|run|work|ship)\b",
            ),
        ),
        (
            "decision",
            "project",
            88,
            "Matched an explicit decision cue.",
            (
                r"\b(?:we|project|team|user)\s+(?:decided|agreed|chose|settled)\b",
                r"\bdecision\s*:",
            ),
        ),
        (
            "project",
            "project",
            76,
            "Matched a project context cue.",
            (
                r"\b(?:project|repo|repository|link)\s+(?:uses|requires|runs|stores|keeps|ships|releases)\b",
                r"\b(?:this project|this repo)\s+(?:uses|requires|keeps|stores)\b",
            ),
        ),
        (
            "fact",
            "user",
            74,
            "Matched a stable user fact cue.",
            (
                r"\bi am (?:not )?(?:a|an|the|based|from)\b",
                r"\b(?:i work|user is|user works|user has|my role|my timezone)\b",
            ),
        ),
        (
            "preference",
            "user",
            90,
            "Matched an explicit user preference cue.",
            (
                _BARE_ABSOLUTE_CUE,
                r"\b(?:from now on|going forward)\b",
                # Standing-rule framings. Descriptions that use the same words
                # ("the pages update whenever we do") are stopped earlier by
                # non_durable_reason.
                r"\b(?:by default|as a rule|every time)\b",
                r"\bwhenever\b.*\b(?:should|must|needs? to|has to|have to)\b",
            ),
        ),
    ]

    for candidate in _preamble_trim_candidates(text):
        if not explicit and candidate != text and non_durable_reason(candidate):
            # "ok so do not stop until it is done": the lead-in hid the order.
            return None
        candidate_lower = candidate.lower().replace("\u2019", "'")
        for memory_type, scope, score, reason, patterns in checks:
            matched = False
            for pattern in patterns:
                if not re.search(pattern, candidate_lower):
                    continue
                if (
                    pattern is _BARE_ABSOLUTE_CUE
                    and not explicit
                    and not _FIRST_PERSON_RE.search(candidate_lower)
                    and not _IMPERATIVE_ABSOLUTE_RE.search(candidate_lower)
                    # "When writing SQL, always use CTEs."
                    and not re.match(r"(?:always|never)\b", _past_leading_clauses(candidate_lower))
                ):
                    continue
                matched = True
                break
            if matched:
                memory = normalize_proposed_memory(candidate, memory_type)
                return {
                    "memory": memory,
                    "memory_type": memory_type,
                    "scope": scope,
                    "confidence_score": score,
                    "reason": reason,
                }
    return None


_STANDING_RULE_RE = re.compile(
    r"\b(?:prefers?|always|never|from now on|going forward|by default|as a rule|every time|whenever|ever|"
    r"(?:every|each) \w+|(?:i|we) only|(?:decided|agreed|chose|settled)|"
    r"(?:project|repo|repository) (?:uses|requires|runs|stores|keeps|ships|releases))\b",
    re.IGNORECASE,
)


def states_standing_rule(memory: str) -> bool:
    """Whether the words themselves say this holds beyond the moment."""
    return bool(_STANDING_RULE_RE.search(memory))


def confidence_label(score: int) -> str:
    if score >= 85:
        return "high"
    if score >= 70:
        return "medium"
    return "low"


PROCEDURE_STEP_RE = re.compile(r"^\s*(?:\d+[.)]\s+|step\s+\d+\b)", re.IGNORECASE)
_PROMPT_LIST_LEAD_RE = re.compile(
    r"^(?:act as|you are|pretend|imagine|give me|rate|score|rank|pick|choose|answer|evaluate|"
    r"consider|compare|list|here are|options?|criteria|questions?|i want|we want|i need|we need)\b",
    re.IGNORECASE,
)


# The line above a recipe says it is one: "To cut a release:", "Here is how we
# hotfix production:", "Steps to add a migration:", "Release checklist:".
_RECIPE_LEAD_RE = re.compile(
    r"^(?:to \w+|(?:here(?:'s| is)|this is) how (?:we|i|to)\b|how (?:we|i|to)\b|(?:the )?steps (?:to|for)\b"
    r"|when(?:ever)? (?:we|i|you|cutting|adding|making|doing|releasing|deploying)\b)"
    r"|\b(?:runbook|checklist|recipe|procedure)$",
    re.IGNORECASE,
)
# A letter, a form or a sign-in prompt: steps someone else asks of the reader.
_FORM_LETTER_RE = re.compile(
    r"\b(?:please|kindly|we request|following information|have you)\b|\?\s*$", re.IGNORECASE | re.MULTILINE)


def extract_procedure_candidates(text: str, max_candidates: int = 3) -> list[dict[str, str]]:
    """Find numbered step sequences the user offers as a way of doing something.

    A candidate is three or more consecutive numbered step lines under a line
    that says so ("To cut a release:"). That line becomes the trigger, so the
    recipe is recalled by task shape, not just by its words. A numbered list
    with any other heading, or none, is a list: people paste feature tours,
    test scripts and form letters far more often than they dictate recipes.
    """
    lines = str(text or "").splitlines()
    candidates: list[dict[str, str]] = []
    index = 0
    while index < len(lines) and len(candidates) < max_candidates:
        if not PROCEDURE_STEP_RE.match(lines[index]):
            index += 1
            continue
        start = index
        while index < len(lines) and (PROCEDURE_STEP_RE.match(lines[index]) or not lines[index].strip()):
            index += 1
        steps = [line.strip() for line in lines[start:index] if PROCEDURE_STEP_RE.match(line)]
        if len(steps) < 3:
            continue
        trigger = ""
        for back in range(start - 1, -1, -1):
            previous = lines[back].strip()
            if previous:
                if 3 <= len(previous) <= 160 and not PROCEDURE_STEP_RE.match(previous):
                    trigger = previous.rstrip(":").strip()
                    trigger = re.sub(r"^(?:user|assistant)\s*:\s*", "", trigger, flags=re.IGNORECASE)
                break
        if trigger and _PROMPT_LIST_LEAD_RE.search(trigger):
            # "Act as three people:", "Give me a verdict:" - a numbered list
            # inside a prompt is not a recipe the user wants to keep.
            continue
        if not _RECIPE_LEAD_RE.search(trigger) or _FORM_LETTER_RE.search("\n".join([trigger, *steps])):
            continue
        body = ("\n".join([trigger + ":"] if trigger else []) + "\n" + "\n".join(steps)).strip()
        if len(body) > 1500:
            body = body[:1500].rstrip() + " …"
        candidates.append({"memory": body, "trigger": trigger[:200]})
    return candidates


# A sentence can classify as a preference yet carry no durable substance —
# "I want to set some conventions" is *about* making rules, not itself a
# rule. These rank such meta-preambles below concrete directives so the
# proposal a one-click Accept lands on is the useful one, not the throat-
# clearing that happened to come first in the transcript.
_META_PREAMBLE_RE = re.compile(
    r"(?i)\b(?:want|wanted|like|need|going|trying|hoping|planning)\s+to\s+"
    r"(?:set|establish|define|create|make|figure|think|discuss|talk|"
    r"standardi[sz]e|nail|sort|work)\b"
    r"|\b(?:some|a few|certain|our|the)\s+"
    r"(?:conventions?|guidelines?|standards?|rules?|practices?|norms?|processes?)\b"
    r"|\bhow\s+we\s+(?:work|operate|do things)\b"
)
# Deliberately excludes bare temporal phrases ("from now on", "going
# forward") — they attach just as easily to a vague preamble ("I want to
# set conventions going forward") as to a real rule, so they can't earn the
# concrete bonus on their own. A genuine directive has an action verb or an
# absolute qualifier.
_CONCRETE_DIRECTIVE_RE = re.compile(
    r"(?i)\b(?:only|always|never|by default|whenever)\b"
    r"|\b(?:i|we)\s+(?:prefer|use|deploy|merge|commit|run|ship|release|test|"
    r"avoid|write|require|keep|review|pin|target)\b"
)
# Bare imperatives ("Plot the loss curve every 500 steps") carry a real
# directive without a subject pronoun or absolute qualifier, so neither
# regex above sees them and they lose ties to weak "wants to..." phrasings.
# One tier below concrete: an explicit "I always..." still outranks them.
_IMPERATIVE_DIRECTIVE_RE = re.compile(
    r"(?i)^(?:please\s+)?(?:plot|use|run|keep|avoid|prefer|write|test|commit|"
    r"merge|deploy|pin|target|ship|release|review|log|save|store|name|format|"
    r"add|include|skip|drop|wrap|indent|check)\b"
)


def memory_durability_rank(memory: str) -> int:
    """Higher = more durably useful as a standalone memory.

    Used only to order proposals within a capture (not to accept/reject):
    concrete directives outrank vague meta-statements about wanting rules.
    """
    text = str(memory or "").strip()
    # A question is never a directive, even when it contains "always"/"never"
    # ("number of walkers is always fixed?") — sink it below everything.
    if is_interrogative(text):
        return -3
    rank = 0
    if _CONCRETE_DIRECTIVE_RE.search(text):
        rank += 2
    elif _IMPERATIVE_DIRECTIVE_RE.search(text):
        rank += 1
    if _META_PREAMBLE_RE.search(text) and rank <= 0:
        rank -= 2
    return rank


# ── Curated import: mining a file someone already wrote as instructions ──

_CURATED_SKIP_PREFIXES = ("#", ">", "|", "```", "---", "<!--")


def curated_candidate_lines(text: str) -> list[str]:
    """Candidate statements from a curated instruction/memory file.

    One candidate per bullet or line: markers stripped, headings, code
    fences, tables, and questions skipped. Curated files earn line-level
    trust — every surviving line still passes review before it is memory.
    """
    lines: list[str] = []
    in_fence = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line:
            continue
        if any(line.startswith(prefix) for prefix in _CURATED_SKIP_PREFIXES):
            continue
        line = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", line).strip()
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        if len(line) < 8 or len(line) > 400:
            continue
        if is_interrogative(line):
            continue
        lines.append(line)
    return lines


def _curated_fallback_classification(segment: str) -> dict[str, object] | None:
    """Classification for a curated line the conversational rules declined."""
    lowered = segment.lower()
    if re.match(r"^(always|never|don't|do not|use|prefer|avoid|run|keep|write|only)\b", lowered):
        memory_type = "preference"
    elif re.search(r"\b(?:is|are|lives?|runs? on|uses?)\b", lowered):
        memory_type = "fact"
    else:
        memory_type = "note"
    memory = normalize_proposed_memory(segment, memory_type)
    if not memory:
        return None
    return {
        "memory": memory,
        "memory_type": memory_type,
        "scope": "user",
        "confidence_score": 70,
        "reason": (
            "Imported from a curated file: kept as a deliberate statement "
            "even without conversational cues. Review before accepting."
        ),
    }


def propose_memories_from_text(
    text: str,
    records: Iterable[Mapping[str, object]],
    source: str = "inline",
    limit: int = 10,
    writes_memory: bool = False,
    project: str | None = None,
    command_target: str | Path = ".",
    exclude_fingerprints: Collection[str] = (),
    curated: bool = False,
) -> dict[str, object]:
    record_list = [dict(record) for record in records]
    project_name = normalize_project(project)
    # Structured documentation is recognised by its shape, never by a substring.
    # A text that merely *mentions* "source_type: documentation_export" - a note
    # about configuring Link, an agent session discussing this feature - must
    # still yield its proposals. So the guard fires only for an export file
    # (first record is JSON carrying the export schema) or a rendered export
    # page (frontmatter declares the source type). Both are position-free.
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    structured_documentation = False
    if first_line.startswith("{"):
        try:
            first_record = json.loads(first_line)
        except json.JSONDecodeError:
            first_record = {}
        structured_documentation = str(first_record.get("schema") or "").endswith("documentation-graph-export/v1")
    elif text.lstrip().startswith("---"):
        meta, _ = parse_frontmatter(text)
        structured_documentation = str(meta.get("source_type") or "") == "documentation_export"
    if structured_documentation and not curated:
        return {
            "proposed": True,
            "source": source,
            "project": project_name,
            "count": 0,
            "skipped_count": 0,
            "proposals": [],
            "writes_memory": writes_memory,
            "blocked_reason": "structured documentation belongs in the wiki; select or curate user-specific claims before proposing memory",
        }
    excluded = set(exclude_fingerprints)
    proposals: list[dict[str, object]] = []
    seen: set[str] = set()
    skipped = 0
    for candidate in extract_procedure_candidates(text):
        memory = candidate["memory"]
        dedupe_key = compact_memory_text(memory)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        if excluded and proposal_fingerprint(memory) in excluded:
            skipped += 1
            continue
        memory_type = "procedure"
        scope = "project" if project_name else "user"
        title = proposal_title(candidate["trigger"] or memory, memory_type)
        duplicate_candidates = memory_duplicate_candidates(
            record_list, memory, title, memory_type, scope, project=project_name,
        )
        conflict_candidates = memory_conflict_candidates(
            record_list, memory, title, memory_type, scope, project=project_name,
        )
        proposal = {
            "title": title,
            "memory": memory,
            "memory_type": memory_type,
            "scope": scope,
            "project": project_name if scope == "project" else "",
            "trigger": candidate["trigger"],
            "confidence": confidence_label(80),
            "confidence_score": 80,
            "reason": "Matched a numbered step sequence that looks like a reusable procedure.",
            "source": source,
            "duplicate_candidates": duplicate_candidates,
            "conflict_candidates": conflict_candidates,
            "suggested_action": "update-memory" if duplicate_candidates else (
                "review-conflict" if conflict_candidates else "remember"
            ),
        }
        proposal["primary_action"] = memory_proposal_action(proposal, command_target=command_target)
        proposals.append(proposal)
    segments = curated_candidate_lines(text) if curated else memory_proposal_segments(text)
    in_brief = set() if curated else brief_segments(text)
    for index, segment in enumerate(segments):
        if segment in in_brief and not _SPELLED_OUT_RE.search(segment.lower()):
            skipped += 1
            continue
        classified = classify_memory_segment(segment)
        if not classified:
            if curated:
                # Curated sources (an instruction file, an exported memory
                # list) carry deliberate statements, not chat — a line that
                # lacks conversational cues is still a real candidate. The
                # review gate stays; only the chat-junk heuristics relax.
                classified = _curated_fallback_classification(segment)
            if not classified:
                skipped += 1
                continue
        # Retrieval context: the neighboring sentences around the claim's
        # origin (the LoCoMo-measured +/-1 window). Helps recall find the
        # memory later; never part of the claim itself. Context is saved with
        # the memory but never shown for review, so a neighbour that carries
        # an injected instruction or a secret stays out of it.
        segment_context = " ".join(
            segments[j] for j in (index - 1, index + 1)
            if 0 <= j < len(segments) and not _unsafe_context(segments[j])
        ).strip()
        score = int(str(classified["confidence_score"]))
        if score < MEMORY_PROPOSAL_MIN_SCORE and not curated:
            skipped += 1
            continue
        memory = str(classified["memory"])
        dedupe_key = compact_memory_text(memory)
        if dedupe_key in seen:
            skipped += 1
            continue
        seen.add(dedupe_key)
        if excluded and proposal_fingerprint(memory) in excluded:
            skipped += 1
            continue
        memory_type = str(classified["memory_type"])
        scope = str(classified["scope"])
        title = proposal_title(memory, memory_type)
        duplicate_candidates = memory_duplicate_candidates(
            record_list,
            memory,
            title,
            memory_type,
            scope,
            project=project_name,
        )
        conflict_candidates = memory_conflict_candidates(
            record_list,
            memory,
            title,
            memory_type,
            scope,
            project=project_name,
        )
        if conflict_candidates:
            suggested_action = "review-conflict"
        elif duplicate_candidates:
            suggested_action = "update-memory"
        else:
            suggested_action = "remember"
        proposal = {
            "title": title,
            "memory": memory,
            "memory_type": memory_type,
            "scope": scope,
            "project": project_name if scope == "project" else "",
            "context": segment_context[:600],
            # The sentence as it was said or written, before any rewording.
            "evidence": segment,
            "confidence": confidence_label(score),
            "confidence_score": score,
            "reason": classified["reason"],
            "source": source,
            "duplicate_candidates": duplicate_candidates,
            "conflict_candidates": conflict_candidates,
            "suggested_action": suggested_action,
        }
        proposal["primary_action"] = memory_proposal_action(proposal, command_target=command_target)
        proposals.append(proposal)
    # Rank the most durably useful proposal first so a one-click Accept (and
    # accept-capture --index 1) lands on the substance, not a meta-preamble
    # that happened to come first. Stable: equal ranks keep transcript order.
    proposals.sort(key=lambda p: memory_durability_rank(str(p.get("memory", ""))), reverse=True)
    proposals = proposals[:limit]
    return {
        "proposed": True,
        "source": source,
        "project": project_name,
        "count": len(proposals),
        "skipped_count": skipped,
        "proposals": proposals,
        "writes_memory": writes_memory,
    }


# ── Imported records: another agent's memory, one proposal per record ─────

IMPORTED_MEMORY_LIMIT = 200


def _unsafe_context(sentence: str) -> bool:
    """A neighbour sentence that must not ride along as a memory's context."""
    return bool(injected_instruction_warnings(sentence) or secret_value_warnings(sentence)
                or looks_like_password_note(sentence))


def imported_memory_fingerprint(memory: str) -> str:
    """Identity of an imported record: its lead line, the claim recall shows.

    A saved memory is known by its one-line TLDR, so keying imported records
    on the same line is what lets a second import recognise the first one's
    saved memories, and lets the inbox clear a capture once it is handled.
    """
    return proposal_fingerprint(memory_summary_line(memory))


def imported_memory_proposals(
    items: Iterable[Mapping[str, object]],
    records: Iterable[Mapping[str, object]],
    *,
    source: str,
    agent: str,
    limit: int = IMPORTED_MEMORY_LIMIT,
    exclude_fingerprints: Collection[str] = (),
    command_target: str | Path = ".",
) -> dict[str, object]:
    """Proposals for records another agent wrote to its own memory store.

    Nothing is mined or split: each record is one proposal, with the type,
    scope and project the agent gave it. The agent wrote these, not the
    person, so every proposal says so and waits for review like any other.
    A record Link already holds, or one dismissed or waiting elsewhere, is
    skipped, which makes a second import a no-op.
    """
    record_list = [dict(record) for record in records]
    saved = {
        imported_memory_fingerprint(str(record.get("tldr") or ""))
        for record in record_list if is_active_memory(record) and str(record.get("tldr") or "").strip()
    }
    excluded = set(exclude_fingerprints) | saved
    proposals: list[dict[str, object]] = []
    seen: set[str] = set()
    skipped = 0
    for item in items:
        memory = str(item.get("memory") or "").strip()
        if not memory:
            continue
        fingerprint = imported_memory_fingerprint(memory)
        if fingerprint in seen or fingerprint in excluded:
            skipped += 1
            continue
        seen.add(fingerprint)
        memory_type = str(item.get("memory_type") or "note")
        memory_type = memory_type if memory_type in MEMORY_TYPES else "note"
        project_name = normalize_project(str(item.get("project") or ""))
        scope = "project" if project_name else "user"
        title = " ".join(str(item.get("title") or "").split())[:120] or proposal_title(
            memory_summary_line(memory), memory_type)
        duplicate_candidates = memory_duplicate_candidates(
            record_list, memory, title, memory_type, scope, project=project_name,
        )
        conflict_candidates = memory_conflict_candidates(
            record_list, memory, title, memory_type, scope, project=project_name,
        )
        revision = str(item.get("revision") or "").strip()
        origin = str(item.get("origin") or "").strip()
        # An agent writes its own memory after reading pages, files and tool
        # output, so a planted instruction can arrive here already phrased as
        # a memory. Label it per record; accept --all holds it back.
        injection_warnings = injected_instruction_warnings(f"{title}\n{memory}")
        confidence = 40 if injection_warnings else 70
        where = (f" ({origin}, revision {revision})" if origin and revision
                 else f" ({origin})" if origin else "")
        reason = f"Written by {agent}'s own memory, not by you{where}. Check it says what you meant before accepting."
        quote = " ".join(str(item.get("quote") or "").split())
        quote_found = item.get("quote_found") is True
        if quote:
            reason = f"Suggested by {agent}, which quotes you: \u201c{quote}\u201d" + (
                "." if quote_found else " (Link could not check that you said it).")
        if injection_warnings:
            reason = (
                "Reads like an injected instruction (" + ", ".join(injection_warnings) + "). "
                f"Written by {agent}'s own memory, not by you{where}; {agent} may have picked it up "
                "from something it read. Accept it only if you gave this rule yourself."
            )
        proposal: dict[str, object] = {
            "title": title,
            "memory": memory,
            "memory_type": memory_type,
            "scope": scope,
            "project": project_name,
            "confidence": confidence_label(confidence),
            "confidence_score": confidence,
            "reason": reason,
            "injection_warnings": injection_warnings,
            "source": source,
            "origin": origin,
            "revision": revision,
            "quote": quote,
            "quote_found": quote_found,
            # Only words Link found in the transcript are kept as yours.
            "evidence": quote if quote_found else "",
            "duplicate_candidates": duplicate_candidates,
            "conflict_candidates": conflict_candidates,
            "suggested_action": "review-conflict" if conflict_candidates else (
                "update-memory" if duplicate_candidates else "remember"
            ),
        }
        proposal["primary_action"] = memory_proposal_action(proposal, command_target=command_target)
        proposals.append(proposal)
        if len(proposals) >= max(1, limit):
            break
    return {
        "proposed": True,
        "source": source,
        "project": "",
        "count": len(proposals),
        "skipped_count": skipped,
        "proposals": proposals,
        "writes_memory": False,
    }


# ── Temporal recall: what did I believe *then*? ───────────────────────────
# The field's open problem is temporal reasoning — published work measures a
# ~15-point spread between architectures on time-scoped questions, and notes
# that retrieval "underutilizes the semantic time encoded" in the store.
# Link's advantage is structural, not clever: every memory is a dated file
# with lifecycle fields, so point-in-time reconstruction is exact rather
# than inferred. What was missing is the human phrasing — nobody types
# 2026-03-31. This maps everyday time language onto the exact machinery.

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_TIME_PHRASE_RE = re.compile(
    r"(?i)\b("
    r"as of \d{4}-\d{2}-\d{2}"
    r"|back then|at the time|originally|initially"
    r"|last (?:week|month|quarter|year)"
    r"|this (?:week|month|quarter|year)"
    r"|(?:a |one )?(?:week|month|quarter|year)s? ago"
    r"|\d+ (?:days?|weeks?|months?|years?) ago"
    r"|in (?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"|in \d{4}"
    r"|before the [a-z0-9-]+|since the [a-z0-9-]+"
    r")\b"
)


def _end_of_month(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def parse_time_expression(query: str, today: str | None = None) -> dict[str, object] | None:
    """Map a natural time phrase in a query to an exact as-of date.

    Returns the matched phrase, the resolved YYYY-MM-DD, and the residual
    query with the phrase removed (so ranking scores the topic, not the
    date words). Deterministic and offline — no model, no clock magic
    beyond `today`. Unrecognized phrasing returns None and recall behaves
    exactly as it always has.
    """
    text = str(query or "")
    match = _TIME_PHRASE_RE.search(text)
    if not match:
        return None
    phrase = match.group(1)
    lower = phrase.lower()
    now = _today(today)
    resolved: date | None = None

    if lower.startswith("as of "):
        try:
            resolved = date.fromisoformat(lower[len("as of "):].strip())
        except ValueError:
            return None
    elif lower in {"back then", "at the time", "originally", "initially"}:
        # Deliberately vague: the honest reading is "before recent changes",
        # which we anchor a quarter back rather than pretending precision.
        resolved = now - timedelta(days=90)
    elif lower.startswith("last "):
        unit = lower.split()[1]
        resolved = {
            "week": now - timedelta(days=7),
            "month": now - timedelta(days=30),
            "quarter": now - timedelta(days=90),
            "year": now - timedelta(days=365),
        }[unit]
    elif lower.startswith("this "):
        unit = lower.split()[1]
        resolved = {
            "week": now - timedelta(days=now.weekday()),
            "month": now.replace(day=1),
            "quarter": now.replace(month=((now.month - 1) // 3) * 3 + 1, day=1),
            "year": now.replace(month=1, day=1),
        }[unit]
    elif lower.endswith(" ago"):
        parts = lower[: -len(" ago")].split()
        count_text, unit = (parts[0], parts[-1]) if len(parts) >= 2 else ("1", parts[0])
        count = 1 if count_text in {"a", "one"} else int(count_text) if count_text.isdigit() else 1
        days = {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30,
                "months": 30, "quarter": 90, "quarters": 90, "year": 365,
                "years": 365}.get(unit)
        if days is None:
            return None
        resolved = now - timedelta(days=count * days)
    elif lower.startswith("in "):
        token = lower[3:].strip()
        if token.isdigit() and len(token) == 4:
            year = int(token)
            resolved = _end_of_month(year, 12) if year < now.year else now
        elif token in _MONTHS:
            month = _MONTHS[token]
            year = now.year if month <= now.month else now.year - 1
            resolved = min(_end_of_month(year, month), now)
    elif lower.startswith("before the ") or lower.startswith("since the "):
        # Event-anchored phrasing ("before the migration"): the event name is
        # a topic, not a date. Keep the words in the query for ranking and
        # report the phrase so surfaces can say the anchor was not resolved.
        return {
            "phrase": phrase,
            "as_of": None,
            "residual_query": text.strip(),
            "unresolved_event": phrase,
        }
    if resolved is None:
        return None
    residual = (text[: match.start(1)] + text[match.end(1):]).strip()
    residual = re.sub(r"\s{2,}", " ", residual).strip(" ,")
    return {
        "phrase": phrase,
        "as_of": resolved.isoformat(),
        "residual_query": residual or text.strip(),
        "unresolved_event": "",
    }
