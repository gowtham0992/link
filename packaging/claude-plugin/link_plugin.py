"""Entry point for Link's Claude Code plugin: `python3 link_plugin.py <hook event>`.

The plugin carries Link's whole runtime (standard library only, nothing to
install) and uses the same workspace as every other way of installing Link:
$LINK_WORKSPACE, or ~/link. So memory reviewed here reaches your other
agents, and stays when the plugin is removed.

What this file adds to the CLI's own hooks:

- It steps aside when `lnk setup` already put Link's hooks in Claude Code's
  settings. Both running would brief, capture and ask twice.
- The first session creates the workspace, and tells the person once what
  their agents already remember (`lnk checkup`, read-only).
- It never fails a session: any error is a line on stderr and exit code 0.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / "runtime"
WELCOME_MARK = "welcomed"
# Seconds the first-run checkup may spend on git history.
CHECKUP_BUDGET_SECONDS = 3.0
# session-end again, in a process of its own (see finish_in_background).
WORKER = "--worker"


def workspace() -> Path:
    return Path(os.environ.get("LINK_WORKSPACE") or (Path.home() / "link")).expanduser()


def is_workspace(target: Path) -> bool:
    """Link's own wiki is in there, not just a folder someone called wiki."""
    return any((target / "wiki" / name).exists() for name in ("memories", "_link_schema.json", "_backlinks.json"))


def installed_by_setup(event: str) -> bool:
    """Link's own hook for this event is already in Claude Code's user settings."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude")).expanduser()
    try:
        raw = (config / "settings.json").read_text(encoding="utf-8")
        if " hook " + event not in raw:
            return False
        settings = json.loads(raw)
    except (OSError, ValueError):
        return False
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    if not isinstance(hooks, dict):
        return False
    from link_core.agent_hooks import _is_link_hook_command

    return any(
        _is_link_hook_command(entry.get("command"), event)
        for groups in hooks.values() if isinstance(groups, list)
        for group in groups if isinstance(group, dict)
        for entry in group.get("hooks") or [] if isinstance(entry, dict)
    )


def create_workspace(target: Path) -> str:
    """Make the workspace on first use; "" when ready, else why it was left alone."""
    if is_workspace(target):
        return ""
    if target.exists() and (not target.is_dir() or any(item.name != ".DS_Store" for item in target.iterdir())):
        return (f"Link is installed but idle: {target} exists and is not a Link workspace, so it was left alone. "
                "Set LINK_WORKSPACE to another folder to start.")
    import link

    with contextlib.redirect_stdout(io.StringIO()):
        link.init_wiki(target)
    return "" if is_workspace(target) else f"Link could not create its workspace at {target}."


def welcome(event: dict) -> str:
    """What to tell the person the first time, or "" ever after."""
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not data:
        return ""
    mark = Path(data) / WELCOME_MARK
    if mark.exists():
        return ""
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text("", encoding="utf-8")  # first: a slow or failing checkup is not retried every session
    from link_core.checkup import checkup_headline, run_checkup
    from link_core.provenance import detect_repo_root

    folder = Path(str(event.get("cwd") or os.getcwd()))
    report = run_checkup(detect_repo_root(folder) or folder, budget_seconds=CHECKUP_BUDGET_SECONDS)
    return (f"Link is on. {checkup_headline(report)} Run /link:checkup to see it. "
            "From now on sessions propose memories and nothing is saved until you say yes.")


def run_cli_hook(event: str, raw: str, target: Path) -> str:
    import link

    out = io.StringIO()
    stdin, sys.stdin = sys.stdin, io.StringIO(raw)
    try:
        with contextlib.redirect_stdout(out):
            link.main(["hook", event, str(target)])
    finally:
        sys.stdin = stdin
    return out.getvalue()


def finish_in_background(raw: str) -> None:
    """Run the session-end capture in a process that outlives this hook.

    Claude Code gives a plugin's session-end hooks 1.5 seconds in all, and
    the timeout in hooks.json does not raise that. Reading a transcript on a
    slow machine can take longer, and the session's proposals would be lost.
    """
    options: dict = {"start_new_session": True}
    if sys.platform == "win32":
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    worker = subprocess.Popen(
        [sys.executable, str(HERE / "link_plugin.py"), "session-end", WORKER],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
    if worker.stdin is not None:
        worker.stdin.write(raw.encode("utf-8"))
        worker.stdin.close()


def session_start(raw: str, target: Path) -> None:
    try:
        event = json.loads(raw or "{}")
    except ValueError:
        event = {}
    problem = create_workspace(target)
    if problem:
        print(json.dumps({"systemMessage": problem}))
        return
    brief = run_cli_hook("session-start", raw, target).strip()
    try:
        message = welcome(event if isinstance(event, dict) else {})
    except Exception as exc:  # the greeting is a courtesy; the brief is the job
        print(f"Link checkup failed: {exc}", file=sys.stderr)
        message = ""
    reply = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": brief}}
    if message:
        reply["systemMessage"] = message
    print(json.dumps(reply))


def main(argv: list) -> int:
    event = argv[0] if argv else ""
    sys.path[:0] = [str(RUNTIME), str(RUNTIME / "mcp_package")]
    # bin/ is on the session's PATH, so every command Link suggests is `lnk`.
    os.environ.setdefault("LINK_CLI_COMMAND", "lnk")
    try:
        if installed_by_setup(event):
            return 0
        from link_core.tool_hooks import use_utf8_streams

        use_utf8_streams()
        target = workspace()
        if event == "session-start":
            session_start(sys.stdin.read(), target)
            return 0
        if not is_workspace(target):
            return 0
        if event in ("pre-tool", "post-tool"):
            import link_hook

            return link_hook.main(["hook", event, str(target)])
        raw = sys.stdin.read()
        if event == "session-end" and WORKER not in argv:
            finish_in_background(raw)
            return 0
        sys.stdout.write(run_cli_hook(event, raw, target))
    except (Exception, SystemExit) as exc:  # a usage error exits 2, which Claude Code reads as "block"
        print(f"Link {event} hook failed: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
