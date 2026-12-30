"""claude-mem: what `lnk import claude-mem` brings home and what `lnk checkup` reports.

claude-mem keeps a model's observations about the work, and the raw input
and output of tool calls, in its own SQLite database. Link imports the
observations claude-mem types as decisions, one proposal each, and the
checkup says where that store holds a secret. Its database is never written.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core.checkup import render_checkup_text, run_checkup  # noqa: E402
from link_core.importers import ImportError_, collect_import_units  # noqa: E402

TOKEN = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3i2"
# The columns claude-mem 17 reads and writes (a subset; the rows are invented).
SCHEMA = """
CREATE TABLE sdk_sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, content_session_id TEXT NOT NULL,
  memory_session_id TEXT UNIQUE, project TEXT NOT NULL, started_at TEXT NOT NULL, started_at_epoch INTEGER NOT NULL);
CREATE TABLE observations (id INTEGER PRIMARY KEY AUTOINCREMENT, memory_session_id TEXT NOT NULL,
  project TEXT NOT NULL, text TEXT, type TEXT NOT NULL, title TEXT, subtitle TEXT, facts TEXT, narrative TEXT,
  concepts TEXT, files_read TEXT, files_modified TEXT, created_at TEXT NOT NULL, created_at_epoch INTEGER NOT NULL,
  content_hash TEXT);
CREATE TABLE tool_uses (id INTEGER PRIMARY KEY AUTOINCREMENT, tool_use_id TEXT, content_session_id TEXT,
  project TEXT, tool_name TEXT, tool_input TEXT, tool_response TEXT, created_at TEXT, created_at_epoch INTEGER);
"""
OBSERVATIONS = [
    ("shop", "decision", "Deploy only tagged releases",
     "The team decided the shop deploys only from tagged releases, never from main.",
     ["Tags are cut by the release script", "Hotfixes get a patch tag too"], "h1"),
    ("shop/feature-cart", "decision", "Cart totals in cents",
     "Cart totals are kept as integer cents to avoid rounding errors.", [], "h2"),
    ("shop", "discovery", "Login handler location", "The login handler lives in src/auth.py.", [], "h3"),
    ("billing", "decision", "Invoices are immutable", "Invoices are never edited after they are issued.", [], "h4"),
]


def make_store(home: Path, observations=OBSERVATIONS, tools=()) -> Path:
    database = home / ".claude-mem" / "claude-mem.db"
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.executescript(SCHEMA)
    for number, (project, kind, title, narrative, facts, digest) in enumerate(observations, start=1):
        connection.execute(
            "INSERT INTO observations (memory_session_id, project, type, title, narrative, facts, created_at,"
            " created_at_epoch, content_hash) VALUES ('m', ?, ?, ?, ?, ?, ?, ?, ?)",
            (project, kind, title, narrative, json.dumps(facts), f"2026-11-0{number}T10:00:00Z", number, digest))
    for project, name, given, output in tools:
        connection.execute("INSERT INTO tool_uses (project, tool_name, tool_input, tool_response, created_at)"
                           " VALUES (?, ?, ?, ?, '2026-12-01T09:00:00Z')", (project, name, given, output))
    connection.commit()
    connection.close()
    return database


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="link-claude-mem-")
        self.home = Path(self.temp.name).resolve()
        patcher = patch.dict(os.environ, {"CLAUDE_MEM_DATA_DIR": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_no_store_means_nothing_to_import(self):
        self.assertEqual(collect_import_units("claude-mem", home=self.home), [])

    def test_only_decisions_come_home_one_whole_proposal_each(self):
        make_store(self.home)
        [unit] = collect_import_units("claude-mem", home=self.home)
        records = unit["records"]
        self.assertEqual([(r["title"], r["project"], r["memory_type"]) for r in records], [
            ("Deploy only tagged releases", "shop", "decision"), ("Cart totals in cents", "shop", "decision"),
            ("Invoices are immutable", "billing", "decision")])
        self.assertEqual(records[0]["memory"], "The team decided the shop deploys only from tagged releases, never "
                         "from main.\n\n- Tags are cut by the release script\n\n- Hotfixes get a patch tag too")
        self.assertEqual((records[0]["origin"], records[0]["revision"]), ("claude-mem:1", "h1"))

    def test_reading_never_writes_the_store(self):
        database = make_store(self.home)
        before = database.read_bytes()
        collect_import_units("claude-mem", home=self.home)
        run_checkup(self.home, home=self.home)
        self.assertEqual(database.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in database.parent.iterdir()), ["claude-mem.db"])

    def test_the_data_folder_claude_mem_was_told_to_use_is_read(self):
        make_store(self.home)
        moved = self.home / "elsewhere"
        (self.home / ".claude-mem").rename(moved)
        self.assertEqual(collect_import_units("claude-mem", home=self.home), [])
        with patch.dict(os.environ, {"CLAUDE_MEM_DATA_DIR": str(moved)}):
            self.assertEqual(len(collect_import_units("claude-mem", home=self.home)[0]["records"]), 3)

    def test_a_layout_link_does_not_know_is_refused_not_guessed(self):
        database = self.home / ".claude-mem" / "claude-mem.db"
        database.parent.mkdir()
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE observations (id INTEGER, body TEXT)")
        connection.commit()
        connection.close()
        with self.assertRaises(ImportError_):
            collect_import_units("claude-mem", home=self.home)
        report = run_checkup(self.home, home=self.home)
        self.assertEqual(report["findings"], [])
        # Not read is not the same as nothing to see.
        self.assertIn("a layout Link does not recognise", render_checkup_text(report, home=self.home))


class CheckupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="link-claude-mem-checkup-")
        base = Path(self.temp.name).resolve()
        self.home, self.repo = base / "home", base / "shop"
        self.repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        clean = {k: v for k, v in os.environ.items() if k not in {"CLAUDE_CONFIG_DIR", "CODEX_HOME", "CLAUDE_MEM_DATA_DIR"}}
        patcher = patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_it_counts_this_projects_observations_and_finds_secrets_without_showing_them(self):
        make_store(self.home, tools=[
            ("shop", "Bash", '{"command": "env"}', f"PATH=/usr/bin\nGITHUB_TOKEN={TOKEN}\n"),
            ("billing", "Bash", '{"command": "env"}', f"GITHUB_TOKEN={TOKEN}\n"),
            ("shop", "Read", '{"file_path": "README.md"}', "# Shop\n")])
        report = run_checkup(self.repo, home=self.home)
        [source] = report["sources"]
        self.assertEqual((source["agent"], source["count"], source["decisions"]), ("claude-mem", 3, 2))
        [secret] = report["findings"]
        self.assertEqual(secret["kind"], "secret")
        self.assertIn("the recorded response of a Bash call on 2026-12-01", secret["reason"])
        text = render_checkup_text(report, home=self.home)
        self.assertNotIn(TOKEN, json.dumps(report) + text)
        self.assertIn("lnk import claude-mem", text)
        self.assertIn("no memory of their own here yet, but claude-mem keeps 3 observations", text)
        # Every project when asked: the billing call is found too.
        self.assertEqual(len(run_checkup(self.repo, home=self.home, every_project=True)["findings"]), 2)

    def test_a_secret_in_an_observation_is_found_too(self):
        rows = [("shop", "discovery", "CI token", f"The CI token is {TOKEN}.", [], "h9")]
        make_store(self.home, observations=rows)
        [secret] = run_checkup(self.repo, home=self.home)["findings"]
        self.assertIn("observation 1 (narrative)", secret["reason"])


class ImportFlowTests(unittest.TestCase):
    """Import, accept, and notice when claude-mem changes what it holds."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="link-claude-mem-flow-")
        base = Path(self.temp.name)
        self.home = base / "home"
        self.home.mkdir()
        self.target = base / "link"
        self.env = {k: v for k, v in os.environ.items() if k not in {"CODEX_HOME", "CLAUDE_MEM_DATA_DIR"}}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home))
        self.link("init", str(self.target))

    def tearDown(self):
        self.temp.cleanup()

    def link(self, *args: str, code: int = 0) -> str:
        result = subprocess.run([sys.executable, str(ROOT / "link.py"), *args],
                                capture_output=True, text=True, env=self.env, timeout=120)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout

    def test_import_accept_then_claude_mem_changes_its_record(self):
        database = make_store(self.home)
        self.assertIn("3 candidate", self.link("import", "claude-mem", str(self.target)))
        self.assertFalse(list((self.target / "wiki/memories").glob("*.md")), "import never saves by itself")
        [capture] = json.loads(self.link("capture-inbox", str(self.target), "--json"))["captures"]
        self.link("accept-capture", capture["path"], str(self.target), "--all")
        page = (self.target / "wiki/memories/deploy-only-tagged-releases.md").read_text(encoding="utf-8")
        self.assertIn('project: "shop"', page)
        self.assertIn('origin: "claude-mem:1"', page)
        self.assertIn("nothing new", self.link("import", "claude-mem", str(self.target)))

        connection = sqlite3.connect(database)
        connection.execute("UPDATE observations SET narrative = 'The shop deploys from main.', content_hash = 'h1b'"
                           " WHERE id = 1")
        connection.execute("DELETE FROM observations WHERE id = 4")
        connection.commit()
        connection.close()
        report = json.loads(self.link("stale", str(self.target), "--imports", "--json", code=1))
        self.assertEqual(sorted(item["kind"] for item in report["findings"]), ["origin_removed", "origin_revised"])
        self.assertIn("deploys from main", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
