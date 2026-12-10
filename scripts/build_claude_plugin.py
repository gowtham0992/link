#!/usr/bin/env python3
"""Build plugins/link, the Claude Code plugin, from the repository's own files.

Claude Code copies only the plugin's folder when it installs, and the plugin
directory accepts neither links out of it nor package installs, so the folder
carries a copy of the runtime. The copy is generated: edit the originals
(link.py, mcp_package/link_core, skills/, packaging/claude-plugin) and run
this. `--check` fails when the copy is out of date; the test suite runs it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path("packaging/claude-plugin")
OUTPUT = Path("plugins/link")
RUNTIME = ("link.py", "link_hook.py", "serve.py", "LINK.md", ".linkignore", "logo.svg")
# The session hooks do what the health and ingest skills are for elsewhere;
# every skill's description is in every session, so the plugin ships few.
SKILLS = ("link-memory", "link-retrieve")
# Claude's plugin directory holds a submission for review past these.
MAX_FILE_BYTES = 256 * 1024
MAX_FILES = 512


def link_version(root: Path) -> str:
    text = (root / "mcp_package/link_core/version.py").read_text(encoding="utf-8")
    match = re.search(r'^LINK_VERSION\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise ValueError("LINK_VERSION not found")
    return match.group(1)


def _text(path: Path) -> bytes:
    """The file with plain newlines: a Windows checkout may have rewritten them."""
    return path.read_bytes().replace(b"\r\n", b"\n")


def planned_files(root: Path = ROOT) -> dict[str, bytes]:
    """Every file of the plugin, by its path inside it."""
    files: dict[str, bytes] = {}
    for path in sorted((root / TEMPLATE).rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
            files[path.relative_to(root / TEMPLATE).as_posix()] = _text(path)
    manifest = json.loads(files[".claude-plugin/plugin.json"])
    manifest["version"] = link_version(root)
    files[".claude-plugin/plugin.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    files["LICENSE"] = _text(root / "LICENSE")
    for name in RUNTIME:
        files[f"runtime/{name}"] = _text(root / name)
    for path in sorted((root / "mcp_package/link_core").glob("*.py")):
        files[f"runtime/mcp_package/link_core/{path.name}"] = _text(path)
    for name in SKILLS:
        files[f"skills/{name}/SKILL.md"] = _text(root / "skills" / name / "SKILL.md")
    return files


def problems(root: Path = ROOT) -> list[str]:
    """What differs between the plugin folder and what it should be."""
    wanted = planned_files(root)
    output = root / OUTPUT
    found = {path.relative_to(output).as_posix(): path for path in output.rglob("*")
             if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store"}
    results = [f"missing: {name}" for name in sorted(set(wanted) - set(found))]
    results += [f"not generated: {name}" for name in sorted(set(found) - set(wanted))]
    results += [f"out of date: {name}" for name in sorted(set(wanted) & set(found))
                if _text(found[name]) != wanted[name]]
    results += [f"over {MAX_FILE_BYTES} bytes: {name}" for name, data in wanted.items() if len(data) > MAX_FILE_BYTES]
    if len(wanted) > MAX_FILES:
        results.append(f"{len(wanted)} files; the limit is {MAX_FILES}")
    return results


def build(root: Path = ROOT) -> int:
    wanted = planned_files(root)
    output = root / OUTPUT
    for path in sorted(output.rglob("*"), reverse=True) if output.exists() else []:
        if path.is_file() and path.relative_to(output).as_posix() not in wanted:
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    for name, data in wanted.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file() or target.read_bytes() != data:
            target.write_bytes(data)
        if name.startswith("bin/"):
            os.chmod(target, 0o755)
    return len(wanted)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when the plugin is out of date")
    args = parser.parse_args()
    if not args.check:
        print(f"Wrote {build()} files to {OUTPUT}")
    found = problems()
    for item in found:
        print(item, file=sys.stderr)
    if found and args.check:
        print("Run: python3 scripts/build_claude_plugin.py", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
