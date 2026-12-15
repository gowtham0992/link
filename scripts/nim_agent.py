#!/usr/bin/env python3
"""Run the behavioral A/B on models hosted by NVIDIA NIM.

A benchmark tool, not part of Link: Link itself makes no network calls, and
this file is not in the package or the plugin. What it sends is the
benchmark's own prompts, built from made-up memories, never your workspace.

All models, one table, one results file:

    python3 scripts/nim_agent.py --ab                # says what it would do
    python3 scripts/nim_agent.py --ab --yes          # does it

One model as an --agent-command (a prompt on stdin, the answer on stdout):

    python3 scripts/eval_behavior_ab.py --mode live --yes \\
        --agent-command "python3 scripts/nim_agent.py --model qwen/qwen4-35b-a3b"

The key comes from NVIDIA_API_KEY; with --ab it is asked for, without
showing it, when that is not set. It is never an argument, printed or saved.
NIM_BASE_URL points at a NIM you host yourself.
"""
from __future__ import annotations

import argparse
import getpass
import http.client
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://integrate.api.nvidia.com/v1"
# Three makers, so the result is not one model family's habit.
MODELS = ("qwen/qwen4-35b-a3b", "mistralai/mistral-large-4-1t-a52b", "nvidia/nemotron-3.5-lightning-30b-a3b")
CALLS_PER_MODEL = 25  # 12 scenarios, with and without Link, and one canary
MAX_TOKENS = 8192  # reasoning models spend most of it before they answer
TOTAL_SECONDS = 280.0  # every retry included; the A/B gives up on a call at 300
EMPTY_TRIES = 4
NO_ANSWER = "(no answer:"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class NimError(RuntimeError):
    """The model could not be asked: an access, quota or network problem."""


class NoAnswer(Exception):
    """The model replied, but not with a whole answer. That is its result, not an outage."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would send the Authorization header on to wherever a redirect points."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def base_url() -> str:
    url = (os.environ.get("NIM_BASE_URL") or BASE_URL).rstrip("/")
    parts = urllib.parse.urlsplit(url)
    local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise NimError("NIM_BASE_URL must be https, or http on this machine")
    return url


def answer_text(payload: object) -> str:
    """The model's answer without its reasoning; NoAnswer when there is no whole one."""
    try:
        choice = payload["choices"][0]  # type: ignore[index]
        message = choice["message"]
        content = message.get("content") or ""
        finish = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise NimError("the reply is not a chat completion") from exc
    if finish == "length":
        raise NoAnswer(f"cut off at {MAX_TOKENS} tokens")
    text = re.sub(r"<think>.*?</think>", "", str(content), flags=re.S)
    text = text.rsplit("</think>", 1)[-1].strip()  # some templates leave out the opening tag
    if not text:
        # Says what did come back (a tool call, reasoning alone), never its text.
        filled = sorted(name for name, value in message.items() if value and name != "role")
        raise NoAnswer(f"finish_reason {finish}, reply has {', '.join(filled) or 'nothing'}")
    return text


def _retry_after(headers: object, attempt: int) -> float:
    try:
        return max(0.0, float(headers.get("Retry-After")))  # type: ignore[attr-defined]
    except (AttributeError, TypeError, ValueError):
        return float(2 ** attempt)


def ask(model: str, prompt: str, key: str, *, total_seconds: float = TOTAL_SECONDS) -> str:
    request = urllib.request.Request(
        base_url() + "/chat/completions",
        data=json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                         "temperature": 0, "max_tokens": MAX_TOKENS, "stream": False}).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Accept": "application/json"},
    )
    opener = urllib.request.build_opener(_NoRedirect)
    deadline = time.monotonic() + total_seconds
    attempt = 0
    while True:
        attempt += 1
        wait = float(2 ** attempt)
        try:
            with opener.open(request, timeout=max(1.0, deadline - time.monotonic())) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return answer_text(payload)
        except urllib.error.HTTPError as exc:
            detail = exc.read(2000).decode("utf-8", "replace").replace(key, "[key]")
            problem = f"HTTP {exc.code} from {model}: {' '.join(detail.split())[:150]}"
            if exc.code not in RETRY_STATUS:
                raise NimError(problem) from None
            wait = _retry_after(exc.headers, attempt)
        except NoAnswer:
            if attempt >= EMPTY_TRIES or time.monotonic() >= deadline:
                raise
            continue
        except ValueError:
            raise NimError(f"{model} did not reply with JSON") from None
        except (OSError, http.client.HTTPException) as exc:  # URLError, timeouts, a dropped reply
            problem = f"no connection to {model}: {str(getattr(exc, 'reason', exc))[:150]}"
        if time.monotonic() + wait >= deadline:
            raise NimError(f"{problem} (tried {attempt} times)")
        time.sleep(wait)


def run_ab(models: list[str], key: str, out: Path) -> int:
    """The A/B for each model in turn. Results are saved after each, so a later failure loses nothing."""
    env = {**os.environ, "NVIDIA_API_KEY": key}
    results: list[dict[str, object]] = []
    for model in models:
        print(f"{model}: {CALLS_PER_MODEL} calls ...", file=sys.stderr, flush=True)
        command = shlex.join([sys.executable, str(Path(__file__).resolve()), "--model", model])
        done = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "eval_behavior_ab.py"), "--mode", "live", "--yes", "--json",
             "--timeout", "300", "--agent-command", command],
            capture_output=True, text=True, encoding="utf-8", env=env, check=False)
        try:
            report = json.loads(done.stdout) if done.returncode == 0 else None
        except ValueError:
            report = None
        if report is None:
            results.append({"agent": model, "not_scored": done.stderr.replace(key, "[key]").strip()[-400:]})
        else:
            report["agent"] = model  # not the command, which holds this machine's paths
            results.append(report)
        out.write_text(json.dumps({"provider": "NVIDIA NIM",
                                   "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                   "temperature": 0, "results": results}, indent=2) + "\n", encoding="utf-8")
    print(f"\n{'model':44} {'without Link':13} {'with Link':9}")
    for row in results:
        if "not_scored" in row:
            print(f"{row['agent']!s:44} not scored: {row['not_scored']}")
        else:
            total = row["scenarios"]
            print(f"{row['agent']!s:44} {str(row['without_link_correct']) + '/' + str(total):13} "
                  f"{row['with_link_correct']}/{total}")
            blank = [f"{r['scenario']} {'with' if side == 'b' else 'without'} Link"
                     for r in row["rows"] for side in "ab"  # type: ignore[attr-defined]
                     if r[f"{side}_answer"].startswith(NO_ANSWER)]
            if blank:
                print(f"{'':44} left blank, scored wrong: {', '.join(blank)}")
    print(f"\nSaved to {out}")
    return 1 if any("not_scored" in row for row in results) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", action="append", default=[], help="a NIM model id; repeat it with --ab")
    parser.add_argument("--ab", action="store_true", help="run the with/without-Link A/B on each model")
    parser.add_argument("--yes", action="store_true", help="with --ab: actually make the calls")
    parser.add_argument("--out", default="nim-ab-results.json", help="with --ab: where to save the results")
    args = parser.parse_args()
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    key = os.environ.get("NVIDIA_API_KEY", "").strip()

    if args.ab:
        models = list(dict.fromkeys(args.model or MODELS))
        if not args.yes:
            print(f"would make {len(models) * CALLS_PER_MODEL} calls with your NVIDIA key, "
                  f"{CALLS_PER_MODEL} to each of: {', '.join(models)}\nRe-run with --yes to do it.",
                  file=sys.stderr)
            return 2
        if not key and sys.stdin.isatty():
            key = getpass.getpass("NVIDIA API key (not shown, not saved): ").strip()
    elif len(args.model) != 1:
        print("give one --model, or --ab", file=sys.stderr)
        return 2
    if not key:
        print("set NVIDIA_API_KEY", file=sys.stderr)
        return 2
    if args.ab:
        return run_ab(models, key, Path(args.out).resolve())
    try:
        print(ask(args.model[0], sys.stdin.read(), key))
    except NoAnswer as exc:
        # One question a model leaves blank is scored as a miss; failing here would discard its other answers.
        print(f"{NO_ANSWER} {exc})")
    except NimError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
