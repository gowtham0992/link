#!/usr/bin/env python3
"""Does the smallest recall packet carry the right memory for a task-sized question?

Track 1 asks short queries. People ask agents longer things: "Which tool
should check the style of the new Python service before I push?" A long
question shares stray words with many memories, so a packet of one memory is
easier to get wrong. These 42 questions, one per memory, were written from
the memories' titles alone, before any of them was ranked, and have not been
changed since.

Reports how often the right memory is in the packet, and how many memories
the packet carries, since carrying everything would score 1.0.

Run:  python3 scripts/eval_task_questions.py [--budget micro] [--json]
"""
from __future__ import annotations

import os

os.environ["LINK_SEMANTIC"] = "off"  # deterministic: never load a local model

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "mcp_package"))

from eval_recall_quality import build_corpus  # noqa: E402
from link_core.query import BUDGETS, query_link  # noqa: E402
from link_core.wiki import build_wiki_cache, close_wiki_cache  # noqa: E402

QUESTIONS: tuple[tuple[str, str], ...] = (
    ("ruff-linting", "Which tool should check the style of the new Python service before I push?"),
    ("uv-package-manager", "How do I add a new dependency to the Python project and update the lock file?"),
    ("pytest-over-unittest", "I am writing a new test for the parser, should it be a class or a plain function?"),
    ("prettier-formatting", "The frontend diff has messy whitespace, which tool should format the files?"),
    ("make-targets", "What command should I use to start the dev server and run the test suite?"),
    ("node-version", "The frontend build fails on my laptop, which Node version does it need?"),
    ("docker-compose-dev", "How do I get a local Redis and Postgres running for the new service?"),
    ("precommit-hooks", "What should run automatically on my staged files when I commit a change?"),
    ("commit-style", "How should I write the description for the pull request with these changes?"),
    ("deploy-from-main", "Which branch does a production release have to be deployed from?"),
    ("release-branch-naming", "I need to create a branch for the next release, what should I name it?"),
    ("review-before-merge", "Can I merge this pull request myself, or does somebody have to approve it first?"),
    ("squash-merge", "Should I merge this branch with a merge commit or squash the commits?"),
    ("conventional-commits", "What prefix should the commit message have for a bug fix in the API?"),
    ("no-force-push", "I rebased the develop branch, can I force push it to the shared remote?"),
    ("issue-first", "I want to start a big refactor of the import module, do I open a pull request right away?"),
    ("staging-env", "Can this change go straight to production or does it need to sit on staging first?"),
    ("rollback-procedure", "The new release broke production, how do I roll back to the previous version?"),
    ("secrets-in-vault", "Where should the new service read the API key for the payment client from?"),
    ("terraform-infra", "We need a new storage bucket in the cloud, where do I define that resource?"),
    ("oncall-rotation", "Who handles production alerts this week and where do I leave the handoff notes?"),
    ("logs-in-grafana", "Where do I look at the production logs and metrics for the API service?"),
    ("sqlite-storage", "Which database should the desktop module use to store data on the local machine?"),
    ("postgres-production", "Which database engine and version should I test the production query against?"),
    ("migrations-alembic", "I need to add a column to the users table, how should I change the database schema?"),
    ("no-pii-logs", "Can I log the customer email address when a request to the service fails?"),
    ("backups-nightly", "How long do we keep the database backups and are they encrypted?"),
    ("no-cloud-sync", "Can I sync the agent memory folder to a cloud drive so the team can share it?"),
    ("short-answers", "How long should my answers be and should I include the sources I used?"),
    ("release-notes-short", "What should I write in the notes for the new release and how long should they be?"),
    ("morning-syncs", "What time of day should I schedule the project meeting with the user?"),
    ("dark-theme", "Which color theme should the screenshots for the new demo page use?"),
    ("tabs-vs-spaces", "Should the new Python module be indented with tabs or with spaces?"),
    ("typed-python", "Does the new Python helper function need type annotations on its arguments?"),
    ("english-docs", "Which language should I write the comments and the documentation for this module in?"),
    ("python-versions", "Which Python versions does the new library module have to run on in CI?"),
    ("api-port-8080", "Which port should the local client use to connect to the backend API service?"),
    ("license-mit", "Can the project import a library that has a GPL license?"),
    ("weekly-release", "On which day does the next release of the project go out to users?"),
    ("meeting-notes-obsidian", "Where should I save the notes from the planning meeting with the customer?"),
    ("customer-sla", "How quickly do we have to answer a support ticket from a paying customer?"),
    ("feature-flags", "How should I ship the new import feature so it is not visible to every user yet?"),
)


def run(budget: str) -> dict[str, object]:
    corpus = build_corpus()
    missed = []
    carried = 0
    with tempfile.TemporaryDirectory(prefix="link-task-questions-") as temp:
        wiki = Path(temp) / "wiki"
        wiki.mkdir()
        (wiki / "index.md").write_text("# Index\n", encoding="utf-8")
        cache = build_wiki_cache(wiki, use_persistent_cache=False)
        try:
            for target, question in QUESTIONS:
                memory = query_link(wiki, question, cache, corpus, budget=budget)["memory"]
                names = [item["name"] for item in memory["items"]]  # type: ignore[index]
                carried += len(names)
                if target not in names:
                    missed.append(target)
        finally:
            close_wiki_cache(cache)
    total = len(QUESTIONS)
    return {"budget": budget, "questions": total, "store_size": len(corpus), "right_memory_in_packet": total - len(missed),
            "mean_memories": round(carried / total, 2), "missed": missed}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--budget", choices=sorted(BUDGETS), default="micro")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = run(args.budget)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Task-sized questions - {report['questions']} questions, {report['store_size']} memories, "
              f"budget: {args.budget}\nright memory in packet: {report['right_memory_in_packet']}/{report['questions']}"
              f"   memories carried: {report['mean_memories']} on average\nmissed: {', '.join(report['missed'])}")  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
