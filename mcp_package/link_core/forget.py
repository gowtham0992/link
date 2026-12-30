"""What `forget` has to clean up besides the memory page itself."""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from .files import atomic_write_text

# Rebuilt from the pages whenever they are missing, and full of page text.
_DERIVED = ("wiki-cache-v*.json", "page-fts-v*.sqlite*", "hook-index.json", "staleness-v*.json")


def drop_cached_copies(root: Path, name: str) -> None:
    """Remove a forgotten memory from the caches now, not at the next recall."""
    cache = root / ".link-cache"
    for pattern in _DERIVED:
        for path in cache.glob(pattern):
            try:
                path.unlink()
            except OSError:
                pass  # held open on Windows: the next recall rebuilds it
    index = cache / "semantic" / "memories.json"
    try:
        payload = json.loads(index.read_text(encoding="utf-8"))
        if payload["items"].pop(name, None) is not None:
            atomic_write_text(index, json.dumps(payload))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass


def remaining_copies(root: Path, record: Mapping[str, object]) -> list[str]:
    """Places that are the person's to clear, so forgetting never overpromises."""
    copies: list[str] = []
    source = str(record.get("source") or "").strip()
    if source.startswith("raw/") and ".." not in source and (root / source).is_file():
        copies.append(f"the note it came from: {source}")
    backups = len(list((root / ".link-backups").glob("*.tar.gz")))
    if backups:
        copies.append(f"{backups} backup{'' if backups == 1 else 's'} in .link-backups")
    if (root / ".git").exists():
        copies.append("the git history this workspace syncs with")
    return copies
