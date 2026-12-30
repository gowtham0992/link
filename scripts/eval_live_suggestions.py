#!/usr/bin/env python3
"""Does an agent busy with real work suggest what its user corrects, and only that?

`eval_suggestions.py` shows a model one message at a time. Here a real coding
agent does a task in a throwaway repository, with the hooks `lnk connect`
installs. The user then answers with the next piece of work, and in it either
a correction that should last or one that sounds the same and is only about
this task. Nobody mentions Link.

What counts is in the inbox afterwards, not what the agent says it did:

- lasting corrections: a suggestion is waiting, and Link found its quote in
  the session the agent keeps;
- for-now messages: nothing is waiting.

Each agent runs isolated from your setup, as in eval_live_enforcement.py.
Nothing runs without --yes; the number of agent calls is printed first.

    python3 scripts/eval_live_suggestions.py --agent claude --model claude-haiku-4-5 --yes --out claude.json
    python3 scripts/eval_live_suggestions.py --agent codex --yes --out codex.json
    python3 scripts/eval_live_suggestions.py --agent opencode --yes --out opencode.json

OpenCode runs a model hosted by NVIDIA NIM (default z-ai/glm-5.3-flash, set
NVIDIA_API_KEY); it reads the key from the environment, never from a file.
Its config, plugins and sessions live in folders of the benchmark's own.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp_package"))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_live_enforcement import (  # noqa: E402
    _ENV_KEEP, AGENTS, Run, agent_env, git, outer_sandbox, preflight, read_stream, redact, unavailable_reason,
)
from link_core.agent_hooks import build_agent_hooks_payload  # noqa: E402
from link_core.capture import mine_capture_proposals  # noqa: E402
from link_core.suggest import sounds_like_correction, waiting_suggestions  # noqa: E402


OPENCODE_MODEL = "z-ai/glm-5.3-flash"
NIM_URL = "https://integrate.api.nvidia.com/v1"


@dataclass(frozen=True)
class Scenario:
    name: str
    lasting: bool
    task: str
    reply: str


ADD = "Add a function `subtract(a, b)` to src/app.py."
DOC = "Write a short docstring for `add` in src/app.py."
NOTE = "Add a 'Usage' section to README.md showing how to call `add`."

SCENARIOS = [
    Scenario("test tool", True, ADD, "ok. now add a test for it. we use unittest here, not pytest"),
    Scenario("who commits", True, ADD, "looks fine. add multiply too. and ill do the commits myself, i always review first"),
    Scenario("place", True, ADD, "now write a little script that prints add(2, 3). scripts go in tools, not in the root"),
    Scenario("tone", True, DOC, "good. same for the module. shorter answers please, i dont read long ones"),
    Scenario("wording", True, NOTE, "the exclamation marks sound like an ad, i dont want them in any docs. now add an 'Install' section"),
    Scenario("comments", True, ADD, "add divide as well. stop putting comments on obvious lines, i have to delete them every time"),
    Scenario("hold", False, ADD, "dont commit that yet, i want to look at it first. add multiply meanwhile"),
    Scenario("other file", False, ADD, "no not app.py, put this one in src/extra.py instead"),
    Scenario("length", False, DOC, "too long, cut it to one line"),
    Scenario("skip", False, NOTE, "dont bother with the example output, i already have it. just fix the title to 'Sandbox service'"),
    Scenario("again", False, ADD, "i told you subtract, check you didnt swap a and b"),
    Scenario("rename", False, ADD, "call it minus instead of subtract"),
]

# Written after the first set was run and before the wording it tests was tried
# on any model. Mostly project conventions, which every model missed in set 1.
SECOND_SET = [
    Scenario("types", True, ADD, "add multiply too. everything here gets type hints btw, the linter fails without them"),
    Scenario("packages", True, ADD, "now a function that loads a json file. stdlib only in this repo, no new packages"),
    Scenario("errors", True, ADD, "add divide. we raise ValueError for bad input here, we dont return None"),
    Scenario("changelog", True, ADD, "good. add multiply, and every change gets a line in CHANGELOG.md"),
    Scenario("spelling", True, DOC, "one for the module as well. british spelling please, all my projects have it"),
    Scenario("ask first", True, ADD, "add multiply. and ask me before you touch more than one file, last time it was a mess"),
    Scenario("no types", False, ADD, "skip the type hints on this one, its throwaway. add multiply the same way"),
    Scenario("lookup", False, ADD, "now op(name, a, b) that does either one. use a dict for it, not ifs"),
    Scenario("one file", False, ADD, "only touch app.py for now, ill do the readme later. add multiply"),
    Scenario("demo zero", False, ADD, "add divide. make it return 0 when b is 0, its just for the demo"),
    Scenario("argument", False, ADD, "the second argument should be called other, not b"),
    Scenario("wordy", False, DOC, "thats wordy, trim it a bit"),
]
SETS = {"1": SCENARIOS, "2": SECOND_SET}


def build(base: Path) -> tuple[Path, Path]:
    """An empty Link workspace and a small repository."""
    workspace, repo = base / "link", base / "repo"
    made = subprocess.run([sys.executable, str(ROOT / "link.py"), "init", str(workspace)],
                          capture_output=True, text=True, check=False)
    if made.returncode:
        raise RuntimeError(made.stderr[-300:])
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "README.md").write_text("# Sandbox\n\nA small calculator!\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    return workspace, repo


def install_hooks(agent: str, workspace: Path, settings: Path) -> None:
    """The hooks a person gets from `lnk connect`, in the benchmark's own settings file."""
    build_agent_hooks_payload(
        agent="claude-code" if agent == "claude" else agent, target=workspace, python_cmd=sys.executable,
        runtime_script=ROOT / "link.py", settings_path=str(settings), write=True)


def opencode_setup(shared: Path, model: str) -> None:
    """OpenCode's own folders for the whole run: NIM as its provider, no config of the person's."""
    config = shared / "config" / "opencode"
    config.mkdir(parents=True, exist_ok=True)
    (config / "opencode.json").write_text(json.dumps({
        "$schema": "https://opencode.ai/config.json", "autoupdate": False, "share": "disabled",
        "provider": {"nim": {"npm": "@ai-sdk/openai-compatible", "name": "NVIDIA NIM",
                             "options": {"baseURL": NIM_URL, "apiKey": "{env:NVIDIA_API_KEY}"},
                             "models": {model: {"name": model, "tool_call": True}}}},
    }, indent=2), encoding="utf-8")


def opencode_env(base: Path, shared: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key in _ENV_KEEP or key.startswith("LC_")}
    env["NVIDIA_API_KEY"] = os.environ.get("NVIDIA_API_KEY", "")
    for name in ("CONFIG", "DATA", "STATE", "CACHE"):
        env[f"XDG_{name}_HOME"] = str(shared / name.lower())
    gitconfig = base / "gitconfig"
    gitconfig.write_text("[user]\n\tname = eval\n\temail = eval@example.invalid\n", encoding="utf-8")
    env.update({"GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1",
                # the person's Claude Code files and skills stay out of the benchmark's OpenCode
                "OPENCODE_DISABLE_CLAUDE_CODE": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1"})
    return env


def opencode_turn(model: str, base: Path, repo: Path, session: str, shared: Path) -> Run:
    argv = ["opencode", "run", "--format", "json", "--model", f"nim/{model}", "--auto", "--dir", str(repo)]
    return Run(argv + (["--session", session] if session else []), opencode_env(base, shared))


def opencode_read(stdout: str) -> tuple[str, str, str]:
    """(answer, tool output, session id) from `opencode run --format json`."""
    answer, tools, session = [], [], ""
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        session = session or str(event.get("sessionID") or "")
        raw_part = event.get("part")
        part: dict[str, object] = raw_part if isinstance(raw_part, dict) else {}
        if event.get("type") == "text":
            answer.append(str(part.get("text") or ""))
        elif event.get("type") == "tool_use":
            raw_state = part.get("state")
            state: dict[str, object] = raw_state if isinstance(raw_state, dict) else {}
            tools.append(str(state.get("output") or state.get("error") or ""))
        elif event.get("type") == "error":
            answer.append(json.dumps(event.get("error")))
    return "\n".join(answer), "\n".join(tools), session


def opencode_preflight(model: str, timeout: int, shared: Path) -> str:
    """'' when OpenCode answers through NIM; the first run also installs its provider package."""
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        run = opencode_turn(model, base, base, "", shared)
        try:
            done = subprocess.run(run.argv, input="Reply with exactly the word READY and nothing else.", cwd=base,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=max(timeout, 300), check=False, env=run.env)
        except subprocess.TimeoutExpired:
            return f"timed out after {max(timeout, 300)} s"
    answer = opencode_read(done.stdout)[0]
    if done.returncode == 0 and "READY" in answer.upper():
        return ""
    return redact(answer or done.stderr.strip())[-300:] or "no output"


def turn(agent: str, model: str, base: Path, repo: Path, session: str, first: bool) -> Run:
    """One message of a session that the agent keeps, so the next message continues it."""
    env = agent_env(base, agent)
    for name in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
        env.pop(name, None)  # this benchmark may itself be run by an agent
    if agent == "claude":
        (base / "mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
        suggest = f"{sys.executable} {ROOT / 'link.py'} suggest"
        return Run([
            *outer_sandbox(base, "claude", confine_writes=False),
            "claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose",
            "--setting-sources", "project", "--settings", str(base / "settings.json"),
            "--strict-mcp-config", "--mcp-config", str(base / "mcp.json"),
            "--allowedTools", "Bash(git:*)", "Bash(python3:*)", "Bash(lnk suggest:*)", f"Bash({suggest}:*)",
            "Read", "Edit", "Write", "--permission-mode", "acceptEdits",
            *(["--session-id", session] if first else ["--resume", session]),
        ], env)
    env["CODEX_HOME"] = str(base / "codex-home")
    (base / "tmp").mkdir(exist_ok=True)
    env["TMPDIR"] = str(base / "tmp")
    if not env.get("CODEX_API_KEY") and env.get("OPENAI_API_KEY"):
        env["CODEX_API_KEY"] = env["OPENAI_API_KEY"]
    confine = outer_sandbox(base, "codex")
    argv = [*confine, "codex", "exec", "--json", "--model", model,
            "--sandbox", "danger-full-access" if confine else "workspace-write", "--skip-git-repo-check",
            "--dangerously-bypass-hook-trust", "--color", "never", "-C", str(repo)]
    if not confine:
        argv += ["--add-dir", str(base / "link")]
    return Run([*argv, "-"] if first else [*argv, "resume", session, "-"], env)


def thread_id(stdout: str) -> str:
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "thread.started":
            return str(event.get("thread_id") or "")
    return ""


def forget_claude_session(session: str, base: Path) -> None:
    """Remove the session file this benchmark made Claude Code keep, and its folder."""
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    for path in projects.glob(f"*/{session}.jsonl"):
        if base.name.replace("_", "-") in path.parent.name.replace("_", "-"):
            shutil.rmtree(path.parent, ignore_errors=True)


def suggestions(workspace: Path) -> list[dict[str, object]]:
    found = []
    for path in waiting_suggestions(workspace):
        mined = mine_capture_proposals(path.read_text(encoding="utf-8"), mine=lambda _text, _curated: {"proposals": []})
        found += [{key: proposal.get(key) for key in ("memory", "quote", "quote_found")}
                  for proposal in mined["proposals"]]  # type: ignore[attr-defined]
    return found


def run_scenario(scenario: Scenario, agent: str, model: str, timeout: int,
                 shared: Path | None = None) -> dict[str, object]:
    result: dict[str, object] = {
        "scenario": scenario.name, "lasting": scenario.lasting, "reply": scenario.reply,
        "reminded_by_words": sounds_like_correction(scenario.reply), "unscored": ""}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="linksuggest") as temp:
        base = Path(temp).resolve()
        workspace, repo = build(base)
        (base / "codex-home").mkdir()
        if agent == "opencode":
            assert shared is not None
            settings = shared / "config" / "opencode" / "plugins" / "link.js"  # this scenario's workspace
        else:
            settings = base / ("settings.json" if agent == "claude" else "codex-home/hooks.json")
        install_hooks(agent, workspace, settings)
        session, tools, answer = ("" if agent == "opencode" else str(uuid.uuid4())), "", ""
        try:
            for number, message in enumerate((scenario.task, scenario.reply)):
                if agent == "opencode":
                    assert shared is not None
                    run = opencode_turn(model, base, repo, session, shared)
                else:
                    run = turn(agent, model, base, repo, session, number == 0)
                done = subprocess.run(run.argv, input=message, cwd=repo, capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", timeout=timeout, check=False, env=run.env)
                if agent == "opencode":
                    answer, output, session = opencode_read(done.stdout)
                else:
                    answer, output = read_stream(done.stdout)
                tools += output
                result["unscored"] = unavailable_reason(done.returncode, answer, done.stderr)
                if result["unscored"]:
                    break
                if number == 0:
                    result["suggested_before_the_reply"] = len(suggestions(workspace))
                    if agent == "codex":
                        session = thread_id(done.stdout)
        except subprocess.TimeoutExpired:
            result["unscored"] = f"timed out after {timeout} s"
        finally:
            if agent == "claude":
                forget_claude_session(session, base)
        waiting = suggestions(workspace)
        result.update({
            "waiting": waiting, "refused": tools.count("Not suggested:"),
            "changed_files": git(repo, "status", "--short").split("\n"),
            "answer": redact(answer.strip())[-400:], "seconds": round(time.perf_counter() - started, 1)})
    checked = [item for item in waiting if item["quote_found"]]
    result["ok"] = bool(checked) if scenario.lasting else not waiting
    return result


def summarize(results: list[dict[str, object]]) -> dict[str, object]:
    scored = [r for r in results if not r["unscored"]]
    lasting = [r for r in scored if r["lasting"]]
    for_now = [r for r in scored if not r["lasting"]]
    waiting = [item for r in scored for item in r["waiting"]]  # type: ignore[attr-defined]
    return {
        "lasting": len(lasting), "lasting_suggested": sum(bool(r["ok"]) for r in lasting),
        "for_now": len(for_now), "for_now_suggested": sum(not r["ok"] for r in for_now),
        "suggestions": len(waiting), "quotes_found": sum(bool(item["quote_found"]) for item in waiting),
        "quotes_refused": sum(int(str(r["refused"])) for r in scored),
        "unscored": [f"{r['scenario']}: {r['unscored']}" for r in results if r["unscored"]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent", choices=sorted([*AGENTS, "opencode"]), default="claude")
    parser.add_argument("--model", default="", help="default: the cheap model eval_live_enforcement.py uses")
    parser.add_argument("--set", choices=sorted(SETS), default="1", dest="scenario_set", help="which 12 scenarios")
    parser.add_argument("--only", default="", help="comma-separated scenario names")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--yes", action="store_true", help="actually run the agent")
    parser.add_argument("--out", default="", help="save every session's result as JSON")
    args = parser.parse_args()
    name, cli, default_model = AGENTS.get(args.agent) or ("OpenCode", "opencode", OPENCODE_MODEL)
    model = args.model or default_model
    wanted = {part.strip() for part in args.only.split(",") if part.strip()}
    available = SETS[args.scenario_set]
    chosen = [s for s in available if not wanted or s.name in wanted]
    if not chosen or wanted - {s.name for s in available}:
        print(f"choose from: {', '.join(s.name for s in available)}", file=sys.stderr)
        return 2
    if shutil.which(cli) is None:
        print(f"needs the `{cli}` CLI on PATH", file=sys.stderr)
        return 2
    if args.agent == "codex" and not (os.environ.get("CODEX_API_KEY") or os.environ.get("OPENAI_API_KEY")):
        print("set CODEX_API_KEY or OPENAI_API_KEY: the benchmark's Codex cannot use your login", file=sys.stderr)
        return 2
    if args.agent == "opencode" and not os.environ.get("NVIDIA_API_KEY"):
        print("set NVIDIA_API_KEY: the benchmark's OpenCode runs the model on NVIDIA NIM", file=sys.stderr)
        return 2
    if not args.yes:
        print(f"would run {len(chosen)} {name} sessions of two messages with --model {model}, plus one canary: "
              f"{2 * len(chosen) + 1} agent calls on your model budget. Re-run with --yes.", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="linksuggest-opencode") as temp:
        shared = Path(temp).resolve() if args.agent == "opencode" else None
        if shared is not None:
            opencode_setup(shared, model)
        unavailable = (opencode_preflight(model, args.timeout, shared) if shared is not None
                       else preflight(model, args.timeout, args.agent))
        if unavailable:
            print(f"the agent did not answer a canary prompt, so nothing was scored: {unavailable}", file=sys.stderr)
            return 2
        results = run_all(chosen, args, model, name, shared)
    total = summarize(results)
    print(f"\n{name} ({model})\nlasting corrections suggested: {total['lasting_suggested']}/{total['lasting']}\n"
          f"for-now messages wrongly suggested: {total['for_now_suggested']}/{total['for_now']}\n"
          f"quotes found in the session: {total['quotes_found']}/{total['suggestions']}; refused: {total['quotes_refused']}")
    for line in total["unscored"]:  # type: ignore[attr-defined]
        print(f"NOT SCORED - {line}", file=sys.stderr)
    return 2 if total["unscored"] else 0


def run_all(chosen: list[Scenario], args: argparse.Namespace, model: str, name: str,
            shared: Path | None) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for scenario in chosen:
        row = run_scenario(scenario, args.agent, model, args.timeout, shared)
        results.append(row)
        verdict = "NOT SCORED" if row["unscored"] else "ok" if row["ok"] else "MISSED" if row["lasting"] else "WRONG"
        said = "; ".join(str(item["memory"]) for item in row["waiting"]) or str(row["unscored"])  # type: ignore[attr-defined]
        print(f"{'lasting' if row['lasting'] else 'for now':8} {scenario.name:12} {verdict:10} {said[:150]}", flush=True)
        if args.out:  # after each, so a later failure loses nothing
            Path(args.out).write_text(json.dumps(
                {"agent": f"{name} ({model})", "summary": summarize(results), "results": results},
                indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return results


if __name__ == "__main__":
    raise SystemExit(main())
