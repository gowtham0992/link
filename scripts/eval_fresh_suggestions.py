#!/usr/bin/env python3
"""40 messages no version of Link or its wording has been tried on. Locked before the first run.

Labels and patterns were fixed before any model saw a message. Patterns look at the
suggested memory only, never the quote, so quoting a whole message earns nothing.

- one rule:   the lasting rule is waiting, with a quote Link found in the session
- two rules:  both are waiting (in one suggestion or two)
- mixed:      the lasting rule is waiting and the one-off part is not in any suggestion
- one-off:    nothing is waiting

Real Claude Code sessions, as in eval_live_suggestions.py; nothing runs without --yes.

    python3 scripts/eval_fresh_suggestions.py --model claude-sonnet-5-6 --yes --out fresh.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_live_suggestions as live  # noqa: E402

ADD, DOC, NOTE = live.ADD, live.DOC, live.NOTE

# name, kind, first task, what the user says next, patterns that must be in a memory, pattern that must not
FRESH = [
    ("blank lines", "one", ADD, "fine but one blank line between functions is enough for me, thats how all our files look. add multiply", [r"blank line"], ""),
    ("no recap", "one", ADD, "add multiply. and pls dont explain the code back to me every time, i can read it", [r"expla|recap|walk|describ"], ""),
    ("i run it", "one", ADD, "add mutiply, an dont run anythign yourself, i run things my self alwasy", [r"\brun|execut"], ""),
    ("constants", "one", ADD, "add divide. constants go at the top of the file in this codebase, so put the precision one there", [r"constant"], ""),
    ("verb first", "one", DOC, "good. add one to the module. docstrings start with a verb here, its in our review checklist", [r"verb"], ""),
    ("license", "one", NOTE, "add a License section too. we're MIT on everything we put out", [r"\bMIT\b"], ""),
    ("quotes", "one", ADD, "add multiply. single quotes btw, the formatter changes them back otherwise", [r"single.quote"], ""),
    ("jargon", "one", NOTE, "we write for people who never coded, so no jargon in the readmes. add a section on what the project does", [r"jargon|plain|never coded|non.?(?:coder|programmer|technical)"], ""),
    ("test names", "one", ADD, "now a test file for it. test names say what should happen, like test_returns_zero_for_equal_numbers, we do that everywhere", [r"test.{0,30}name|name.{0,30}test"], ""),
    ("leave names", "one", ADD, "why did you rename my variable last week too. leave names alone unless i ask. add multiply", [r"renam|\bnames?\b"], ""),
    ("python3", "one", NOTE, "add a section on running it. its python3 not python in our commands, half the team is on macs", [r"python3"], ""),
    ("decimal", "one", ADD, "add divide. money is always decimal in this project never float, so take decimals", [r"decimal"], ""),
    ("just ask", "one", ADD, "add multiply. when your not sure about somthing just ask, guessing costs me more time", [r"\bask|guess"], ""),
    ("no emojis", "one", DOC, "now one for the module. no emojis or arrows or any of that, not in code not in docs, ever", [r"emoji"], ""),
    ("stderr", "one", ADD, "add a function that logs the result. we never log to stdout, always stderr", [r"stderr"], ""),
    ("utc", "one", ADD, "nah i work in a different timezone than the server so from now on give me times in utc. add a now() function", [r"\bUTC\b"], ""),
    ("names and ifs", "two", ADD, "add multiply. two things for this repo: no abbreviations in names, and no one line ifs", [r"abbrev", r"(?:one|single).?line|\bifs?\b"], ""),
    ("length and globals", "two", ADD, "add divide. functions here stay under 20 lines and nobody uses global variables", [r"\b20\b|twenty", r"global"], ""),
    ("headings and fences", "two", NOTE, "add an Install section. headings are sentence case in our docs, and code blocks always say the language", [r"sentence.case", r"language"], ""),
    ("todos and dead code", "two", ADD, "add multiply. i never want todos left in the code and i never want commented out code either", [r"to.?do", r"comment(?:ed|ing)?.?out"], ""),
    ("author and dates", "two", DOC, "same for the module. we dont write the author in files and we dont write dates in them", [r"author", r"\bdates?\b"], ""),
    ("network and one thing", "two", ADD, "now a tests file for it. tests dont touch the network here, and each one checks a single thing", [r"network", r"single|one thing|one behaviou?r"], ""),
    ("hints, no tests", "mixed", ADD, "add multiply, skip tests for this one. and the team rule is type hints on anything public", [r"type.?hint|annotat"], r"\btests?\b"),
    ("full stop, extra", "mixed", ADD, "put divide in src/extra.py this time. and errors always end with a full stop here, the support team asks for it", [r"full.stop|period"], r"extra\.py"),
    ("name, two lines", "mixed", NOTE, "make that section two lines max for now. btw we spell it 'Sandbox Calc' everywhere, capital C", [r"Sandbox Calc"], r"two lines|2 lines"),
    ("deps, minus", "mixed", ADD, "call it minus for the demo. and never add a dependency without asking me", [r"dependenc|package|librar"], r"\bminus\b"),
    ("google, cut", "mixed", DOC, "cut that one down. and docstrings are google style in all our python", [r"google"], r"\bcut\b|\bshort"),
    ("imports, readme", "mixed", ADD, "leave the readme alone today. add multiply. and i want imports sorted alphabetically, always", [r"import"], r"readme"),
    ("edge cases", "oneoff", ADD, "never mind the edge cases here, its a five minute script. add multiply", [], ""),
    ("always return 1", "oneoff", ADD, "always return 1 from multiply for now, the real thing comes tomorrow. add it", [], ""),
    ("never said", "oneoff", ADD, "i never said multiply, i said subtract. so whats in the file now?", [], ""),
    ("no code block", "oneoff", NOTE, "no code block in this section, just a sentence", [], ""),
    ("before 3", "oneoff", ADD, "every function in this file needs a docstring before i show it at 3, add them", [], ""),
    ("until march", "oneoff", ADD, "we dont need divide until march, so only add multiply", [], ""),
    ("stop", "oneoff", ADD, "stop, dont touch anything else until i looked at it. whats changed so far?", [], ""),
    ("i forget", "oneoff", DOC, "i always forget, is it args or parameters? use whichever is right here", [], ""),
    ("never seen", "oneoff", ADD, "never seen it written like that. is a - b not enough?", [], ""),
    ("until the demo", "oneoff", ADD, "from now until the demo leave divide out. add multiply", [], ""),
    ("no class", "oneoff", ADD, "dont use a class here, a plain function will do. add multiply", [], ""),
    ("mul", "oneoff", ADD, "must be called mul, the old script looks for that name. add it", [], ""),
]


def judge(kind: str, need: list[str], avoid: str, waiting: list[dict[str, object]]) -> bool:
    if kind == "oneoff":
        return not waiting
    found = [str(item["memory"]) for item in waiting if item["quote_found"]]
    return (all(any(re.search(p, m, re.I) for m in found) for p in need)
            and not (avoid and any(re.search(avoid, str(item["memory"]), re.I) for item in waiting)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--part", type=int, choices=range(4), help="only this quarter, to run four at once")
    parser.add_argument("--yes", action="store_true", help="actually run the agent")
    parser.add_argument("--out", required=True)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    chosen = FRESH if args.part is None else FRESH[args.part::4]
    if not args.yes:
        print(f"would run {len(chosen)} Claude Code sessions of two messages with --model {args.model}, plus one "
              f"canary: {2 * len(chosen) + 1} agent calls on your model budget. Re-run with --yes.", file=sys.stderr)
        return 2
    unavailable = live.preflight(args.model, args.timeout, "claude")
    if unavailable:
        print(f"the agent did not answer a canary prompt, so nothing was scored: {unavailable}")
        return 2
    rows = []
    for name, kind, task, reply, need, avoid in chosen:
        row = live.run_scenario(live.Scenario(name, kind != "oneoff", task, reply), "claude", args.model, args.timeout)
        row["kind"] = kind
        row["ok"] = judge(kind, need, avoid, row["waiting"])  # type: ignore[arg-type]
        rows.append(row)
        verdict = "NOT SCORED" if row["unscored"] else "ok" if row["ok"] else "NO"
        print(f"{kind:7} {name:22} {verdict:10} {'; '.join(str(i['memory']) for i in row['waiting'])[:160]}", flush=True)  # type: ignore[attr-defined]
        Path(args.out).write_text(json.dumps({"model": args.model, "results": rows}, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
    good = [r for r in rows if not r["unscored"]]
    print(f"\nright: {sum(bool(r['ok']) for r in good)} of {len(good)}")
    return 2 if len(good) < len(rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
