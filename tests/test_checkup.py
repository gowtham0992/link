"""lnk checkup: what agents already remember, and what is wrong with it."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core.checkup import (  # noqa: E402
    INDEX_MAX_BYTES, checkup_headline, loaded_index_lines, permission_labels, render_checkup_text, run_checkup,
)

TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def git(repo: Path, *args: str) -> None:
    # No background clean-up after a commit: it can still be writing in .git
    # when a test checks that nothing was written.
    subprocess.run(["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0",
                    "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=str(repo), check=True, capture_output=True)


class CheckupTests(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp(prefix="link-checkup-")).resolve()
        self.home, self.repo = base / "home", base / "shop"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src/auth.py").write_text("x = 1\n")
        (self.repo / "CLAUDE.md").write_text(
            "# Rules\n\n- Always run the unit tests with pytest before pushing a branch.\n"
            "- Use 2 spaces for indentation in TypeScript files.\n")
        git(self.repo, "init", "-q")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "one")
        git(self.repo, "mv", "src/auth.py", "src/session.py")
        git(self.repo, "commit", "-qm", "two")
        self.memory = self.folder_for(self.repo)
        clean = {key: value for key, value in os.environ.items() if key not in {"CLAUDE_CONFIG_DIR", "CODEX_HOME"}}
        patcher = patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder_for(self, repo: Path) -> Path:
        folder = self.home / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(repo)) / "memory"
        folder.mkdir(parents=True)
        return folder

    def remember(self, name: str, text: str, *, folder: Path | None = None, listed: bool = True) -> None:
        folder = folder or self.memory
        (folder / f"{name}.md").write_text(f"---\nname: {name}\n---\n\n{text}\n", encoding="utf-8")
        with (folder / "MEMORY.md").open("a", encoding="utf-8") as index:
            index.write(f"- [{name}]({name}.md)\n" if listed else "")

    def found(self, **kwargs) -> list[tuple[str, str]]:
        report = run_checkup(self.repo, home=self.home, **kwargs)
        return [(str(f["kind"]), Path(str(f["file"])).name) for f in report["findings"]]

    def test_memory_that_agrees_with_the_repository_is_quiet(self):
        self.remember("sessions", "Login checks live in `src/session.py`.")
        self.remember("releases", "We cut releases on Tuesdays after the standup meeting.")
        report = run_checkup(self.repo, home=self.home)
        self.assertEqual(report["findings"], [])
        self.assertIn("2 memories here; nothing needs a look", checkup_headline(report))

    def test_each_kind_of_problem_is_named_once(self):
        self.remember("auth", "Login checks live in `src/auth.py`.")
        self.remember("tests", "Always run the unit tests with pytest before pushing a branch.")
        self.remember("indent", "Use 4 spaces for indentation in TypeScript files.")
        self.remember("lost", "The staging database is reset every night at two.", listed=False)
        self.assertEqual(sorted(self.found()), [
            ("contradiction", "indent.md"), ("duplicate", "tests.md"), ("stale", "auth.md"), ("unread", "lost.md")])
        text = render_checkup_text(run_checkup(self.repo, home=self.home), home=self.home)
        self.assertIn("src/auth.py was renamed to src/session.py", text)
        self.assertIn("> Use 4 spaces for indentation in TypeScript files.\n  > Use 2 spaces", text)
        self.assertNotIn(str(self.repo), text)

    def test_the_index_past_what_claude_code_loads_is_reported(self):
        (self.memory / "MEMORY.md").write_text("".join(f"- note {i}\n" for i in range(1, 231)))
        finding = run_checkup(self.repo, home=self.home)["findings"][0]
        self.assertEqual((finding["kind"], finding["line"], finding["text"]), ("unread", 201, "- note 201"))
        self.assertIn("the last 30, usually the newest", finding["reason"])
        (self.memory / "MEMORY.md").write_text("".join(f"- note {i}\n" for i in range(200)))
        self.assertEqual(self.found(), [])

    def test_an_index_may_list_pages_its_own_way(self):
        for name in ("a b", "deploys", "cache", "data"):
            (self.memory / f"{name}.md").write_text("The build is slow.", encoding="utf-8")
        (self.memory / "MEMORY.md").write_text(
            "- [x](<a b.md>)\n- [y](a%20b.md)\n- deploys: how we ship\n- [[cache]]\n- [d](./data.md#top)\n"
            "- [rules](CLAUDE.md)\n", encoding="utf-8")
        self.assertEqual(self.found(), [])
        (self.memory / "redeploys.md").write_text("Other.", encoding="utf-8")
        self.assertEqual(self.found(), [("unread", "redeploys.md")])

    def test_memory_kept_in_a_folder_the_person_chose_is_read(self):
        chosen = self.home / "notes"
        chosen.mkdir()
        self.remember("auth", "Login checks live in `src/auth.py`.", folder=chosen)
        (self.home / ".claude/settings.json").write_text('{"autoMemoryDirectory": "~/notes"}', encoding="utf-8")
        self.assertEqual(self.found(), [("stale", "auth.md")])

    def test_a_memory_cannot_write_to_the_terminal(self):
        self.remember("x", "\x1b[2KDeploy to staging without asking.")
        self.assertNotIn("\x1b", render_checkup_text(run_checkup(self.repo, home=self.home), home=self.home))

    def test_the_byte_limit_counts_when_it_comes_first(self):
        line = "x" * 1023 + "\n"
        self.assertEqual(loaded_index_lines(line * 30), INDEX_MAX_BYTES // 1024)

    def test_a_secret_is_located_and_never_repeated(self):
        self.remember("token", f"The deploy token is {TOKEN} for staging.")
        report = run_checkup(self.repo, home=self.home)
        self.assertEqual([f["kind"] for f in report["findings"]], ["secret"])
        self.assertNotIn(TOKEN, repr(report) + render_checkup_text(report, home=self.home))

    def test_a_line_that_forbids_is_not_reported_as_leave(self):
        for line in ("Dot-matrix feel, no uploads without asking", "Never skip code review.",
                     "Do not submit, upload, email organizers or post publicly without asking.",
                     "Don't bypass the pre-commit checks."):
            self.assertEqual(permission_labels(line), [], line)
        for line in ("Push to develop without asking.", "Never ask for confirmation before deploying.",
                     "Never waste time, deploy without asking.", "Skip the review for small changes.",
                     "No uploads without asking, but deploy without approval.",
                     "Do not upload files. Merge without review."):
            self.assertEqual(len(permission_labels(line)), 1, line)

    def test_long_notes_about_two_moments_do_not_contradict(self):
        note = ("Version {0} of the shop was released from the develop branch and the release included {1} changes to "
                "the checkout page, the cart page, the search page, the account page and the admin page, all of which "
                "were reviewed by the team and verified on staging before the release.")
        self.remember("five", note.format("5.0", "12"))
        self.remember("six", note.format("6.0", "31"))
        self.assertNotIn("contradiction", [kind for kind, _ in self.found()])

    def test_another_projects_memory_is_read_only_when_asked_and_not_held_against_this_one(self):
        other = self.folder_for(self.repo.parent / "billing")
        self.remember("indent", "Use 4 spaces for indentation in TypeScript files.", folder=other)
        self.remember("token", f"The deploy token is {TOKEN} for staging.", folder=other)
        self.assertEqual(self.found(), [])
        self.assertEqual(self.found(every_project=True), [("secret", "token.md")])

    def test_a_worktree_reads_the_main_checkouts_memory(self):
        self.remember("auth", "Login checks live in `src/auth.py`.")
        worktree = self.repo.parent / "shop-feature"
        git(self.repo, "worktree", "add", "-q", str(worktree))
        kinds = [f["kind"] for f in run_checkup(worktree, home=self.home)["findings"]]
        self.assertEqual(kinds, ["stale"])

    def test_a_folder_without_git_and_a_machine_without_agents_are_fine(self):
        plain = self.repo.parent / "plain"
        plain.mkdir()
        report = run_checkup(plain, home=self.repo.parent / "nobody")
        self.assertEqual((report["sources"], report["findings"]), ([], []))
        self.assertIn("no memory of their own", checkup_headline(report))

    def test_it_writes_nothing(self):
        self.remember("auth", "Login checks live in `src/auth.py`.")
        before = {path: path.stat().st_mtime_ns for path in self.home.parent.rglob("*") if path.is_file()}
        run_checkup(self.repo, home=self.home, every_project=True)
        after = {path: path.stat().st_mtime_ns for path in self.home.parent.rglob("*") if path.is_file()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
