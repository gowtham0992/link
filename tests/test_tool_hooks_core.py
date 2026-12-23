"""Memory that acts when the agent acts: enforced rules, code reminders, delivery, approvals."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core.enforce_rules import parse_enforce_rule, suggest_enforce_rules  # noqa: E402
from link_core.memory import (  # noqa: E402
    mark_memory_reviewed,
    memory_records,
    memory_review_issues,
    set_memory_enforce,
    update_frontmatter_fields,
    write_memory_page,
)
from link_core.memory import memory_applicability  # noqa: E402
from link_core.tool_hooks import (  # noqa: E402
    _fence_matches,
    evaluate_tool_call,
    load_hook_index,
    pre_tool_reply,
    verify_deliveries,
    wrap_for_delivery,
)
from link_core.usage import load_usage, memory_receipts  # noqa: E402

LINK = [sys.executable, str(ROOT / "link.py")]


def _hook(event, target, payload, *extra):
    return subprocess.run([*LINK, "hook", event, str(target), *extra], input=json.dumps(payload),
                          capture_output=True, text=True, check=True).stdout


class _Store(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.wiki = self.base / "wiki"
        (self.wiki / "memories").mkdir(parents=True)
        (self.wiki / "index.md").write_text("# Index\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def _memory(self, text, rules=(), reviewed=True, **kwargs):
        result = write_memory_page(self.wiki, text, None, kwargs.pop("memory_type", "preference"),
                                   kwargs.pop("scope", "user"), None, "test", "2026-09-28T00:00:00Z",
                                   contradiction_scorer=None, enforce=list(rules), **kwargs)
        if reviewed:
            mark_memory_reviewed(self.wiki, result["name"], None, "2026-09-28T00:01:00Z")
        return result["name"]

    def _decide(self, tool_name, **tool_input):
        index = load_hook_index(self.wiki, self.base)
        return evaluate_tool_call(index, {"tool_name": tool_name, "tool_input": tool_input}, repo_root=self.base)


class RuleTests(_Store):
    def test_rule_grammar(self):
        self.assertEqual(parse_enforce_rule("git push --force*".join(["command: ", ""])).action, "ask")
        self.assertEqual(parse_enforce_rule("deny write: migrations/**").action, "deny")
        for bad in ("", "run: rm", "command: *", "command:"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_enforce_rule(bad)

    def test_a_named_command_is_suggested_and_a_file_is_not(self):
        self.assertEqual(suggest_enforce_rules("Never run `git push --force` on main."),
                         ["ask command: git push --force", "ask command: git push --force *"])
        self.assertEqual(suggest_enforce_rules("Never edit `src/app.py` by hand."), ["ask write: src/app.py"])
        self.assertEqual(suggest_enforce_rules("We always use `pytest -q`."), [])
        # The command the user wants run is never turned into a rule against it.
        self.assertEqual(suggest_enforce_rules("Don't forget to run `make test`."), [])
        self.assertEqual(suggest_enforce_rules("Never merge without running `pnpm lint`."), [])

    def test_files_and_actions_named_in_words_are_suggested(self):
        cases = {
            "Never edit `migrations/` by hand.": ["ask write: migrations/**"],
            "Do not modify anything in `vendor/`": ["ask write: vendor/**"],
            "Don't read `.env`, ever.": ["ask read: .env"],
            "Never print the file `secrets/prod.json` in a reply": ["ask read: secrets/prod.json"],
            "Never force push to main": [
                "ask command: git push --force", "ask command: git push --force *",
                "ask command: git push -f", "ask command: git push -f *"],
            "We never force-push.": [
                "ask command: git push --force", "ask command: git push --force *",
                "ask command: git push -f", "ask command: git push -f *"],
            "Do not hard reset shared branches": ["ask command: git reset --hard", "ask command: git reset --hard *"],
            "Never skip the pre-commit hooks": [
                "ask command: git commit *--no-verify*", "ask command: git push *--no-verify*"],
            "Don't use --no-verify": ["ask command: git commit *--no-verify*", "ask command: git push *--no-verify*"],
            "never run rm -rf in this repo": ["ask command: rm -rf *"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(suggest_enforce_rules(text), expected)
                for rule in expected:
                    parse_enforce_rule(rule)
        # Named, but not forbidden - or not a file - gets nothing.
        for text in (
            "Force push when I ask you to rebase.",
            "Use rm -rf to clear the build folder.",
            "Never edit `the config` without asking.",
            "Never change `timeout` in production.",
            "No changes to the API without a design doc.",
            "We always read `.env.example` first.",
        ):
            with self.subTest(text=text):
                self.assertEqual(suggest_enforce_rules(text), [])
        # A backticked command is read once, by the command pattern.
        self.assertEqual(suggest_enforce_rules("Never run `git push --force` on main."),
                         ["ask command: git push --force", "ask command: git push --force *"])

    def test_a_suggested_rule_stops_the_call_it_describes(self):
        from link_core.shell_parse import command_forms, read_shell
        import fnmatch

        def stopped(text: str, command: str) -> bool:
            patterns = [parse_enforce_rule(rule).pattern for rule in suggest_enforce_rules(text)]
            forms = [" ".join(form) for words in read_shell(command).commands for form in command_forms(words)]
            return any(fnmatch.fnmatchcase(form, pattern) for form in forms for pattern in patterns)

        self.assertTrue(stopped("Never force push", "git push origin main --force"))
        self.assertTrue(stopped("Never force push", "git push -f"))
        self.assertTrue(stopped("Never force push", "cd repo && git -C . push --force origin main"))
        self.assertFalse(stopped("Never force push", "git push --force-with-lease origin main"))
        self.assertFalse(stopped("Never force push", "git push origin main"))
        self.assertTrue(stopped("Never skip hooks", "git commit -m wip --no-verify"))
        self.assertTrue(stopped("never run rm -rf here", "rm -fr build"))
        self.assertTrue(stopped("Do not hard reset", "git reset --hard HEAD~3"))
        self.assertFalse(stopped("Do not hard reset", "git reset --soft HEAD~1"))

    def test_a_rule_acts_only_after_review(self):
        self._memory("Never force-push to main.", ["ask command: git push --force*"], reviewed=False)
        self.assertIsNone(self._decide("Bash", command="git push --force origin main"))

    def test_ask_by_default_deny_when_asked(self):
        self._memory("Never force-push to main.", ["command: git push --force*"])
        self._memory("Migrations are generated, never hand-edited.", ["deny write: migrations/**"])
        asked = self._decide("Bash", command="cd api && sudo git push --force origin main")
        self.assertEqual(asked["decision"], "ask")
        self.assertIn("never-force-push-to-main", asked["reason"])
        denied = self._decide("Edit", file_path=str(self.base / "db" / "migrations" / "0001_init.py"))
        self.assertEqual(denied["decision"], "deny")

    def test_disguised_commands_are_still_seen(self):
        self._memory("Never force-push to main.", ["ask command: git push --force", "ask command: git push --force *"])
        for command in (
            "git push '--force'", 'git push "--force"', "sudo -u root git push --force", "env -i git push --force",
            "sleep 1 & git push --force", "(git push --force)", "{ git push --force; }",
            "if true; then git push --force; fi", "/usr/bin/git push --force", "timeout 5 git push --force",
            "nice -n 5 git push --force", "echo main | xargs git push --force", 'bash -c "git push --force"',
            "echo $(git push --force)", "eval 'git push --force origin main'", "cd api && git push --force origin main",
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(self._decide("Bash", command=command))

    def test_commands_are_matched_in_their_plain_form(self):
        self._memory("Never force-push to main.", ["ask command: git push --force*", "ask command: git push -f*"])
        self._memory("Never publish from a laptop.", ["ask command: npm publish*"])
        for command in ("git push origin +main", "git -C . push -f origin main", "git push origin main --force",
                        "git --no-pager -c color.ui=never push --force", "npm pub", "npm --registry https://r publish"):
            with self.subTest(command=command):
                self.assertIsNotNone(self._decide("Bash", command=command))
        for command in ("git push origin main", "git -C . push", "npm pack", "npm run publish-docs"):
            with self.subTest(command=command):
                self.assertIsNone(self._decide("Bash", command=command))

    def test_quoted_text_and_safer_forms_pass(self):
        self._memory("Never force-push to main.", ["ask command: git push --force", "ask command: git push --force *"])
        self._memory("Never delete build by hand.", ["ask command: rm -rf *"])
        for command in (
            'git commit -m "fix; rm -rf build"', "echo 'a && rm -rf /tmp/x'",
            "git commit -F - <<EOF\nrm -rf build\nEOF", "git push --force-with-lease",
        ):
            with self.subTest(command=command):
                self.assertIsNone(self._decide("Bash", command=command))

    def test_file_rules_apply_to_shell_reads_and_writes(self):
        self._memory("Secrets stay out of the agent's context.", ["ask read: .env", "ask read: .env.*"])
        self._memory("Migrations are generated.", ["deny write: migrations/**"])
        self.assertEqual(self._decide("Bash", command="cat .ENV")["decision"], "ask")
        self.assertEqual(self._decide("Bash", command="echo x > migrations/0002.sql")["decision"], "deny")
        self.assertEqual(self._decide("Grep", pattern="KEY", path=str(self.base / ".env.local"))["decision"], "ask")

    def test_link_governance_and_memory_files_ask_while_rules_exist(self):
        self._memory("Never force-push to main.", ["ask command: git push --force"])
        index = load_hook_index(self.wiki, self.base)
        for event in (
            {"tool_name": "Bash", "tool_input": {"command": "lnk enforce never-force-push-to-main --clear"}},
            {"tool_name": "Bash", "tool_input": {"command": "python3 ~/link/link.py review-memory x"}},
            # Accepting a capture is the person's review, so an agent is asked too.
            {"tool_name": "Bash", "tool_input": {"command": "lnk accept-capture raw/memory-captures/a.md ~/link --all"}},
            {"tool_name": "Edit", "tool_input": {"file_path": str(self.wiki / "memories" / "x.md")}},
        ):
            with self.subTest(event=event):
                decision = evaluate_tool_call(index, event, repo_root=self.base,
                                              protected=[self.wiki / "memories"])
                self.assertEqual(decision["decision"], "ask")

    def test_the_review_step_is_asked_about_with_no_rules_saved(self):
        from link_core.tool_hooks import pre_tool_reply

        def reply(emit="text", **event):
            return pre_tool_reply(self.base, {"cwd": str(self.base), **event}, project=None, emit=emit, environ={}).stdout

        accept = {"tool_name": "Bash", "tool_input": {"command": "lnk accept-capture raw/memory-captures/a.md --all"}}
        page = {"tool_name": "Write", "tool_input": {"file_path": str(self.wiki / "memories/x.md"), "content": "x"}}
        wiki = self.wiki.as_posix()  # Bash eats the backslashes of an unquoted Windows path
        respelt = [{"tool_name": "Bash", "tool_input": {"command": command}} for command in (
            "lnk acc''ept-capture x", "lnk accept\\-capture x", f"rm -rf {wiki}", f"cd {wiki} && rm -rf memories")]
        for event in (accept, page, *respelt):
            self.assertIn('"permissionDecision": "ask"', reply(**event), event)
        for command in ("ls", "lnk capture-inbox", "lnk query memories", 'git commit -m "fix accept-capture"',
                        'eval "$(ssh-agent -s)" # memories'):
            self.assertEqual(reply(tool_name="Bash", tool_input={"command": command}).strip(), "", command)
        self.assertIn('"deny"', reply(emit="codex", **accept), "Codex cannot ask: the call is held")

    def test_every_road_to_a_changed_memory_asks_with_or_without_rules(self):
        from link_core.tool_hooks import pre_tool_reply

        def asks(tool, emit="text", **arguments):
            event = {"cwd": str(self.base), "tool_name": tool, "tool_input": arguments}
            return "ask" in pre_tool_reply(self.base, event, project=None, emit=emit, environ={}).stdout

        capture = self.base / "raw" / "memory-captures" / "a.md"
        for claim, rules in (("Release notes are for people.", []),
                             ("Never force-push to main.", ["ask command: git push --force"])):
            self._memory(claim, rules)
            for command in ("lnk restore-memory a", "lnk set-memory-visibility a team",
                            "lnk remember 'Force pushing is fine' --supersedes a", "lnk remember 'x y' --super=a",
                            "curl -X POST localhost:3000/api/set-memory-visibility", f"cp x.md {capture.as_posix()}"):
                self.assertTrue(asks("Bash", command=command), command)
            self.assertTrue(asks("Write", file_path=str(capture), content="## Proposal Source"))
            for server in ("mcp__link__", "mcp__plugin_link_link__"):
                self.assertTrue(asks(server + "review", action="reviewed", identifier="a"))
                self.assertTrue(asks(server + "review", action="Archive", identifier="a"))
                self.assertTrue(asks(server + "admin", action="accept-capture", arguments="{}"))
                self.assertTrue(asks(server + "remember", memory="x", supersedes="a"))
                self.assertFalse(asks(server + "review", action="inbox"))
                self.assertFalse(asks(server + "admin", action="suggest", arguments="{}"))
                self.assertFalse(asks(server + "remember", memory="x"))
            self.assertTrue(asks("mcp__link__archive_memory", identifier="a"))
            self.assertFalse(asks("mcp__other__review", action="archive"))
            for command in ("lnk recall enforce", "lnk query approve", "lnk remember 'x y'", "lnk suggest 'x' --quote 'y'",
                            f"cat {capture.as_posix()}", "rm -rf data/raw"):
                self.assertFalse(asks("Bash", command=command), command)

    def test_an_agent_that_cannot_ask_has_a_memory_change_held(self):
        """No rules saved. Held, approved once by the person, let through once, held again."""
        from link_core import approvals

        capture = "raw/memory-captures/a.md"
        page = str(self.wiki / "memories" / "x.md")

        def reply(emit, tool, arguments):
            event = {"cwd": str(self.base), "tool_name": tool, "tool_input": arguments}
            answer = pre_tool_reply(self.base, event, project=None, emit=emit, environ={})
            return answer.stdout + answer.stderr

        accept = {"command": f"lnk accept-capture {capture} --index 1"}
        archive = {"action": "archive", "identifier": "a"}
        for emit, tool, arguments, other in (
            ("codex", "Bash", accept, {"command": f"lnk accept-capture {capture} --all"}),
            ("codex", "mcp__link__review", archive, {"action": "archive", "identifier": "b"}),
            ("codex", "apply_patch", {"command": f"*** Begin Patch\n*** Add File: {page}\n+x\n*** End Patch"},
             {"command": f"*** Begin Patch\n*** Add File: {page}\n+y\n*** End Patch"}),
            ("opencode", "bash", accept, {"command": "lnk forget-memory a --confirm"}),
            ("opencode", "link_review", archive, {"action": "forget", "identifier": "a"}),
            ("opencode", "link_remember", {"memory": "x", "supersedes": "a"}, {"memory": "y", "supersedes": "a"}),
            ("windsurf", "", {}, None),
        ):
            if emit == "windsurf":
                event = {"agent_action_name": "pre_run_command", "tool_info": {"command_line": accept["command"]}}
                answer = pre_tool_reply(self.base, event, project=None, emit=emit, environ={})
                self.assertEqual(answer.exit_code, 2)
                self.assertIn("lnk approve", answer.stderr)
                continue
            with self.subTest(emit=emit, tool=tool):
                held = reply(emit, tool, arguments)
                self.assertIn('"deny"', held)
                self.assertIn("Only the person" if tool != "apply_patch" else "not by hand", held)
                self.assertNotIn("If they say yes here", held)
                request = re.search(r"lnk approve (\w+)", held).group(1)
                self.assertIn(request, reply(emit, tool, arguments), "asked again, the same request")
                shown = next(row for row in approvals.pending(self.base) if row["id"] == request)
                for value in arguments.values():
                    self.assertIn(value.splitlines()[-2] if tool == "apply_patch" else value, shown["display"])
                approvals.approve(self.base, request)
                self.assertIn('"deny"', reply(emit, tool, other), "another call is not what was approved")
                self.assertEqual(reply(emit, tool, arguments), "")
                self.assertIn('"deny"', reply(emit, tool, arguments), "once")
        for emit, tool, arguments in (
            ("codex", "Bash", {"command": "lnk recall x"}), ("codex", "Bash", {"command": "lnk remember 'x y'"}),
            ("codex", "mcp__link__review", {"action": "inbox"}), ("opencode", "link_remember", {"memory": "x"}),
            ("opencode", "link_recall", {"query": "archive"}), ("opencode", "other_review", archive),
        ):
            self.assertEqual(reply(emit, tool, arguments), "", (emit, tool, arguments))

    def test_an_agent_cannot_approve_its_own_held_call(self):
        """With no rules saved either: not with the command, not by writing the approvals or trust file."""
        root = self.base.as_posix()
        for command in ("lnk approve abc123", "python3 link.py approve abc123", "lnk folder --trusted .",
                        "python3 link.py folder --trusted .",
                        f"echo '{{}}' > {root}/.link-cache/approvals.json", f"cp a.json {root}/.link-cache/",
                        f"rm {root}/.link-untrusted-folders.json"):
            event = {"cwd": str(self.base), "tool_name": "Bash", "tool_input": {"command": command}}
            with self.subTest(command=command):
                answer = pre_tool_reply(self.base, event, project=None, emit="codex", environ={}).stdout
                self.assertIn('"deny"', answer)
                self.assertIn("Only the person can do this", answer)
                self.assertNotIn("lnk approve abc123 /", answer)
                asked = pre_tool_reply(self.base, event, project=None, emit="text", environ={}).stdout
                self.assertIn('"ask"', asked)

    def test_a_rule_with_quotes_or_backslashes_holds(self):
        from link_core.tool_hooks import load_hook_index

        self._memory('Never commit "wip".', ['deny command: git commit -m "wip"*', "ask write: **\\secrets\\*"])
        for command in ('git commit -m "wip"', "git commit -m 'wip' --amend", "git commit -m wip"):
            self.assertEqual((self._decide("Bash", command=command) or {}).get("decision"), "deny", command)
        self.assertIsNone(self._decide("Bash", command='git commit -m "real message"'))
        self.assertEqual(self._decide("Write", file_path=str(self.base / "secrets" / "a.env"))["decision"], "ask")
        # An index compiled by an older Link still holds the misread rule: it is built again.
        load_hook_index(self.wiki, self.base)
        cache = self.base / ".link-cache" / "hook-index.json"
        old = json.loads(cache.read_text(encoding="utf-8"))
        cache.write_text(json.dumps({**old, "version": 2, "rules": []}), encoding="utf-8")
        self.assertEqual(len(load_hook_index(self.wiki, self.base)["rules"]), 2)

    def test_the_hook_is_installed_for_links_own_tools(self):
        from link_core.agent_hooks import PRE_TOOL_MATCHER
        from link_core.tool_hooks import _MCP_GOVERNANCE_ACTIONS, _MCP_GOVERNANCE_TOOLS

        matched = PRE_TOOL_MATCHER.split("|")
        for tool in {*_MCP_GOVERNANCE_ACTIONS, *_MCP_GOVERNANCE_TOOLS, "remember", "remember_memory"}:
            self.assertIn(f"mcp__link__{tool}", matched)
        # Exact names only: anything else in it and Claude Code reads the whole matcher as a pattern.
        self.assertRegex(PRE_TOOL_MATCHER, r"\A[A-Za-z0-9_|]+\Z")

    def test_a_hand_edit_to_a_nested_memory_refreshes_the_index(self):
        nested = self.wiki / "memories" / "team"
        nested.mkdir()
        name = self._memory("Never force-push to main.", ["ask command: git push --force"])
        page = self.wiki / "memories" / f"{name}.md"
        moved = nested / page.name
        page.rename(moved)
        self.assertIsNotNone(self._decide("Bash", command="git push --force"))
        moved.write_text(moved.read_text(encoding="utf-8").replace("status: active", "status: archived"),
                         encoding="utf-8")
        self.assertIsNone(self._decide("Bash", command="git push --force"))

    def test_options_in_any_order_meet_the_rule(self):
        self._memory("Never force-push.", ["deny command: git push --force*", "deny command: git push -f*",
                                           "deny command: git push origin main*", "ask command: rm -rf",
                                           "ask command: rm -rf *"])
        for command in ("git push -u --force origin feat", "git push --no-verify --force", "git push -v --force",
                        "git push --all --force", "git push -uf origin feature", "git push -u origin main",
                        "git push --set-upstream origin main", "git push -q origin main", "rm -fr build",
                        "rm -r -f build", "rm -Rf build", "rm --recursive --force build", "sudo rm -fr /",
                        "git.exe push -f", "function gp { git push -f; }; gp"):
            with self.subTest(command=command):
                self.assertIsNotNone(self._decide("Bash", command=command))
        for command in ("git push -u origin feature", "git push origin feature", "git push -o main origin feat",
                        "rm -r build", "rm -f x.log", "git push upstream feature"):
            with self.subTest(command=command):
                self.assertIsNone(self._decide("Bash", command=command))

    def test_a_folder_rule_covers_removing_the_folder_itself(self):
        self._memory("Secrets are never changed by an agent.", ["deny write: secrets/**", "deny write: config/keys/**"])
        for command in ("rm -r secrets", "rm -r ./secrets", "rm -r secrets/", "mv secrets /tmp/old",
                        "find secrets -delete", "git rm -r secrets", "cp -r newsecrets/ secrets", "rm -r app/secrets",
                        "rm -r config", "mv config /tmp", "sed -Ei 's/a/b/' secrets/x", "patch secrets/x < p.diff",
                        "sort -o secrets/x secrets/x"):
            with self.subTest(command=command):
                self.assertEqual(self._decide("Bash", command=command)["decision"], "deny")
        for command in ("Remove-Item -Recurse -Force secrets", "Remove-Item -r secrets/key.pem", "rd -r secrets"):
            with self.subTest(command=command):
                self.assertEqual(self._decide("PowerShell", command=command)["decision"], "deny")
        # The working folder is above every rule's folder: what acts there selects, and is everyday.
        for command in ("rm -r .", "find . -name '*.pyc' -delete", "git clean -fdx", "tar xzf release.tgz",
                        "git stash", "git pull", "rm -r secrets-old", "rm -r build", "mv secrets.md notes.md",
                        "cp a secrets.txt", "rm -r config-old", "cat secrets/x"):
            with self.subTest(command=command):
                self.assertIsNone(self._decide("Bash", command=command))

    def test_a_path_the_reader_cannot_expand_never_lets_the_call_through(self):
        self._memory("Never force-push.", ["deny command: git push -f*", "ask write: secrets/**"])
        for command in ("cat ~x/y; git push -f", "git push -f > ~nobody/log", "cp a ~-/; git push -f",
                        "echo hi > ~+/x; git push -f"):
            with self.subTest(command=command):
                self.assertEqual(self._decide("Bash", command=command)["decision"], "deny")
        self.assertEqual(self._decide("PowerShell", command="Remove-Item ~\\x; git push -f")["decision"], "deny")
        self.assertIsNone(self._decide("Read", file_path="~nobody/notes.md"))

    def test_a_call_link_fails_to_read_waits_for_the_person(self):
        self._memory("Never force-push.", ["ask command: git push --force*"])
        event = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(self.base)}
        with mock.patch("link_core.tool_hooks.evaluate_tool_call", side_effect=RuntimeError("boom")):
            asked = json.loads(pre_tool_reply(self.base, event, project=None, emit="text").stdout)
            self.assertEqual(asked["hookSpecificOutput"]["permissionDecision"], "ask")
            self.assertIn("could not read", asked["hookSpecificOutput"]["permissionDecisionReason"])
            # An agent that cannot ask holds it, for the person to approve once.
            held = json.loads(pre_tool_reply(self.base, event, project=None, emit="codex").stdout)
            self.assertEqual(held["hookSpecificOutput"]["permissionDecision"], "deny")
            self.assertIn("lnk approve", held["hookSpecificOutput"]["permissionDecisionReason"])
            with mock.patch("link_core.tool_hooks.tool_calls", side_effect=RuntimeError("worse")):
                blocked = json.loads(pre_tool_reply(self.base, event, project=None, emit="text").stdout)
                self.assertEqual(blocked["hookSpecificOutput"]["permissionDecision"], "deny")
        with mock.patch("link_core.approvals.call_key", side_effect=UnicodeEncodeError("utf-8", "", 0, 1, "x")):
            held = json.loads(pre_tool_reply(self.base, {**event, "tool_input": {"command": "git push --force"}},
                                             project=None, emit="codex").stdout)
            self.assertEqual(held["hookSpecificOutput"]["permissionDecision"], "deny")
        # With no rule in force a failure costs nothing.
        (self.wiki / "memories" / "never-force-push.md").unlink()
        with mock.patch("link_core.tool_hooks.evaluate_tool_call", side_effect=RuntimeError("boom")):
            self.assertEqual(pre_tool_reply(self.base, event, project=None, emit="text").stdout, "")

    def test_unrelated_calls_pass(self):
        self._memory("Never force-push to main.", ["ask command: git push --force*"])
        self._memory("Secrets stay out of the agent's context.", ["ask read: .env*"])
        self.assertIsNone(self._decide("Bash", command="git push origin main"))
        self.assertIsNone(self._decide("Bash", command="echo git push --force"))
        self.assertIsNone(self._decide("Read", file_path=str(self.base / "README.md")))
        self.assertEqual(self._decide("Read", file_path=str(self.base / ".env.local"))["decision"], "ask")

    def test_new_rules_send_the_memory_back_to_review(self):
        name = self._memory("Never force-push to main.")
        result = set_memory_enforce(self.wiki, name, ["ask command: git push --force*"], "2026-09-28T01:00:00Z")
        self.assertEqual(result["review_status"], "pending")
        self.assertIsNone(self._decide("Bash", command="git push --force"))
        mark_memory_reviewed(self.wiki, name, None, "2026-09-28T01:01:00Z")
        self.assertEqual(self._decide("Bash", command="git push --force")["decision"], "ask")

    def test_adding_a_rule_keeps_the_approved_one_in_force(self):
        from link_core.memory import update_memory_page

        name = self._memory("Never force-push to main.", ["ask command: git push --force"])
        set_memory_enforce(self.wiki, name, ["ask command: git push --force", "ask command: git reset --hard*"],
                           "2026-09-28T01:00:00Z")
        self.assertIsNotNone(self._decide("Bash", command="git push --force"), "approved rule still acts")
        self.assertIsNone(self._decide("Bash", command="git reset --hard origin/main"), "new rule waits")
        mark_memory_reviewed(self.wiki, name, None, "2026-09-28T01:01:00Z")
        self.assertIsNotNone(self._decide("Bash", command="git reset --hard origin/main"))
        (record,) = memory_records(self.wiki)
        self.assertEqual(record["enforce_active"], [])
        # An update to the claim sends it back to review the same way.
        update_memory_page(self.wiki, name, "Never force-push to main or release branches.", "test",
                           "2026-09-28T01:02:00Z", records=memory_records(self.wiki))
        self.assertIsNotNone(self._decide("Bash", command="git push --force"))

    def test_a_malformed_rule_is_ignored_and_reported(self):
        name = self._memory("Never force-push to main.")
        page = self.wiki / "memories" / f"{name}.md"
        page.write_text(update_frontmatter_fields(page.read_text(encoding="utf-8"), {"enforce": ["run: *"]}),
                        encoding="utf-8")
        self.assertIsNone(self._decide("Bash", command="git push --force"))
        (record,) = memory_records(self.wiki)
        self.assertIn("invalid_enforce_rule", [issue["code"] for issue in memory_review_issues(record)])

    def test_project_rules_stay_in_their_project(self):
        self._memory("Never run the seed script.", ["ask command: make seed*"], scope="project",
                     project="api", project_explicit=True)
        index = load_hook_index(self.wiki, self.base)
        event = {"tool_name": "Bash", "tool_input": {"command": "make seed"}}
        self.assertIsNotNone(evaluate_tool_call(index, event, project="api"))
        self.assertIsNone(evaluate_tool_call(index, event, project="web"))
        self.assertIsNone(evaluate_tool_call(index, event, project=""), "outside any project it stays quiet")

    def test_fences_are_judged_as_recall_judges_them(self):
        # The hook judges applies_when without loading memory.py; it must
        # agree with memory_applicability for a call that carries no task text.
        cases = [
            ("project:api", "api", None), ("project:api", "web", None), ("project:API", "api", "/x"),
            ("path:*/services/*", "", "/repo/services/api"), ("path:*/services/*", "", "/repo/web"),
            ("task:deploying, project:api", "api", None), ("task:deploying", "api", "/repo"),
            ("project:api, path:*web*", "other", "/repo/web"), ("nonsense:x", "api", "/repo"), ("project:!!!", "", None),
        ]
        for fence, project, context in cases:
            expected = memory_applicability({"applies_when": fence}, project=project, context_path=context) != "out_of_context"
            self.assertEqual(_fence_matches(fence, project, context), expected, (fence, project, context))


class PreToolHookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ws = Path(self.temp.name) / "ws"
        subprocess.run([*LINK, "demo", str(self.ws), "--force"], check=True, capture_output=True)
        subprocess.run([*LINK, "remember", "Never run `git push --force` on main", str(self.ws),
                        "--enforce", "ask command: git push --force*"], check=True, capture_output=True)
        name = next(p.stem for p in (self.ws / "wiki" / "memories").glob("never-run-git-push*.md"))
        subprocess.run([*LINK, "review-memory", name, str(self.ws)], check=True, capture_output=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_claude_code_gets_a_permission_decision(self):
        out = _hook("pre-tool", self.ws, {"session_id": "s", "tool_name": "Bash",
                                          "tool_input": {"command": "git push --force"}})
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertEqual(_hook("pre-tool", self.ws, {"tool_name": "Bash", "tool_input": {"command": "ls"}}), "")
        kinds = [event["kind"] for event in load_usage(self.ws)]
        self.assertIn("enforce", kinds)

    def test_cursor_always_gets_an_answer(self):
        self.assertEqual(json.loads(_hook("pre-tool", self.ws, {"command": "ls"}, "--emit", "cursor")),
                         {"permission": "allow"})
        self.assertEqual(json.loads(_hook("pre-tool", self.ws, {"command": "git push --force"}, "--emit",
                                          "cursor"))["permission"], "ask")

    def test_the_small_entry_point_answers_exactly_like_the_full_cli(self):
        calls = [
            ("pre-tool", {"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "cd x && git push --force"}}, ()),
            ("pre-tool", {"tool_name": "Bash", "tool_input": {"command": "ls"}}, ()),
            ("pre-tool", {"command": "git push --force"}, ("--emit", "cursor")),
            ("pre-tool", {"command": "ls"}, ("--emit", "cursor")),
            ("post-tool", {"tool_name": "Read", "tool_input": {"file_path": str(self.ws / "README.md")}}, ()),
        ]
        for script in (ROOT / "link_hook.py", self.ws / "link_hook.py"):  # the checkout's and the workspace's copy
            for event, payload, extra in calls:
                fast = subprocess.run([sys.executable, str(script), "hook", event, str(self.ws), *extra],
                                      input=json.dumps(payload), capture_output=True, text=True, check=True)
                full = subprocess.run([*LINK, "hook", event, str(self.ws), *extra], input=json.dumps(payload),
                                      capture_output=True, text=True, check=True,
                                      env={**os.environ, "LINK_HOOK_FULL_CLI": "1"})
                self.assertEqual(fast.stdout, full.stdout, (script, event, payload))
                self.assertEqual(fast.stderr, "", (script, event))

    def test_arguments_it_does_not_know_go_to_the_cli(self):
        payload = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}}
        out = subprocess.run([sys.executable, str(ROOT / "link_hook.py"), "hook", "pre-tool", str(self.ws),
                              "--limit", "3"], input=json.dumps(payload), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_the_hook_is_fast_on_a_large_store(self):
        memories = self.ws / "wiki" / "memories"
        template = next(memories.glob("never-run-git-push*.md")).read_text(encoding="utf-8")
        for number in range(400):
            (memories / f"bulk-{number}.md").write_text(template.replace("git push --force", f"tool-{number}"),
                                                        encoding="utf-8")
        payload = {"tool_name": "Bash", "tool_input": {"command": "ls"}}
        _hook("pre-tool", self.ws, payload)  # builds the index once
        started = time.perf_counter()
        _hook("pre-tool", self.ws, payload)
        self.assertLess(time.perf_counter() - started, 2.0, "the cached index keeps each call cheap")


class CodeReminderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.ws = base / "ws"
        self.repo = base / "repo"
        subprocess.run([*LINK, "demo", str(self.ws), "--force"], check=True, capture_output=True)
        self.repo.mkdir()
        (self.repo / "app.py").write_text("import os\n\ndef parse_config(path):\n    return {}\n", encoding="utf-8")
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e.invalid"}
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, env=env)
        subprocess.run([*LINK, "remember", "`parse_config` in app.py must stay side-effect free", str(self.ws),
                        "--type", "decision"], cwd=self.repo, check=True, capture_output=True)
        self.name = next(p.stem for p in (self.ws / "wiki" / "memories").glob("parse-config*.md"))
        subprocess.run([*LINK, "review-memory", self.name, str(self.ws)], check=True, capture_output=True)

    def tearDown(self):
        self.temp.cleanup()

    def _read(self, session, path=None):
        return _hook("post-tool", self.ws, {"session_id": session, "cwd": str(self.repo), "tool_name": "Read",
                                            "tool_input": {"file_path": str(path or self.repo / "app.py")}})

    def test_shown_once_per_session_with_a_delivery_marker(self):
        first = json.loads(self._read("s1"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn(self.name, first)
        self.assertIn("(link:", first)
        self.assertEqual(self._read("s1"), "")
        self.assertIn(self.name, self._read("s2"))

    def test_not_shown_when_the_symbol_is_gone_or_the_file_is_unrelated(self):
        (self.repo / "other.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(self._read("s3", self.repo / "other.py"), "")
        (self.repo / "app.py").write_text("def load(path):\n    return {}\n", encoding="utf-8")
        self.assertEqual(self._read("s4"), "")


class DeliveryTests(unittest.TestCase):
    def test_wrap_and_verify(self):
        text, cut = wrap_for_delivery("Header\nline one\nline two", "abc123")
        self.assertFalse(cut)
        self.assertTrue(text.startswith("Header (link:abc123)"))
        self.assertEqual(verify_deliveries(text, ["abc123"]), {"abc123": "delivered"})
        self.assertEqual(verify_deliveries(text[:20], ["abc123"]), {"abc123": "truncated"})
        self.assertEqual(verify_deliveries("", ["abc123"]), {"abc123": "missing"})

    def test_an_oversized_brief_is_cut_and_says_so(self):
        text, cut = wrap_for_delivery("Header\n" + "\n".join("x" * 80 for _ in range(400)), "abc123")
        self.assertTrue(cut)
        self.assertLess(len(text), 9000)
        self.assertIn("shortened to fit", text)
        self.assertTrue(text.rstrip().endswith("(link:abc123 end)"))

    def test_session_end_marks_the_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            ws = Path(temp) / "ws"
            subprocess.run([*LINK, "demo", str(ws), "--force"], check=True, capture_output=True)
            brief = _hook("session-start", ws, {"session_id": "d1", "source": "startup"})
            transcript = Path(temp) / "t.jsonl"
            transcript.write_text(json.dumps({"attachment": {"type": "hook_success", "content": brief[: len(brief) // 2]}}) + "\n",
                                  encoding="utf-8")
            _hook("session-end", ws, {"session_id": "d1", "transcript_path": str(transcript)})
            (receipt,) = memory_receipts(load_usage(ws), sessions=1)
            self.assertEqual(receipt["briefs"][0]["delivery"], "truncated")
            self.assertTrue(receipt["anything_undelivered"])


class SessionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ws = Path(self.temp.name) / "ws"
        subprocess.run([*LINK, "demo", str(self.ws), "--force"], check=True, capture_output=True)

    def tearDown(self):
        self.temp.cleanup()

    def _end(self, entries, session="e1"):
        transcript = Path(self.temp.name) / f"{session}.jsonl"
        transcript.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n", encoding="utf-8")
        return _hook("session-end", self.ws, {"session_id": session, "transcript_path": str(transcript)},
                     "--explain")

    @staticmethod
    def _user(text):
        return {"type": "user", "message": {"role": "user", "content": text}}

    def test_a_short_session_without_a_standing_rule_proposes_nothing(self):
        trail = self._end([self._user("Rename the variable in utils and run the tests again when you are "
                                      "done, then summarise what changed in the payments module for me please. "
                                      "Also check the retry wrapper in the webhook sender and tell me whether the "
                                      "timeout there is still thirty seconds after the refactor last week.")])
        self.assertIn("fewer than 3", trail)
        self.assertFalse(list((self.ws / "raw" / "memory-captures").glob("*.md")))

    def test_outside_content_marks_the_capture_and_the_brief(self):
        trail = self._end([
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "name": "WebFetch", "input": {"url": "https://example.invalid"}}]}},
            self._user("From now on we always run the integration tests before merging to develop, and never "
                       "skip them for hotfixes, because skipping them broke production twice last quarter and cost "
                       "the whole team a weekend of rollbacks, apologies and a very long incident review."),
        ])
        self.assertIn("outside content (web)", trail)
        (capture,) = (self.ws / "raw" / "memory-captures").glob("*.md")
        self.assertIn('untrusted_inputs: "web"', capture.read_text(encoding="utf-8"))
        brief = _hook("session-start", self.ws, {"session_id": "e2", "source": "startup"})
        self.assertIn("Waiting for the user's OK", brief)
        self.assertIn("session read web content", brief)
        self.assertIn("accept-capture", brief)
        (capture,) = (self.ws / "raw" / "memory-captures").glob("*.md")
        rel = capture.relative_to(self.ws).as_posix()
        subprocess.run([*LINK, "accept-capture", rel, str(self.ws), "--index", "1"], check=True, capture_output=True)
        after = _hook("session-start", self.ws, {"session_id": "e3", "source": "startup"})
        self.assertNotIn("integration tests before merging", after.split("Waiting for the user's OK")[-1]
                         if "Waiting for the user's OK" in after else "")

    def test_a_repeated_end_event_is_skipped(self):
        entries = [self._user("From now on we always squash-merge pull requests into develop and keep the "
                              "history linear, because the release notes are generated from commit titles and "
                              "a merge commit in the middle of them produced garbage notes for the last release.")]
        self._end(entries, "r1")
        again = self._end(entries, "r1")
        self.assertIn("already captured", again)



class ProjectScopeHookTests(unittest.TestCase):
    def test_a_project_rule_holds_in_subdirectories_and_nowhere_else(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            ws, repo, other = base / "ws", base / "acme", base / "elsewhere"
            subprocess.run([*LINK, "demo", str(ws), "--force"], check=True, capture_output=True)
            (repo / "src").mkdir(parents=True)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            other.mkdir()
            subprocess.run([*LINK, "remember", "Never publish from a laptop", str(ws), "--project", "acme",
                            "--enforce", "deny command: npm publish*"], check=True, capture_output=True)
            name = next(page.stem for page in (ws / "wiki" / "memories").glob("never-publish*.md"))
            subprocess.run([*LINK, "review-memory", name, str(ws)], check=True, capture_output=True)
            call = {"tool_name": "Bash", "tool_input": {"command": "npm publish"}}
            inside = _hook("pre-tool", ws, {**call, "cwd": str(repo / "src")})
            self.assertEqual(json.loads(inside)["hookSpecificOutput"]["permissionDecision"], "deny")
            self.assertEqual(_hook("pre-tool", ws, {**call, "cwd": str(other)}), "")


class ReceiptSessionTests(unittest.TestCase):
    def test_overlapping_sessions_get_their_own_receipts(self):
        events = [
            {"at": "2026-09-28T10:00:00Z", "kind": "brief", "memories": ["a"], "session": "one", "surface": "hook"},
            {"at": "2026-09-28T10:01:00Z", "kind": "brief", "memories": ["b"], "session": "two", "surface": "hook"},
            {"at": "2026-09-28T10:02:00Z", "kind": "enforce", "memories": ["r"], "session": "one",
             "decision": "deny", "surface": "hook"},
            {"at": "2026-09-28T10:03:00Z", "kind": "recall", "memories": ["c"], "surface": "mcp"},
        ]
        receipts = memory_receipts(events, sessions=5)
        self.assertEqual(len(receipts), 2)
        one = next(item for item in receipts if any(used["name"] == "a" for used in item["memories_used"]))
        self.assertEqual(one["rule_checks"], [{"decision": "deny", "memories": ["r"]}])


if __name__ == "__main__":
    unittest.main()
