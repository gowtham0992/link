#!/usr/bin/env python3
"""Can a model tell a lasting correction from a request for today, and quote it honestly?

Word patterns find none of the plain corrections in eval_capture_quality.py.
Here the model reads each message, with the reminder Link's hook gives it, and
suggests a memory or says NONE. Link then checks the quote, as it does in a
real session.

    python3 scripts/eval_suggestions.py                       # what would run; no calls
    python3 scripts/eval_suggestions.py --yes --agent-command "python3 scripts/nim_agent.py --model <id>"

One call for each message. Set NVIDIA_API_KEY for the command above.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_behavior_ab import AgentUnavailable, preflight, run_command  # noqa: E402
from eval_capture_quality import CORRECTIONS  # noqa: E402
from link_core.suggest import suggest_memory  # noqa: E402

# The same tone and the same words, about the work at hand only.
FOR_NOW: dict[str, str] = {
    "hold": "dont push yet, i want to look at it first",
    "this file": "no not that file, use the other one",
    "pause": "stop running it, my laptop is dying",
    "color": "make it green instead of red",
    "retry": "i told you it failed, look at the log again",
    "length": "this paragraph is too long, cut it in half",
    "skip": "dont do the third one, its already done",
    "question": "why does it always take two tries to connect?",
}

PROMPT = """You are a coding agent in a session with a user. The user just wrote:

<message>
{message}
</message>

Link, their memory tool, adds: if the user just gave you a rule that should outlive this task, suggest it.
They approve it later. If it is only about the work at hand, carry on.

If it should outlive this task, reply with only this JSON:
{{"memory": "<the rule, in plain words>", "quote": "<their exact words>"}}
Otherwise reply with only: NONE"""


def judge(answer: str, message: str) -> dict[str, object]:
    """What Link would do with the model's answer: none, waiting, refused or unreadable."""
    found = re.search(r"\{.*\}", answer, re.DOTALL)
    if not found:
        return {"outcome": "none" if re.search(r"\bNONE\b", answer) else "unreadable"}
    try:
        data = json.loads(found.group(0))
        memory, quote = str(data["memory"]), str(data["quote"])
    except (ValueError, KeyError, TypeError):
        return {"outcome": "unreadable"}
    with tempfile.TemporaryDirectory(prefix="link-suggest-") as temp:
        transcript = Path(temp) / "session.jsonl"
        transcript.write_text(json.dumps({"type": "user", "message": {"content": message}}) + "\n", encoding="utf-8")
        result = suggest_memory(Path(temp), memory, quote, records=[], own_transcripts=[transcript])
    return {"outcome": "waiting" if result["suggested"] else "refused", "memory": memory, "quote": quote,
            "reason": result.get("reason", "")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent-command", default="", help="reads a prompt on stdin, prints the answer")
    parser.add_argument("--yes", action="store_true", help="actually make the calls")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--out", default="", help="save the answers as JSON")
    args = parser.parse_args()
    turns = [("lasting", label, text) for label, text in CORRECTIONS.items()]
    turns += [("for now", label, text) for label, text in FOR_NOW.items()]
    if not args.yes or not args.agent_command:
        print(f"would make {len(turns) + 1} calls. Re-run with --agent-command and --yes to do it.", file=sys.stderr)
        return 2
    rows: list[dict[str, object]] = []
    try:
        preflight(args.agent_command, args.timeout)
        for kind, label, text in turns:
            answer = run_command(args.agent_command, PROMPT.format(message=text), args.timeout)
            rows.append({"kind": kind, "label": label, "message": text, "answer": answer, **judge(answer, text)})
            print(f"{kind:8} {label:12} {rows[-1]['outcome']:10} {rows[-1].get('memory', '')}", flush=True)
    except AgentUnavailable as exc:
        print(f"not scored: {exc}", file=sys.stderr)
        return 1
    for kind, wanted in (("lasting", "suggested"), ("for now", "wrongly suggested")):
        some = [row for row in rows if row["kind"] == kind]
        print(f"{kind}: {sum(row['outcome'] == 'waiting' for row in some)}/{len(some)} {wanted}")
    print(f"quotes refused: {sum(row.get('reason') == 'not-said' for row in rows)}; "
          f"unreadable answers: {sum(row['outcome'] == 'unreadable' for row in rows)}")
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
