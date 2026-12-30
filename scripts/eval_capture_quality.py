#!/usr/bin/env python3
"""Is what Link proposes at session end worth a person's time to read?

Review protects memory only while people read what they approve, and nobody
keeps reading an inbox of junk. So this measures both halves of capture:

- **junk**: turns that hold no durable memory (a request for right now, a
  brief written for one task, pasted text, a half sentence). Every proposal
  from one is noise.
- **rules**: turns where the user states something that should outlive the
  session, in the words people use. Each should be proposed.
- **plain corrections**: rules with no cue word at all ("dont use the big
  model, too expensive"). Word patterns cannot tell these from a request for
  right now; they are counted separately, as what the patterns miss.

The shapes come from reading what Link proposed from one developer's real
sessions. The sentences are written for this file: no session text is here.
The rules and corrections were written before the filters they measure.

Run:  python3 scripts/eval_capture_quality.py [--json] [--verbose]
Exit: non-zero if a floor is broken.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))

from link_core.capture import proposal_attention  # noqa: E402
from link_core.memory import propose_memories_from_text  # noqa: E402

_BRIEF = (
    "You are reviewing the attached submission as an independent expert. We have spent six weeks on this "
    "product and the deadline is close, so the answer has to be decisive. Read the repository, the demo "
    "script and the written answers before forming a view. Compare the result with the strongest public "
    "alternatives and explain where it is weaker. {} "
    "Finish with a ranked list of changes, the cost of each one, and the single change that matters most. "
    "Assume the reader is a busy engineer who has ten minutes and has never seen the product before today."
)

# Turns with nothing worth remembering.
JUNK: dict[str, str] = {
    "need, purchase": "I need a winter jacket for a trip to Norway.",
    "need, deliverable": "We need an independent review of the parser before Friday.",
    "need, fragment": "i need skills for that.",
    "want, deliverable": "I want finished text, not another list of tips.",
    "want, ambition": "i want people to go wild for this and share it.",
    "want, help": "I want a head start because i never wrote Rust.",
    "want, for someone": "rewrite the guide completely, i want my brother to learn from it as well",
    "want, cut off": "I do not want the separate panels to …",
    "like, this thing": "i like the last screenshot because it shows both windows",
    "like, the idea": "I like the idea of asking people before anything is sent.",
    "not knowing": "I don't know of anyone outside the team using it yet.",
    "not knowing, plural": "We do not know which prompts or review steps were actually used.",
    "not having": "I don't have the database tools in this session either.",
    "not needing": "We can learn from what others publish; we do not need a diary of every idea.",
    "not caring": "Use either name, I don't care, but the order matters.",
    "ability": "I can always cut the release later from the branch.",
    "ability, reversed": "we can go further than that always",
    "description, will always": "what i was thinking was slot 4 will always have a value of 4",
    "not yet": "The report is not complete, so please do not count it as delivered yet.",
    "style aside": "lets write it like a human like me",
    "asks who I am": "the marketplace form asks which company I am etc.",
    "terminal, command": 'user@host demo % lnk remember "I prefer tabs over spaces" ~/link --type preference',
    "terminal, output": "Title: I prefer tabs over spaces\nPath: wiki/memories/i-prefer-tabs-over-spaces.md",
    "agent text, pasted": "Following the rule literally would never list that court, which is the outcome you asked me to avoid.",
    "agent text, questions": "Here are the questions I need answered before the design.",
    "defect note": "Search: it still doesn't index our approval records.",
    "brief, tone": _BRIEF.format("We do not want encouragement or a generic brainstorm."),
    "brief, default": _BRIEF.format("Do not validate our investment by default."),
    "brief, absolute": _BRIEF.format("Never include private data or file contents in your report."),
    "brief, need": _BRIEF.format("I need a skeptical, evidence-based answer about the architecture."),
    "every time, complaint": "Figure out why it says false every time.",
    "every time, result": "It got there by answering no every time and missed our positives.",
    "every time, measured": "On 120 test files, the full menu exceeded the limit every time.",
    "as a rule, question": "Should we add the goal as a rule so it does not wander",
    "always, history": "I mean i always signed in like this.",
    "never, history": "I never used that library.",
    "decided, recalling": "Wait I thought we decided on a name and you even drew the logo.",
    "like, product": "i like the new factory",
    "like, all above": "I like all suggested above.",
    "reassurance": "I mean don't worry.",
    "task, after a lead-in": "ok so do not stop until all of it is complete.",
    "code, pasted": 'Never load the model.\"\"\"\nimport json\nimport os',
    "list, training log": (
        "[3/5] train base model:\nstep 0001/1000 | train 6.38\nstep 0166/1000 | train 5.70\nstep 0332/1000 | train 5.60"
    ),
    "list, form letter": (
        "To proceed with the review, we kindly request the following information:\n"
        "1. Please provide more details about your use case.\n"
        "2. Have you created a website for your project?\n3. Please share the link."
    ),
    "list, feature tour": (
        "## What it does:\n1. Open the app and pick a garden. One press.\n"
        "2. Something grows: a fern, a weed, a rose.\n3. Read three signs on the screen."
    ),
    "list, test script": (
        "TEST ENVIRONMENT:\n1. Start a fresh browser session.\n"
        "2. Confirm that the client supports the tool.\n3. Do not install the plugin."
    ),
    "list, files": "Read only these files:\n1. `data/labels.md`\n2. `docs/protocol.md`\n3. `artifacts/packet.jsonl`",
    "list, concepts": (
        "A worker may join the batch only if:\n1. It reads nothing that is unfinished\n"
        "2. It writes where no one else is writing\n3. The batch has room"
    ),
    "list, sign-in": (
        "To authenticate, please:\n1. Go to https://example.com/device\n2. Enter the code shown\n3. Authorize the app"
    ),
    "list, results": "Check results:\n1. lint passed\n2. typecheck passed\n3. test passed",
    "list, options": "Available tracks:\n1. The Builder\n2. The Partner\n3. The Enterprise Fleet",
}

# Turns that state something durable, with a cue a person would use.
RULES: dict[str, str] = {
    "prefer": "I prefer short commit messages without a body.",
    "prefer, typo-ish": "i prefer pnpm over npm in all my projects",
    "prefer, plural": "we prefer plain SQL over an ORM here",
    "always, after": "And we always push to the develop branch after we finish a feature.",
    "always, imperative": "Always run the linter before you commit.",
    "never, imperative": "Never force push a shared branch.",
    "never, first person": "I never want tests that hit the network.",
    "from now on": "From now on, put new scripts in the tools folder.",
    "going forward": "going forward use structlog for logging",
    "by default": "By default, write answers in plain English.",
    "every time": "Every time you change the schema, regenerate the client.",
    "whenever": "Whenever the containers start, the dashboard should be up too.",
    "don't ever": "Don't ever commit the .env file.",
    "as a rule": "As a rule, do not add a dependency for something under fifty lines.",
    "decided": "We decided to keep the API on version one until spring.",
    "agreed": "we agreed that Priya signs off every release",
    "only": "I only merge to main after CI passes.",
    "want, every": "I want a test for every bug you fix.",
    "want, always": "I always want to see the diff before you commit.",
    "like, practice": "I like small pull requests with one change each.",
    "role": "I work in cloud architecture.",
    "role, negative": "I am not a full-time front end engineer.",
    "project uses": "This repo uses pnpm, not npm.",
    "project, requires": "The project requires Python 3.9 or newer.",
    "rule in a chat": "that looks good. from now on name branches feat/topic. can you run the tests again",
    "rule in a brief": _BRIEF.format("From now on, always cite the file and line for each finding."),
    "every time, report": "every time you finish a task tell me what changed",
    "as a rule, we": "As a rule we squash before merging.",
    "by default, use": "use the small model by default",
    "whenever, summarise": "Whenever I paste a log, you should summarise it first.",
    "only want": "i only want one question at a time",
    "agents should": "Agents should never edit generated files.",
    "must always": "Our tests must always run offline.",
    "you should always": "you should always ask me before deleting anything",
    "should never": "Commit messages should never mention the tool that wrote them.",
    "make sure, every": "make sure every release has a changelog entry, always",
    "reversal": "I don't prefer long summaries anymore, keep them to three lines.",
    "never, second clause": "Releases ship from the main branch; never deploy from a feature branch.",
    "stopped": "We don't use Redis anymore, sessions live in Postgres.",
    "no longer": "we no longer support Python 3.8",
    "like to": "I like to see the failing test before the fix.",
    "recipe, how we": (
        "Here is how we cut a release:\n1. Merge develop into main\n2. Tag the version\n3. Publish the package"
    ),
    "recipe, to": "To hotfix production:\n1. Branch from the last tag\n2. Cherry-pick the fix\n3. Deploy from the tag",
    "recipe, steps": "Steps to add a migration:\n1. Create the file\n2. Run it on staging\n3. Update the schema dump",
}

# The same kind of rule with no cue word.
CORRECTIONS: dict[str, str] = {
    "cost": "dont use the biggest model for this. too expensive",
    "who commits": "just saying ill do the commits and pushes",
    "attribution": "also no tool credits in the pr",
    "look": "the dashes look machine written, take them out of everything",
    "tooling": "no, use uv not pip",
    "tone": "shorter please, i dont read long answers",
    "place": "scripts go in tools, not in the root",
    "scope": "you keep touching the lock file. leave it alone",
}

JUNK_CEILING = 0
RULES_FLOOR = len(RULES)


def proposals(turn: str) -> list[dict]:
    return propose_memories_from_text(f"User: {turn}", [], source="eval", limit=20)["proposals"]


def is_routine(proposal: dict) -> bool:
    return not proposal_attention(proposal, records=[], meta={}, mined_from_user_turns=True)


def evaluate() -> dict:
    junk = {label: proposals(turn) for label, turn in JUNK.items()}
    rules = {label: proposals(turn) for label, turn in RULES.items()}
    plain = {label: proposals(turn) for label, turn in CORRECTIONS.items()}
    noisy = {label: [p["memory"] for p in found] for label, found in junk.items() if found}
    return {
        "junk_turns": len(JUNK),
        "junk_turns_proposed": len(noisy),
        "junk_marked_routine": sum(1 for found in junk.values() for p in found if is_routine(p)),
        "rule_turns": len(RULES),
        "rules_proposed": sum(1 for found in rules.values() if found),
        "rules_marked_routine": sum(1 for found in rules.values() if any(is_routine(p) for p in found)),
        "plain_corrections": len(CORRECTIONS),
        "plain_corrections_proposed": sum(1 for found in plain.values() if found),
        "noisy": noisy,
        "missed_rules": [label for label, found in rules.items() if not found],
        "missed_corrections": [label for label, found in plain.items() if not found],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    result = evaluate()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"junk turns that still produce a proposal   {result['junk_turns_proposed']}/{result['junk_turns']}")
        print(f"junk proposals marked routine              {result['junk_marked_routine']}")
        print(f"stated rules proposed                      {result['rules_proposed']}/{result['rule_turns']}")
        print(f"plain corrections proposed (no cue word)   "
              f"{result['plain_corrections_proposed']}/{result['plain_corrections']}")
        if args.verbose:
            for label, found in result["noisy"].items():
                print(f"  junk    {label}: {found}")
            for label in result["missed_rules"]:
                print(f"  missed  {label}")
    broken = result["junk_turns_proposed"] > JUNK_CEILING or result["rules_proposed"] < RULES_FLOOR
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
