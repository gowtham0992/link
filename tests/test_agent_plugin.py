"""Link is an Agent Plugin, and the skills it writes follow the Agent Skills spec.

The rules checked here are the published ones (agent-plugins.org 1.0.0 and
agentskills.io), checked offline: a client that rejects a manifest rejects
the whole plugin, so a typo here would make Link invisible to every agent
that loads plugins.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core.compile import plan_compile  # noqa: E402
from link_core.frontmatter import parse_frontmatter  # noqa: E402
from link_core.version import LINK_VERSION  # noqa: E402

PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
PLUGIN_FIELDS = {"$schema", "name", "version", "description", "author", "homepage", "repository",
                 "license", "keywords", "extensions"}
PLUGIN_NAME = re.compile(r"^(?!.*(--|\.\.))[a-z0-9](?:[a-z0-9.-]{0,62}[a-z0-9])?$")
SKILL_NAME = re.compile(r"^(?!.*--)[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
SKILL_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}


def assert_valid_skill(test: unittest.TestCase, path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    # Link's own frontmatter reader is forgiving; YAML is not. An unquoted
    # ": " in a value breaks the block, and agents then drop the skill's name
    # and description without a word.
    for line in text.split("---")[1].splitlines():
        value = line.partition(": ")[2].strip()
        if not value.startswith(("\"", "'")):
            test.assertNotIn(": ", value, f"{path}: quote this value: {line}")
            test.assertNotIn(" #", value, f"{path}: quote this value: {line}")
    meta, _ = parse_frontmatter(text)
    test.assertLessEqual(set(meta), SKILL_FIELDS, path)
    test.assertRegex(str(meta.get("name")), SKILL_NAME, path)
    test.assertEqual(meta.get("name"), path.parent.name, f"{path}: name must match its directory")
    description = str(meta.get("description") or "")
    test.assertTrue(1 <= len(description) <= 1024, path)


class AgentPluginManifestTests(unittest.TestCase):
    def test_plugin_json_follows_the_spec(self):
        data = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertLessEqual(set(data), PLUGIN_FIELDS)
        self.assertEqual(data["$schema"], PLUGIN_SCHEMA)
        self.assertRegex(data["name"], PLUGIN_NAME)
        self.assertLessEqual(set(data.get("author", {})), {"name", "email", "url"})
        self.assertTrue(all(isinstance(k, str) for k in data.get("keywords", [])))

    def test_plugin_version_is_the_release_version(self):
        data = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(data["version"], LINK_VERSION)

    def test_mcp_json_starts_the_installed_link_server(self):
        data = json.loads((ROOT / "mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"$schema", "mcpServers"})
        self.assertEqual(data["$schema"], MCP_SCHEMA)
        server = data["mcpServers"]["link"]
        self.assertEqual(server["type"], "stdio")
        self.assertLessEqual(set(server), {"type", "command", "args", "env", "cwd"})
        # A single executable token: no shell strings, no placeholders.
        self.assertRegex(server["command"], r"^[A-Za-z0-9._-]+$")
        scripts = (ROOT / "mcp_package/pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(f'{server["command"]} = "link_mcp.server:main"', scripts)

    def test_bundled_skills_follow_the_agent_skills_spec(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skills), 4)
        for path in skills:
            assert_valid_skill(self, path)


class CompiledSkillsTests(unittest.TestCase):
    def test_procedures_compile_to_valid_shared_skills_by_default(self):
        repo = Path(tempfile.mkdtemp(prefix="link-plugin-test-"))
        record = {
            "name": "release--Steps__FOR Link-v6!", "title": "Release steps", "tldr": "How to cut a release.",
            "memory_type": "procedure", "scope": "project", "visibility": "project", "project": "",
            "status": "active", "review_status": "reviewed", "date_captured": "2026-12-01T00:00:00Z",
            "trigger": "cutting a release", "applies_when": "", "anchors": [],
            "body": "# Release steps\n\n## Memory\n\n1. Run the gate.\n2. Tag.\n",
        }
        plan = plan_compile([record], repo)
        skills = [rel for rel in plan.files if rel.startswith(".agents/skills/")]
        self.assertEqual(len(skills), 1, sorted(plan.files))
        path = repo / skills[0]
        path.parent.mkdir(parents=True)
        path.write_text(plan.files[skills[0]], encoding="utf-8")
        assert_valid_skill(self, path)


if __name__ == "__main__":
    unittest.main()
