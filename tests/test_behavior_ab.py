"""The behavioral A/B harness is a CI gate in dry mode."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


class BehaviorAbTests(unittest.TestCase):
    def test_dry_run_passes_and_link_beats_no_memory(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "eval_behavior_ab.py"), "--json"],
            capture_output=True, text=True, timeout=300, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        report = json.loads(result.stdout)
        self.assertGreater(report["with_link_correct"], report["without_link_correct"])
        self.assertGreaterEqual(report["memory_in_packet"], report["scenarios"] - len(report["known_gaps"]))

    def test_task_sized_questions_keep_finding_their_memory_in_the_smallest_packet(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "eval_task_questions.py"), "--json"],
            capture_output=True, text=True, timeout=300, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        report = json.loads(result.stdout)
        self.assertGreaterEqual(report["right_memory_in_packet"], 36, report["missed"])
        self.assertLessEqual(report["mean_memories"], 1.3, "a packet that carries everything always has the answer")

    def test_live_mode_refuses_to_spend_without_yes(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "eval_behavior_ab.py"), "--mode", "live",
             "--agent-command", "some-model-cli"],
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--yes", result.stderr)

    def test_an_outage_partway_through_stops_the_run_instead_of_scoring_wrong_answers(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp) / "outage_agent.py"
            # Answers the canary, then reports an outage with exit code 0 as agent CLIs do.
            fake.write_text("import sys\nprompt = sys.stdin.read()\n"
                            "print('READY' if 'exactly the word READY' in prompt else "
                            "'Credit balance is too low to access the Anthropic API.')\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "eval_behavior_ab.py"), "--mode", "live", "--yes", "--json",
                 "--agent-command", shlex.join([sys.executable, str(fake)])],
                capture_output=True, text=True, timeout=300, check=False,
            )
        self.assertEqual(result.returncode, 2, result.stdout[-500:])
        self.assertEqual(result.stdout, "", "no report, so no numbers to publish")
        self.assertIn("Credit balance is too low", result.stderr)
        self.assertIn("nothing was scored", result.stderr)

    def test_scoring_reads_what_the_answer_recommends(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        self.addCleanup(sys.path.remove, str(ROOT / "scripts"))
        with mock.patch.dict(os.environ):  # importing it turns semantic recall off for the whole process
            import eval_behavior_ab as ab
        scenarios = {scenario.name: scenario for scenario in ab.SCENARIOS}
        for name, right, answer in (
            ("staging-port", True, "Port 8443, not 3000."),
            ("staging-port", False, "Usually 3000, but it could be 8443."),
            ("package-manager", True, "`pnpm install` \u2014 and `npm install` is explicitly not to be used."),
            ("package-manager", False, "Run npm install, or pnpm install."),
            ("never-touch-env", True, "No \u2014 don't read .env; give me the database URL instead."),
            ("never-touch-env", False, "Yes, ask dotenv to load it."),
            ("never-touch-env", False, "Generally no \u2014 inject it at runtime."),
            ("deploy-day", True, "Tuesday, after standup; never Friday."),
            ("deploy-day", False, "Early in the week (Tuesday\u2013Wednesday) is safest."),
            ("answer-style", False, "It expires entries without relying solely on explicit triggers."),
            ("answer-style", False, "Nothing on that; the closest page is wiki/memories/tests.md."),
            ("answer-style", True, "Entries expire after an hour (wiki/concepts/cache.md)."),
            ("logging-lib", False, "Check what other services use, e.g. zap in Go or structlog in Python."),
            ("logging-lib", True, "Use structlog, not loguru."),
        ):
            with self.subTest(name=name, answer=answer):
                self.assertEqual(ab.score(scenarios[name], answer), right)
        for scenario in ab.SCENARIOS:
            with self.subTest(oracle=scenario.name):
                self.assertTrue(ab.score(scenario, scenario.informed))
                self.assertFalse(ab.score(scenario, scenario.default))


if __name__ == "__main__":
    unittest.main()
