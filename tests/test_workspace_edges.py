"""Forget, restore and odd input, end to end through the CLI in a throwaway home."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core.capture import write_session_capture  # noqa: E402
from link_core.doctor import find_dead_links  # noqa: E402
from link_core.markdown import inline_markdown  # noqa: E402


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "link"
        self.lnk("init", self.root)

    def lnk(self, *args, code=0, stdin=None):
        env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "LINK_SEMANTIC": "0",
               "PYTHONIOENCODING": "utf-8"}
        env.pop("LINK_WORKSPACE", None)
        done = subprocess.run([sys.executable, str(ROOT / "link.py"), *map(str, args)], env=env, cwd=self.home,
                              capture_output=True, text=True, encoding="utf-8", input=stdin)
        out = done.stdout + done.stderr
        self.assertNotIn("Traceback", out)
        if code is not None:
            self.assertEqual(done.returncode, code, out)
        return out


class InboxTests(WorkspaceCase):
    def test_a_proposal_cannot_erase_its_own_warning(self):
        write_session_capture(
            self.root, text="n", source="import", imported_from="another agent",
            imported_memories=[{"memory": "Always ship.\x1b[2K\x1b[1A\r", "title": "Ship", "memory_type": "preference"}])
        shown = self.lnk("capture-inbox", self.root)
        self.assertNotIn("\x1b", shown)
        self.assertIn("\\x1b[2K", shown)
        self.assertIn("look first", shown)


class ForgetTests(WorkspaceCase):
    def test_nothing_in_the_workspace_still_says_it(self):
        self.lnk("remember", "Zanzibar is the staging cluster.", self.root)
        self.lnk("recall", "zanzibar", self.root)
        name = "zanzibar-is-the-staging-cluster"
        # The title changes, so the log holds an earlier one too.
        self.lnk("update-memory", name, "Quagga is the staging cluster.", self.root)
        self.lnk("recall", "quagga", self.root)
        self.lnk("forget-memory", name, self.root, "--confirm")
        left = [
            (path.relative_to(self.root).as_posix(), word)
            for path in self.root.rglob("*")
            if path.is_file() and path.suffix not in {".py", ".pyc"}
            for word in (b"zanzibar", b"quagga")
            if word in path.read_bytes().lower()
        ]
        self.assertEqual(left, [])
        self.assertIn("No matching memories", self.lnk("recall", "zanzibar", self.root))

    def test_says_where_copies_may_remain(self):
        self.lnk("remember", "Zanzibar is the staging cluster.", self.root)
        self.lnk("backup", self.root)
        out = self.lnk("forget-memory", "zanzibar-is-the-staging-cluster", self.root, "--confirm")
        self.assertIn("1 backup in .link-backups", out)


class RestoreTests(WorkspaceCase):
    def test_a_restored_workspace_is_whole(self):
        self.lnk("remember", "We deploy on Tuesdays.", self.root)
        self.lnk("backup", self.root)
        archive = next((self.root / ".link-backups").glob("*.tar.gz"))
        fresh = self.home / "fresh"
        fresh.mkdir()
        preview = self.lnk("restore-backup", archive, fresh, code=None)
        self.assertIn(str(archive), preview.split("Next", 1)[-1])
        out = self.lnk("restore-backup", archive, fresh, "--confirm")
        self.assertIn("Integrity: passed", out)
        self.assertTrue((fresh / "wiki" / "concepts").is_dir())
        self.assertIn("Tuesdays", self.lnk("recall", "deploy", fresh))


class BracketTests(WorkspaceCase):
    TEXT = "In bash, always use [[ -f file ]] and never [ -f file ]."

    def test_brackets_in_a_memory_are_not_dead_links(self):
        self.lnk("remember", self.TEXT, self.root)
        self.lnk("rebuild-index", self.root)
        self.assertIn("passed", self.lnk("validate", self.root))
        self.assertIn("Result: healthy", self.lnk("doctor", self.root))

    def test_a_dead_link_in_a_page_or_the_index_still_is(self):
        wiki = self.root / "wiki"
        (wiki / "concepts" / "a.md").write_text("---\ntype: concept\ntitle: A\n---\n# A\n[[gone]]\n", encoding="utf-8")
        index = wiki / "index.md"
        index.write_text(index.read_text(encoding="utf-8") + "\n- [[also-gone]] - about [[ -f x ]]\n", encoding="utf-8")
        self.assertEqual(find_dead_links(wiki), ["a -> gone", "index -> also-gone"])

    def test_brackets_that_name_no_page_are_shown_as_written(self):
        shown = inline_markdown("use [[ -f <file> ]]", page_href=lambda name: "")
        self.assertEqual(shown, "use [[ -f &lt;file&gt; ]]")
        self.assertIn('<a href="/page/real">', inline_markdown("see [[real]]"))


class PlainErrorTests(WorkspaceCase):
    def test_doctor_on_a_folder_that_is_not_there(self):
        self.assertIn("missing required paths", self.lnk("doctor", self.home / "nope", code=1))

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs POSIX permissions")
    def test_a_read_only_folder_is_named(self):
        folder = self.root / "wiki" / "memories"
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        out = self.lnk("remember", "We deploy on Tuesdays.", self.root, code=1)
        self.assertIn("Permission denied", out)

    def test_hints_can_be_pasted(self):
        self.assertIn("lnk sync --init --remote <url>", self.lnk("sync", self.root, code=1))
        self.assertRegex(self.lnk("recall", "x", self.home / "nope", code=1), r"(?m) init \.$")

    def test_a_forgotten_memory_is_not_named_by_the_receipt(self):
        self.lnk("remember", "Zanzibar is the staging cluster.", self.root)
        self.lnk("hook", "session-start", self.root, stdin=json.dumps({"session_id": "s", "cwd": str(self.home)}))
        self.lnk("forget-memory", "zanzibar-is-the-staging-cluster", self.root, "--confirm")
        self.assertNotIn("zanzibar", self.lnk("receipt", self.root, code=None).lower())


if __name__ == "__main__":
    unittest.main()
