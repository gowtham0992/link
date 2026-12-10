"""Pin a memory to the commit it was true at.

A note that says "the tests need the fixtures rebuilt first" was true at
some point in the code's history. Its date says when; the commit says where,
and the distance from there to HEAD is what tells a reader to doubt it: a
note written 40 commits ago about code that has moved on is a question, not
a fact.

A pin is `<commit>@<root>`: twelve characters of the commit HEAD pointed at
when the claim was made, and of the repository's root commit. The root is
the same in every clone and says nothing about where the checkout lives, so
a pin carries no machine path. It is only ever read inside the repository it
names; anywhere else it is simply not checked.
"""
from __future__ import annotations

import re
from pathlib import Path

from .staleness import _git, repo_identity

_PIN_RE = re.compile(r"^([0-9a-f]{7,40})@([0-9a-f]{7,40})$")


def commit_pin(repo_root: Path | None) -> str:
    """`<head>@<root>` for the checkout, or "" outside git or before the first commit."""
    if repo_root is None:
        return ""
    head = _git(Path(repo_root), ["rev-parse", "HEAD"], timeout=5).strip()
    roots = sorted(repo_identity(Path(repo_root)))
    if not head or not roots:
        return ""
    return f"{head[:12]}@{roots[0]}"


def parse_pin(pin: object) -> tuple[str, str] | None:
    match = _PIN_RE.match(str(pin or "").strip())
    return (match.group(1), match.group(2)) if match else None


def commits_since(pin: object, repo_root: Path | None, *, identity: set[str] | None = None) -> int | None:
    """Commits on HEAD since the pinned one, or None when this repository cannot say.

    None covers: no pin, another repository, and a commit HEAD no longer
    contains (history rewritten, or a branch that was never merged). Silence
    is right there: a guess would read as a measurement.
    """
    parsed = parse_pin(pin)
    if parsed is None or repo_root is None:
        return None
    commit, root = parsed
    roots = identity if identity is not None else repo_identity(Path(repo_root))
    if root not in roots:
        return None
    count = _git(Path(repo_root), ["rev-list", "--count", f"{commit}..HEAD"], timeout=5).strip()
    if not count.isdigit():
        return None
    # rev-list counts from an unknown commit fail above; one that exists but
    # is not an ancestor still counts. It is an ancestor exactly when it has
    # nothing HEAD lacks: a rewritten branch, or a checkout behind the pin
    # (which would otherwise read "written at the current commit"), is not.
    ahead = _git(Path(repo_root), ["rev-list", "-n", "1", f"HEAD..{commit}"], timeout=5)
    if ahead.strip():
        return None
    return int(count)


def describe_age(count: int | None) -> str:
    if count is None:
        return ""
    if count == 0:
        return "written at the current commit"
    return f"written {count} commit{'s' if count != 1 else ''} ago"
