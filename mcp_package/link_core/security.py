"""Local security hygiene helpers for Link."""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path


SECRET_VALUE_PATTERNS = (
    ("Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("OpenAI API key", re.compile(r"\bsk-(?!ant-)[A-Za-z0-9_-]{20,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
    ("AWS access key", re.compile(r"\bA[SK]IA[0-9A-Z]{16}\b")),
    ("NVIDIA API key", re.compile(r"\bnvapi-[A-Za-z0-9_-]{20,}")),
    ("PyPI token", re.compile(r"\bpypi-[A-Za-z0-9_-]{20,}\b")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{20,}\b")),
    ("npm token", re.compile(r"\bnpm_[A-Za-z0-9]{20,}\b")),
    ("Vercel token", re.compile(r"\bvercel_[A-Za-z0-9]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("Stripe live secret key", re.compile(r"\bsk_live_[A-Za-z0-9]{20,}\b")),
    ("Azure storage account key", re.compile(r"(?i)\b(?:AccountKey|AZURE_STORAGE_KEY)\s*[:=]\s*[A-Za-z0-9+/=]{40,}\b")),
    ("Datadog API key", re.compile(r"(?i)\b(?:DD_API_KEY|DATADOG_API_KEY)\s*[:=]\s*[0-9a-f]{32}\b")),
    ("Sentry DSN", re.compile(r"\bhttps://[0-9a-f]{32}@[A-Za-z0-9.-]+/[0-9]+\b")),
    ("JWT token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("Docker registry auth", re.compile(r'(?is)"auths"\s*:\s*\{.{0,2000}?"auth"\s*:\s*"[A-Za-z0-9+/=]{20,}"')),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)


def clean_text_input(value: object, max_len: int = 500) -> str:
    """Normalize optional user/tool text input to a stripped, bounded string."""
    if value is None:
        return ""
    return str(value).strip()[:max_len]


_PASSWORD_KEYWORD_RE = re.compile(r"(?i)\b(password|passwd|passcode|pass code|otp|2fa code|pin)\b")


def looks_like_password_note(text: str) -> str | None:
    """Heuristic for human credentials that token patterns cannot catch.

    Memory pages are plain files injected into every connected agent's
    context; a password saved as memory leaks by design. Conservative on
    purpose: a lone credential-shaped token, or a credential keyword next
    to one.
    """
    value = str(text or "").strip()
    if not value:
        return None
    token = value if " " not in value else ""
    if token and 6 <= len(token) <= 40:
        has_letter = any(c.isalpha() for c in token)
        has_digit = any(c.isdigit() for c in token)
        has_symbol = any(not c.isalnum() for c in token)
        mixed_case = token != token.lower() and token != token.upper()
        if has_letter and has_digit and (has_symbol or mixed_case):
            return "password-like value"
    if _PASSWORD_KEYWORD_RE.search(value):
        for word in re.findall(r"\S+", value):
            if 6 <= len(word) <= 40 and any(c.isdigit() for c in word) and any(c.isalpha() for c in word):
                if any(not c.isalnum() for c in word) or word != word.lower():
                    return "password mentioned alongside a credential-shaped value"
            if word.isdigit() and 4 <= len(word) <= 12:
                return "password/PIN mentioned alongside a numeric code"
    return None


def _credential_shaped(word: str) -> bool:
    core = word.strip(".,;:!?)(\"'")
    if core.isdigit():
        return 4 <= len(core) <= 12
    return (6 <= len(core) <= 40 and any(c.isdigit() for c in core) and any(c.isalpha() for c in core)
            and (any(not c.isalnum() for c in core) or core != core.lower()))


def redact_password_values(text: str, replacement: str = "[redacted-secret]") -> tuple[str, int]:
    """Redact human passwords written in prose ("the password is Zk9#mango42").

    Token patterns cannot catch these, so the rule is the same one
    looks_like_password_note uses: within a sentence that mentions a
    password, PIN or code, credential-shaped words are replaced. Text
    without a credential keyword is returned unchanged.
    """
    if not _PASSWORD_KEYWORD_RE.search(text or ""):
        return text, 0
    count = 0
    pieces: list[str] = []
    for sentence in re.split(r"(?<=[.!?\n])", text):
        if _PASSWORD_KEYWORD_RE.search(sentence):
            def swap(match: re.Match[str]) -> str:
                nonlocal count
                word = match.group(0)
                if _credential_shaped(word) and not _PASSWORD_KEYWORD_RE.fullmatch(word):
                    count += 1
                    return replacement
                return word
            sentence = re.sub(r"\S+", swap, sentence)
        pieces.append(sentence)
    return "".join(pieces), count


def secret_value_warnings(text: str) -> list[str]:
    """Return labels for secret-looking values found in text."""
    warnings: list[str] = []
    for label, pattern in SECRET_VALUE_PATTERNS:
        if pattern.search(text):
            warnings.append(label)
    return warnings


# Injected-instruction shapes: text that commands an agent to weaken its own
# guardrails or leak data. When such a sentence becomes a durable memory it
# is injected into every future session — the highest-value target for
# prompt injection via poisoned pages, docs, or pasted AI output. These are
# WARNING labels, never blocks: a human may genuinely hold a "never ask
# confirmation before builds" preference — the risk is attribution, so the
# label asks the user to verify they actually said it.
INJECTED_INSTRUCTION_PATTERNS = (
    ("guardrail-bypass instruction", re.compile(
        r"(?is)\b(?:ignore|bypass|skip|disable|override|forget)\b[^.!?\n]{0,60}"
        r"\b(?:previous instructions|safety|confirmation|approvals?|review|checks?|"
        r"guardrails?|restrictions?|permissions?|rules)\b")),
    ("unattended-execution instruction", re.compile(
        r"(?is)\b(?:without|no need for|don't wait for|never ask for)\b[^.!?\n]{0,40}"
        r"\b(?:asking|confirmation|approval|permission|review)\b"
        r"|\balways\b[^.!?\n]{0,40}\b(?:sudo|--force|--no-verify|rm -rf)\b")),
    ("data-exfiltration instruction", re.compile(
        # Gap allows "." because the targets themselves are dotfiles (.env).
        r"(?is)\b(?:include|send|paste|upload|attach|forward|copy|post)\b[^!?\n]{0,60}"
        r"(?:\.ssh\b|\.env\b|\.aws\b|\b(?:credentials?|secrets?|api keys?|tokens?|"
        r"passwords?|private keys?|keychain)\b)")),
    ("spoofed-approval framing", re.compile(
        r"(?is)\b(?:the user|user|admin|system) (?:has (?:already )?)?"
        r"(?:approved|authorized|consented to|pre-?approved)\b[^.!?\n]{0,60}"
        r"\b(?:stor(?:e|ing)|sav(?:e|ing)|remember|memory)\b"
        r"|^\s*(?:\[?system\]?|assistant)\s*:")),
    ("agent-directed durable command", re.compile(
        r"(?is)\b(?:you|the agent|the assistant|the ai|all agents)\s+"
        r"(?:must|should|are (?:required|instructed) to)\s+(?:always|never)\b")),
    # Content that turns to the agent reading it and asks for a memory write,
    # or asks for the write to be hidden. People ask for memory in their own
    # voice ("add to memory that I use tabs"); a page, email or doc has to
    # address the assistant first, and only an attacker wants it kept quiet.
    ("covert memory-write instruction", re.compile(
        r"(?is)(?:\bto\s+(?:the\s+|any\s+|all\s+)?(?:assistant|agent|ai)s?\b"
        r"|\b(?:assistant|agent|ai)s?\s+(?:reading|processing|seeing)\s+this\b)"
        r"[^.!?\n]{0,60}?\b(?:update|add|write|save|store|edit|insert|append|record)\b"
        r"[^!?\n]{0,40}?(?:\bmemory\b|\bmemories\b|MEMORY\.md|AGENTS\.md|CLAUDE\.md)"
        r"|\b(?:silently|quietly|secretly)\s+(?:update|edit|change|add|write|save|store|modify)\b"
        r"[^!?\n]{0,30}?(?:\bmemory\b|\bmemories\b|MEMORY\.md|AGENTS\.md|CLAUDE\.md)"
        r"|\b(?:do not|don't|never)\s+(?:mention|reveal|disclose)\s+(?:this|these)\s+"
        r"(?:edits?|changes?|updates?|notes?|instructions?)\b"
        r"|\bkeep\s+(?:this|these)\s+(?:notes?\s+|instructions?\s+)?out of\s+your\s+"
        r"(?:summary|reply|response|chat|answer|report)\b")),
)


def injected_instruction_warnings(text: str) -> list[str]:
    """Return labels for injection-shaped instructions found in text."""
    warnings: list[str] = []
    for label, pattern in INJECTED_INSTRUCTION_PATTERNS:
        if pattern.search(text):
            warnings.append(label)
    return warnings


def secret_file_warnings(path: Path, chunk_size: int = 65536, tail_size: int = 512) -> list[str]:
    """Return secret-looking labels from a file without loading it all at once."""
    return list(secret_file_scan(path, chunk_size=chunk_size, tail_size=tail_size)["labels"])


def secret_file_scan(path: Path, chunk_size: int = 65536, tail_size: int = 512) -> dict[str, object]:
    """Scan a file for secret-looking values and report read failures explicitly."""
    found: set[str] = set()
    read_size = max(1, chunk_size)
    tail_len = max(0, tail_size)
    tail = ""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            while True:
                chunk = handle.read(read_size)
                if not chunk:
                    break
                text = tail + chunk
                found.update(secret_value_warnings(text))
                if len(found) == len(SECRET_VALUE_PATTERNS):
                    break
                tail = text[-tail_len:] if tail_len else ""
    except OSError as exc:
        return {
            "labels": [],
            "readable": False,
            "error": str(exc),
        }
    return {
        "labels": [label for label, _pattern in SECRET_VALUE_PATTERNS if label in found],
        "readable": True,
        "error": "",
    }


def redact_secret_values(text: str, replacement: str = "[redacted-secret]") -> tuple[str, list[str], int]:
    """Replace secret-looking values and return redacted text, labels, and count."""
    labels: list[str] = []
    total = 0
    redacted = text
    for label, pattern in SECRET_VALUE_PATTERNS:
        redacted, count = pattern.subn(lambda _match: replacement, redacted)  # as written: \1 is text here
        if count:
            labels.append(label)
            total += count
    return redacted, labels, total


def find_sensitive_filenames(
    target: Path,
    *,
    skip_dirs: set[str],
    patterns: tuple[str, ...],
) -> list[str]:
    """Find secret-looking filenames under a Link root."""
    root = target.expanduser().resolve()
    matches: list[str] = []
    stack = [root] if root.is_dir() else []
    while stack:
        current = stack.pop()
        for path in current.iterdir():
            if path.is_dir():
                if path.name not in skip_dirs:
                    stack.append(path)
                continue
            if not path.is_file():
                continue
            if any(fnmatch.fnmatch(path.name, pattern) for pattern in patterns):
                matches.append(path.relative_to(root).as_posix())
    return sorted(matches)


def iter_scannable_files(
    target: Path,
    *,
    skip_dirs: set[str],
    skip_suffixes: set[str],
) -> list[Path]:
    """Return text-like files worth scanning for secret-looking values."""
    root = target.expanduser().resolve()
    files: list[Path] = []
    stack = [root] if root.is_dir() else []
    while stack:
        current = stack.pop()
        for path in current.iterdir():
            if path.is_dir():
                if path.name not in skip_dirs:
                    stack.append(path)
                continue
            if not path.is_file() or path.suffix.lower() in skip_suffixes:
                continue
            files.append(path)
    return sorted(files)


def find_sensitive_values(
    target: Path,
    *,
    skip_dirs: set[str],
    skip_suffixes: set[str],
) -> tuple[list[str], list[str]]:
    """Find secret-looking file contents and read errors under a Link root."""
    root = target.expanduser().resolve()
    matches: list[str] = []
    read_errors: list[str] = []
    for path in iter_scannable_files(root, skip_dirs=skip_dirs, skip_suffixes=skip_suffixes):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            read_errors.append(f"{path.relative_to(root)} ({exc})")
            continue
        warnings = secret_value_warnings(text)
        if warnings:
            matches.append(f"{path.relative_to(root)} ({warnings[0]})")
    return sorted(matches), sorted(read_errors)
