"""OpenCode: Link's MCP entry, its plugin (OpenCode's hooks), and its sessions for the quote check."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core import mcp_connect  # noqa: E402
from link_core.agent_hooks import build_agent_hooks_payload, hooks_write_problems, remove_link_hooks  # noqa: E402
from link_core.opencode_plugin import is_link_plugin, plugin_commands, plugin_source  # noqa: E402
from link_core.tool_events import can_ask, render_reply, tool_calls  # noqa: E402
from link_core.transcripts import DatabaseSession, session_transcripts, user_turns  # noqa: E402

USER_CONFIG = """{
  "$schema": "https://opencode.ai/config.json",
  // the person's own server
  "mcp": {
    "pencil": {"type": "local", "command": ["pencil"], "enabled": true}
  }
}
"""


class OpenCodeCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="link-opencode-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.config_home = self.home / "config"
        self.data_home = self.home / "data"
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config_home), "XDG_DATA_HOME": str(self.data_home)})
        env.start()
        self.addCleanup(env.stop)
        self.opencode = self.config_home / "opencode"
        self.opencode.mkdir(parents=True)


class McpTests(OpenCodeCase):
    def connect(self, config_path=None, write=True):
        return mcp_connect.build_mcp_connect_payload(
            target=self.home / "link", wiki_dir=self.home / "link" / "wiki", agent="opencode", expected_version="x",
            init_command=["lnk", "init"], python_cmd="python3", default_python="python3", config_path=config_path,
            write=write, runtime_check=lambda python, version, provision: {"ready": True, "python": python})

    def test_connect_adds_link_beside_the_persons_servers_and_disconnect_takes_only_it_away(self):
        path = self.opencode / "opencode.jsonc"
        path.write_text(USER_CONFIG, encoding="utf-8")
        payload = self.connect()
        self.assertTrue(payload["write"]["ok"], payload["write"])
        self.assertEqual(Path(str(payload["config_path"])), path)  # the .jsonc the person has, not a new .json
        text = path.read_text(encoding="utf-8")
        self.assertIn("// the person's own server", text)
        config = mcp_connect._jsonc_loads(text)
        self.assertEqual(config["mcp"]["pencil"]["command"], ["pencil"])
        self.assertEqual(config["mcp"]["link"], {"type": "local", "command": [
            "python3", "-m", "link_mcp", "--wiki", str(self.home / "link" / "wiki"), "--surface", "slim"]})
        read = mcp_connect.read_agent_link_server("opencode")
        self.assertTrue(read["configured"])
        self.assertEqual(read["python"], "python3")
        self.assertEqual(read["wiki"], str(self.home / "link" / "wiki"))
        self.assertTrue(mcp_connect.build_disconnect_payload("opencode", write=True)["ok"])
        self.assertEqual(path.read_text(encoding="utf-8"), USER_CONFIG)

    def test_opencode_is_detected_by_its_config_folder(self):
        self.assertIn("opencode", mcp_connect.detect_installed_agents(home=self.home))
        shutil.rmtree(self.opencode)
        self.assertNotIn("opencode", mcp_connect.detect_installed_agents(home=self.home))


class PluginFileTests(OpenCodeCase):
    def install(self, write=True):
        return build_agent_hooks_payload(target=self.home / "link", agent="opencode", runtime_script=ROOT / "link.py",
                                         python_cmd=sys.executable, write=write)

    def test_install_writes_the_plugin_and_disconnect_deletes_it(self):
        payload = self.install()
        path = self.opencode / "plugins" / "link.js"
        self.assertTrue(payload["write"]["ok"], payload["write"])
        self.assertEqual(Path(str(payload["settings_path"])), path)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(is_link_plugin(text))
        self.assertIn('"session-start"', text)
        self.assertIn(json.dumps(str(ROOT / "link_hook.py")), text)  # tool hooks use the fast entry point
        self.assertTrue(self.install()["write"]["ok"])  # rewriting its own file is fine
        self.assertEqual(remove_link_hooks(path, "opencode", write=True)["removed"], True)
        self.assertFalse(path.exists())

    def test_a_plugin_of_the_same_name_that_link_did_not_write_is_left_alone(self):
        path = self.opencode / "plugins" / "link.js"
        path.parent.mkdir(parents=True)
        path.write_text("export const Mine = async () => ({})\n", encoding="utf-8")
        self.assertTrue(hooks_write_problems("opencode"))
        self.assertFalse(self.install()["write"]["ok"])
        result = remove_link_hooks(path, "opencode", write=True)
        self.assertFalse(result["removed"])
        self.assertIn("not written by Link", str(result.get("error")))
        self.assertEqual(path.read_text(encoding="utf-8"), "export const Mine = async () => ({})\n")


class ToolCallTests(unittest.TestCase):
    def test_opencode_tool_calls_are_read(self):
        def calls(tool, args):
            return tool_calls({"tool_name": tool, "tool_input": args})

        self.assertEqual(calls("bash", {"command": "git push", "description": "push"}), [("command", "git push")])
        self.assertEqual(calls("read", {"filePath": "/r/a.py"}), [("read", "/r/a.py")])
        self.assertEqual(calls("edit", {"filePath": "/r/a.py", "oldString": "1", "newString": "2"}),
                         [("write", "/r/a.py")])
        patch_text = "*** Begin Patch\n*** Update File: src/a.py\n@@\n-x\n+y\n*** End Patch"
        self.assertEqual(calls("apply_patch", {"patchText": patch_text}), [("write", "src/a.py")])

    def test_a_held_call_is_answered_as_a_block_the_plugin_throws_on(self):
        self.assertFalse(can_ask("opencode", {}))
        reply = render_reply({"decision": "deny", "reason": "held"}, "opencode", {})
        self.assertEqual(json.loads(reply.stdout), {"decision": "deny", "reason": "held"})
        self.assertEqual(render_reply(None, "opencode", {}).stdout, "")


def make_database(path):
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, directory TEXT, time_updated INTEGER);
        CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, data TEXT);
        CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, time_created INTEGER, data TEXT);
    """)
    return connection


class SessionTests(OpenCodeCase):
    def setUp(self):
        super().setUp()
        self.database = self.data_home / "opencode" / "opencode.db"
        self.database.parent.mkdir(parents=True)
        self.work = self.home / "work"
        self.work.mkdir()
        self.clock = 0

    def add(self, session, role, *parts, parent=None, directory=None, age=0.0):
        import time

        connection = make_database(self.database) if not self.database.exists() else sqlite3.connect(self.database)
        with connection:
            updated = int((time.time() - age) * 1000)
            connection.execute("INSERT OR REPLACE INTO session VALUES (?, ?, ?, ?)",
                               (session, parent, str(directory or self.work), updated))
            self.clock += 1
            message = f"msg{self.clock}"
            connection.execute("INSERT INTO message VALUES (?, ?, ?)", (message, session, json.dumps({"role": role})))
            for index, part in enumerate(parts):
                connection.execute("INSERT INTO part VALUES (?, ?, ?, ?, ?)", (
                    f"{message}-{index}", message, session, self.clock, json.dumps(part)))
        connection.close()

    def test_only_what_the_person_typed_counts(self):
        self.add("ses_main0001", "user", {"type": "text", "text": "dont use pip here, use uv"},
                 {"type": "text", "text": "Called the Read tool: secret", "synthetic": True})
        self.add("ses_main0001", "assistant", {"type": "text", "text": "use poetry always"})
        self.add("ses_child001", "user", {"type": "text", "text": "a task the agent wrote"}, parent="ses_main0001")
        self.assertEqual(list(user_turns(DatabaseSession(self.database, "ses_main0001"))),
                         ["dont use pip here, use uv"])
        self.assertEqual(list(user_turns(DatabaseSession(self.database, "ses_child001"))), [])

    def test_one_damaged_row_does_not_hide_the_rest(self):
        self.add("ses_main0001", "user", {"type": "text", "text": "use uv here"})
        self.add("ses_main0001", "user", {"type": "text", "text": "and pytest"})
        with sqlite3.connect(self.database) as connection:
            connection.execute("INSERT INTO part VALUES ('bad', 'msg1', 'ses_main0001', 0, '{half')")
        connection.close()
        self.assertEqual(list(user_turns(DatabaseSession(self.database, "ses_main0001"))), ["use uv here", "and pytest"])

    def test_the_plugins_session_id_finds_this_session_and_the_folder_finds_recent_ones(self):
        self.add("ses_main0001", "user", {"type": "text", "text": "hello"})
        self.add("ses_older001", "user", {"type": "text", "text": "earlier"})
        self.add("ses_elsewh01", "user", {"type": "text", "text": "elsewhere"}, directory=self.home)
        self.add("ses_stale001", "user", {"type": "text", "text": "long ago"}, age=3 * 86400)
        env = {"OPENCODE_SESSION_ID": "ses_main0001", "XDG_DATA_HOME": str(self.data_home)}
        own, recent = session_transcripts(self.work, env=env, home=self.home)
        self.assertEqual(own, [DatabaseSession(self.database, "ses_main0001")])
        self.assertEqual(recent, [DatabaseSession(self.database, "ses_older001")])
        for bad in ("../../etc", "ses_unknown01"):
            self.assertEqual(session_transcripts(self.work, env={**env, "OPENCODE_SESSION_ID": bad},
                                                 home=self.home)[0], [])

    @unittest.skipIf(sys.platform == "win32", "symlinks need a privilege on Windows")
    def test_a_session_opened_through_a_symlink_is_in_that_folder(self):
        other = self.home / "shortcut"
        other.symlink_to(self.work)
        self.add("ses_main0001", "user", {"type": "text", "text": "hello"}, directory=other)
        for cwd in (self.work, other):
            self.assertEqual(session_transcripts(cwd, env={"XDG_DATA_HOME": str(self.data_home)}, home=self.home)[1],
                             [DatabaseSession(self.database, "ses_main0001")])

    def test_a_missing_or_broken_database_is_no_sessions(self):
        env = {"OPENCODE_SESSION_ID": "ses_main0001", "XDG_DATA_HOME": str(self.data_home)}
        self.assertEqual(session_transcripts(self.work, env=env, home=self.home), ([], []))
        self.database.write_text("not a database", encoding="utf-8")
        self.assertEqual(session_transcripts(self.work, env=env, home=self.home), ([], []))
        self.assertEqual(list(user_turns(DatabaseSession(self.database, "ses_main0001"))), [])


class SessionStartTests(unittest.TestCase):
    def test_opencode_gets_the_brief_and_the_instructions_apart(self):
        with tempfile.TemporaryDirectory(prefix="link-opencode-") as temp:
            root = Path(temp) / "link"
            run = [sys.executable, str(ROOT / "link.py")]
            subprocess.run(run + ["init", str(root)], capture_output=True, check=True)
            done = subprocess.run(run + ["hook", "session-start", str(root), "--emit", "opencode"], input="{}",
                                  capture_output=True, text=True, encoding="utf-8", check=True)
            start = json.loads(done.stdout)
            self.assertIn("Link", start["brief"])
            self.assertTrue(start["instructions"].startswith("## Link"))


class HarnessTests(unittest.TestCase):
    def test_the_live_harness_reads_opencodes_json_events(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from eval_live_suggestions import opencode_read

        stdout = "\n".join(json.dumps(event) for event in (
            {"type": "step_start", "sessionID": "ses_abc12345", "part": {}},
            {"type": "tool_use", "sessionID": "ses_abc12345", "part": {"state": {"status": "completed",
                                                                                 "output": "Suggested: x"}}},
            {"type": "tool_use", "sessionID": "ses_abc12345", "part": {"state": {"status": "error",
                                                                                 "error": "Not suggested: y"}}},
            {"type": "text", "sessionID": "ses_abc12345", "part": {"text": "Done."}},
        )) + "\nnot json\n"
        self.assertEqual(opencode_read(stdout), ("Done.", "Suggested: x\nNot suggested: y", "ses_abc12345"))


FAKE_LINK = r"""
import json, sys
event, payload = sys.argv[2], json.loads(sys.stdin.read() or "{}")
if event == "session-start":
    if payload["session_id"] in ("late", "never"):  # the first try fails; "never" fails every time
        import pathlib
        log = pathlib.Path(__file__).with_name(payload["session_id"])
        log.write_text((log.read_text() if log.exists() else "") + "x")
        if payload["session_id"] == "never" or log.read_text() == "x":
            sys.exit(1)
        sys.stdout.buffer.write(b'{"brief": "caf\xc3'); sys.stdout.flush()
        import time; time.sleep(0.2)
        sys.stdout.buffer.write(b'\xa9"}'); sys.exit(0)
    print(json.dumps({"brief": "BRIEF " + payload["session_id"], "instructions": "## Link — Local Agent Memory\nRULES"}))
elif event == "prompt-check" and "uv" in payload["prompt"]:
    print("REMIND")
elif event == "pre-tool" and "--force" in payload["tool_input"].get("command", ""):
    print(json.dumps({"decision": "deny", "reason": "held: ask the person"}))
elif event == "post-tool" and payload["tool_input"].get("filePath") == "a.py":
    print(json.dumps({"hookSpecificOutput": {"additionalContext": "MEMORY for a.py"}}))
"""

DRIVER = r"""
const { LinkMemory } = await import(process.argv[2])
const hooks = await LinkMemory({ directory: "/work" })
const out = {}
const system = async (session, base) => {
  const o = { system: [...base] }
  await hooks["experimental.chat.system.transform"]({ sessionID: session }, o)
  return o.system
}
const turn = (session) => hooks["experimental.chat.messages.transform"]({}, { messages: [{ info: { sessionID: session }, parts: [] }] })
await hooks["chat.message"]({ sessionID: "s1" }, { message: {}, parts: [
  { type: "text", text: "use uv, not pip" }, { type: "text", text: "file contents", synthetic: true }] })
out.title = await system("s1", ["You are a title generator."])
await turn("s1"); out.first = await system("s1", ["You are opencode."])
await turn("s1"); out.second = await system("s1", ["You are opencode."])
await turn("s2"); out.withSection = await system("s2", ["## Link — Local Agent Memory\nalready here"])
try { await hooks["tool.execute.before"]({ tool: "bash", sessionID: "s1" }, { args: { command: "git push --force" } }); out.blocked = null }
catch (error) { out.blocked = error.message }
await hooks["tool.execute.before"]({ tool: "bash", sessionID: "s1" }, { args: { command: "ls" } })
out.late = []
for (const session of ["late", "late", "late", "never", "never", "never"]) { await turn(session); out.late.push((await system(session, []))[0] || "") }
const read = { output: "x = 1" }
await hooks["tool.execute.after"]({ tool: "read", sessionID: "s1", args: { filePath: "a.py" } }, read)
out.read = read.output
const env = { env: {} }
await hooks["shell.env"]({ sessionID: "s1", cwd: "/work" }, env)
out.env = env.env
console.log(JSON.stringify(out))
"""


@unittest.skipUnless(shutil.which("node"), "needs node to run the OpenCode plugin")
class PluginBehaviourTests(unittest.TestCase):
    def test_the_plugin_turns_links_answers_into_opencodes(self):
        with tempfile.TemporaryDirectory(prefix="link-opencode-") as temp:
            folder = Path(temp)
            (folder / "fake_link.py").write_text(FAKE_LINK, encoding="utf-8")
            commands = plugin_commands(sys.executable, folder / "fake_link.py", None, folder)
            (folder / "link.mjs").write_text(plugin_source(commands), encoding="utf-8")
            (folder / "driver.mjs").write_text(DRIVER, encoding="utf-8")
            done = subprocess.run(["node", str(folder / "driver.mjs"), (folder / "link.mjs").as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            out = json.loads(done.stdout)
            tries = (folder / "never").read_text(encoding="utf-8")
        self.assertEqual(out["title"], ["You are a title generator."])  # nothing spent on the title
        self.assertEqual(out["first"], ["You are opencode.", "## Link — Local Agent Memory\nRULES", "BRIEF s1", "REMIND"])
        self.assertEqual(out["second"], ["You are opencode.", "## Link — Local Agent Memory\nRULES", "BRIEF s1"])
        self.assertEqual(out["withSection"], ["## Link — Local Agent Memory\nalready here", "BRIEF s2"])
        self.assertEqual(out["blocked"], "held: ask the person")
        # A brief that failed is asked for once more, not on every turn; a letter split across chunks stays whole.
        self.assertEqual(out["late"], ["", "café", "café", "", "", ""])
        self.assertEqual(tries, "xx")
        self.assertEqual(out["read"], "x = 1\n\nMEMORY for a.py")
        self.assertEqual(out["env"], {"OPENCODE_SESSION_ID": "s1"})


if __name__ == "__main__":
    unittest.main()
