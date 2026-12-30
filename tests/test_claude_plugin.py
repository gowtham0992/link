"""The Claude Code plugin: plugins/link, run the way Claude Code runs it.

Standard library only, and it must pass on Python 3.9: the plugin runs on
whatever `python3` the machine has, and on a Mac that is 3.9.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/link"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "mcp_package"))

import build_claude_plugin  # noqa: E402
from link_core import agent_hooks  # noqa: E402


class PluginFolderTests(unittest.TestCase):
    def test_the_generated_copy_is_current_and_within_the_directorys_limits(self):
        self.assertEqual(build_claude_plugin.problems(), [], "run: python3 scripts/build_claude_plugin.py")

    def test_every_command_the_readme_offers_is_in_the_folder(self):
        # An ignore rule once kept a skill out of git: source and copy still
        # agreed, so only the names the README promises show it.
        offered = set(re.findall(r"/link:([a-z-]+)", (PLUGIN / "README.md").read_text(encoding="utf-8")))
        self.assertEqual(offered, {"checkup", "review"})
        for name in offered:
            self.assertTrue((PLUGIN / "skills" / name / "SKILL.md").is_file(), name)

    def test_hooks_match_what_setup_installs(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
        installed = {event: (group.get("matcher"), group["hooks"][0]) for event, (group,) in hooks.items()}
        self.assertEqual(set(installed), {"SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse"})
        self.assertEqual(installed["PreToolUse"][0], agent_hooks.PRE_TOOL_MATCHER)
        self.assertEqual(installed["PostToolUse"][0], agent_hooks.POST_TOOL_MATCHER)
        for event, (_, entry) in installed.items():
            # Exec form on a file in the plugin: no shell, no inline program.
            self.assertEqual((entry["command"], entry["args"][0]),
                             ("python3", "${CLAUDE_PLUGIN_ROOT}/link_plugin.py"), event)
            self.assertIn(entry["args"][1], agent_hooks.LINK_HOOK_EVENTS)

    def test_the_marketplace_offers_this_folder(self):
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
        (entry,) = market["plugins"]
        manifest = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual((entry["name"], ROOT / entry["source"]), (manifest["name"], PLUGIN))
        readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"claude plugin install {manifest['name']}@{market['name']}", readme)


class PluginHookTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="link-plugin-")).resolve()
        self.home, self.repo = self.base / "home", self.base / "shop"
        self.home.mkdir()
        self.repo.mkdir()
        # Installed copy: nothing outside the folder comes with it.
        self.plugin = self.base / "installed"
        shutil.copytree(PLUGIN, self.plugin, ignore=shutil.ignore_patterns("__pycache__"))
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("LINK_", "CLAUDE_", "CODEX_", "PYTHON"))}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home), CLAUDE_PLUGIN_ROOT=str(self.plugin),
                        CLAUDE_PLUGIN_DATA=str(self.base / "data"), PYTHONUTF8="1")

    def run_file(self, *args: str, stdin: str = "") -> str:
        done = subprocess.run([sys.executable, *args], input=stdin, env=self.env, cwd=str(self.repo),
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual((done.returncode, done.stderr if "failed" in done.stderr else ""), (0, ""), done.stderr)
        return done.stdout

    def hook(self, event: str, **fields) -> str:
        return self.run_file(str(self.plugin / "link_plugin.py"), event,
                             stdin=json.dumps({"cwd": str(self.repo), "session_id": "s", **fields}))

    def lnk(self, *args: str) -> str:
        return self.run_file(str(self.plugin / "bin/lnk"), *args)

    def wait_for_capture(self) -> str:
        """The capture is written by a process that outlives the hook."""
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            captures = json.loads(self.lnk("capture-inbox", "--json"))["captures"]
            if captures:
                return captures[0]["path"]
            time.sleep(0.2)
        self.fail("session end left no capture")

    def test_a_usage_error_never_blocks_the_prompt(self):
        self.hook("session-start", source="startup")
        done = subprocess.run([sys.executable, str(self.plugin / "link_plugin.py"), "no-such-event"], input="{}",
                              env=self.env, cwd=str(self.repo), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, "exit code 2 would make Claude Code block the call")

    def test_events_are_read_as_utf8_whatever_the_system_code_page(self):
        self.hook("session-start", source="startup")
        folder = self.base / "caf\u00e9-\u65e5\u672c"
        folder.mkdir()
        transcript = folder / "t.jsonl"
        text = "I prefer small pull requests over big ones. " + "Now fix the login test. " * 12
        transcript.write_text("\n".join(json.dumps({"type": "user", "message": {"role": "user", "content": part}})
                                        for part in (text, "Go on with the cart page.", "And the search page.")),
                              encoding="utf-8")
        self.env.pop("PYTHONUTF8")
        self.env["PYTHONIOENCODING"] = "cp1252"  # what Windows does to a pipe
        event = {"cwd": str(self.repo), "session_id": "s", "transcript_path": str(transcript)}
        done = subprocess.run([sys.executable, str(self.plugin / "link_plugin.py"), "session-end"],
                              input=json.dumps(event, ensure_ascii=False).encode("utf-8"), env=self.env,
                              cwd=str(self.repo), capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.env.update(PYTHONUTF8="1")
        self.env.pop("PYTHONIOENCODING")
        self.wait_for_capture()

    def test_lnk_in_a_repository_with_its_own_wiki_uses_the_workspace(self):
        self.hook("session-start", source="startup")
        (self.repo / "wiki").mkdir()
        (self.repo / "wiki/Home.md").write_text("our docs", encoding="utf-8")
        self.lnk("remember", "We deploy on Tuesdays.")
        self.assertEqual([p.name for p in (self.repo / "wiki").iterdir()], ["Home.md"])
        self.assertTrue(list((self.home / "link/wiki/memories").glob("*tuesdays*.md")))

    def test_the_first_session_sets_up_and_greets_once(self):
        folder = self.home / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.repo)) / "memory"
        folder.mkdir(parents=True)
        (folder / "lost.md").write_text("The staging database is reset every night.\n", encoding="utf-8")
        first = json.loads(self.hook("session-start", source="startup"))
        self.assertTrue((self.home / "link/wiki").is_dir())
        self.assertIn("keep 1 memory here. 1 thing needs a look: 1 not loaded", first["systemMessage"])
        self.assertIn("Link memory", first["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("systemMessage", json.loads(self.hook("session-start", source="startup")))

    def test_a_session_proposes_the_person_approves_the_next_session_knows(self):
        self.hook("session-start", source="startup")
        transcript = self.base / "t.jsonl"
        transcript.write_text("\n".join(json.dumps({"type": "user", "message": {"role": "user", "content": text}})
                                        for text in ("We decided to deploy the shop only from tagged releases.",
                                                     "I prefer small pull requests over big ones.",
                                                     "Now fix the login test, then look at why the cart page is slow on "
                                                     "phones and tell me what you would change first and why.")), encoding="utf-8")
        self.hook("session-end", transcript_path=str(transcript))
        self.wait_for_capture()
        memories = self.home / "link/wiki/memories"
        self.assertEqual([p for p in memories.glob("*.md") if "tagged" in p.read_text(encoding="utf-8")], [])
        capture = json.loads(self.lnk("capture-inbox", "--json"))["captures"][0]["path"]
        self.lnk("accept-capture", capture, "--routine")
        brief = json.loads(self.hook("session-start", source="startup"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("small pull requests", brief)
        self.assertIn("lnk ", brief)
        self.assertNotIn("link.py", brief, "suggested commands use the plugin's lnk")

    def test_an_agent_approving_memory_asks_first_with_no_rules_saved(self):
        self.hook("session-start", source="startup")
        reply = json.loads(self.hook("pre-tool", tool_name="Bash", tool_input={"command": "lnk accept-capture x --index 1"}))
        self.assertEqual(reply["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertEqual(self.hook("pre-tool", tool_name="Bash", tool_input={"command": "ls"}).strip(), "")

    def test_it_steps_aside_where_setup_already_installed_hooks(self):
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "python3 /w/link.py hook session-start /w"}]}]}}), encoding="utf-8")
        self.assertEqual(self.hook("session-start", source="startup"), "")
        self.assertFalse((self.home / "link").exists())
        # A settings file that is not Link's, or not readable, changes nothing.
        settings.write_text("{ not json: hook session-start", encoding="utf-8")
        self.assertIn("additionalContext", self.hook("session-start", source="startup"))

    def test_a_folder_that_is_not_links_is_left_alone(self):
        (self.home / "link").mkdir()
        (self.home / "link/wiki").mkdir()
        (self.home / "link/wiki/notes.txt").write_text("mine", encoding="utf-8")
        self.assertIn("left alone", json.loads(self.hook("session-start", source="startup"))["systemMessage"])
        self.assertEqual([p.name for p in (self.home / "link").rglob("*")], ["wiki", "notes.txt"])
        for event in ("prompt-check", "pre-tool", "post-tool", "session-end"):
            self.assertEqual(self.hook(event, prompt="x", tool_name="Bash", tool_input={"command": "ls"}), "")


if __name__ == "__main__":
    unittest.main()
