#!/usr/bin/env python3
"""Small Link command runner.

Usage:
  python link.py init [target]
  python link.py serve [target]
  python link.py demo [target]
  python link.py try [target]
  python link.py proof [target]
  python link.py onboard [target]
  python link.py seed [project-dir] [target]
  python link.py welcome [target]
  python link.py prompts [target]
  python link.py status [target]
  python link.py health [target]
  python link.py operations [target]
  python link.py backup [target]
  python link.py restore-backup <backup-name-or-path> [target]
  python link.py compliance-export [target]
  python link.py team-sync [target]
  python link.py share <page-or-memory> [target]
  python link.py snapshot [target]
  python link.py doctor [target]
  python link.py migrate [target]
  python link.py validate [target]
  python link.py ingest <source> [target] --adapter <name> [--apply]
  python link.py ingest-status [target]
  python link.py import-obsidian <vault> [target]
  python link.py remember "memory text" [target]
  python link.py propose-memories <file-or-text> [target]
  python link.py session-end <file-or-text> [target]
  python link.py capture-inbox [target]
  python link.py update-memory <name-or-title> "new memory text" [target]
  python link.py query "task or question" [target]
  python link.py graph-summary ["topic"] [target]
  python link.py benchmark ["query"] [target]
  python link.py brief ["task or question"] [target]
  python link.py recall "query" [target]
  python link.py profile [target]
  python link.py wins [target]
  python link.py memory-audit [target]
  python link.py archive-memory <name-or-title> [target]
  python link.py restore-memory <name-or-title> [target]
  python link.py forget-memory <name-or-title> [target] --confirm
  python link.py memory-inbox [target]
  python link.py memory-log [target]
  python link.py review-memory <name-or-title> [target]
  python link.py explain-memory <name-or-title> [target]
  python link.py rebuild-index [target]
  python link.py rebuild-backlinks [target]
  python link.py verify-mcp [target]
  python link.py connect <agent> [target]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parent
DEFAULT_DEMO_DIR = "link-demo"
DEFAULT_PROOF_DIR = "link-proof"
PROOF_MARKER = ".link-proof"
PROOF_MEMORY_TITLE = "Cross-agent Link proof"
PROOF_MEMORY_TEXT = (
    "For the Link cross-agent proof, remember that local agent memory should be "
    "available to every connected agent through the same local Markdown wiki."
)
SECRET_NAME_PATTERNS = (
    ".env",
    ".env.*",
    ".envrc",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "*.token",
    ".mcpregistry_*",
    "*.key",
    "*.pem",
    "*.p8",
    "*.p12",
    "*.jks",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
    "service-account*.json",
)
SKIP_SCAN_DIRS = {
    ".git",
    ".link-backups",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    "dist",
    "build",
    ".venv",
    "venv",
    "node_modules",
}
SKIP_SCAN_SUFFIXES = {
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".pyc",
    ".tar",
    ".webp",
    ".whl",
    ".zip",
}
_BUNDLED_CORE = ROOT / "mcp_package"
if (_BUNDLED_CORE / "link_core").exists():
    sys.path.insert(0, str(_BUNDLED_CORE))

# The pre-tool and post-tool hooks run around every shell command and file
# access an agent makes. They are decided here, before the rest of the CLI
# loads; anything the fast path does not recognise falls through to it.
# LINK_HOOK_FULL_CLI=1 skips it, so tests and benchmarks can compare the two paths.
if sys.argv[1:2] == ["hook"] and not os.environ.get("LINK_HOOK_FULL_CLI"):
    from link_core.tool_hooks import fast_tool_hook

    _fast_hook_exit = fast_tool_hook(sys.argv[2:])
    if _fast_hook_exit is not None:
        sys.exit(_fast_hook_exit)

from link_core.memory import (
    classify_memory_segment as _core_classify_memory_segment,
    list_recipes as _core_list_recipes,
    render_recipes_text as _core_render_recipes_text,
    is_existing_memory_echo as _core_is_existing_memory_echo,
    add_capture_review_to_brief as _core_add_capture_review_to_brief,
    count_values as _core_count_values,
    default_project_for_target as _core_default_project_for_target,
    forget_memory_page as _core_forget_memory_page,
    mark_memory_reviewed as _core_mark_memory_reviewed,
    memory_brief as _core_memory_brief,
    memory_explanation as _core_memory_explanation,
    memory_inbox as _core_memory_inbox,
    memory_profile as _core_memory_profile,
    memory_audit_report as _core_memory_audit_report,
    memory_audit_next_actions as _core_memory_audit_next_actions,
    memory_records as _core_memory_records,
    is_active_memory as _core_is_active_memory,
    memory_quarantined as _core_memory_quarantined,
    memory_merge_candidates as _core_memory_merge_candidates,
    memory_review_issues as _core_memory_review_issues,
    parse_time_expression as _core_parse_time_expression,
    proposal_fingerprint as _core_proposal_fingerprint,
    memory_summary_line as _core_memory_summary_line,
    propose_memories_from_text as _core_propose_memories_from_text,
    imported_memory_proposals as _core_imported_memory_proposals,
    recall_memories as _core_recall_memories,
    recall_abstention as _core_recall_abstention,
    recent_memories as _core_recent_memories,
    resolve_memory_page as _core_resolve_memory_page,
    set_memory_status as _core_set_memory_status,
    set_memory_enforce as _core_set_memory_enforce,
    set_memory_visibility as _core_set_memory_visibility,
    top_tags as _core_top_tags,
    update_memory_page as _core_update_memory_page,
    write_memory_page as _core_write_memory_page,
)
from link_core.backup import (
    BackupError as _CoreBackupError,
    RestoreError as _CoreRestoreError,
    create_backup as _core_create_backup,
    list_backups as _core_list_backups,
    restore_backup as _core_restore_backup,
)
from link_core.audit_export import (
    build_compliance_export as _core_build_compliance_export,
    render_compliance_export_text as _core_render_compliance_export_text,
    write_compliance_export as _core_write_compliance_export,
)
from link_core.memory_log import (
    memory_log_payload as _core_memory_log_payload,
)
from link_core.memory_wins import (
    memory_wins_payload as _core_memory_wins_payload,
)
from link_core.team_sync import (
    build_team_sync_payload as _core_build_team_sync_payload,
    render_team_sync_text as _core_render_team_sync_text,
)
from link_core.share import (
    render_share_text as _core_render_share_text,
    share_page_payload as _core_share_page_payload,
)
from link_core.snapshot import (
    export_snapshot as _core_export_snapshot,
    render_snapshot_text as _core_render_snapshot_text,
)
from link_core.benchmark import (
    build_benchmark_payload as _core_build_benchmark_payload,
    render_benchmark_text as _core_render_benchmark_text,
)
from link_core.demo import (
    DemoError as _CoreDemoError,
    copy_runtime_files as _core_copy_runtime_files,
    create_demo_workspace as _core_create_demo_workspace,
)
from link_core.doctor import (
    apply_doctor_fixes as _core_apply_doctor_fixes,
    build_doctor_report as _core_build_doctor_report,
    required_paths as _core_required_paths,
    render_doctor_report as _core_render_doctor_report,
)
from link_core.cli_parser import (
    build_cli_parser as _core_build_cli_parser,
    dispatch_cli_command as _core_dispatch_cli_command,
)
from link_core.cli_admin import (
    render_backup_created_text as _core_render_backup_created_text,
    render_backup_list_text as _core_render_backup_list_text,
    render_backup_restore_text as _core_render_backup_restore_text,
    render_migrate_text as _core_render_migrate_text,
    render_rebuild_backlinks_text as _core_render_rebuild_backlinks_text,
    render_rebuild_index_text as _core_render_rebuild_index_text,
    render_status_text as _core_render_status_text,
    render_validate_text as _core_render_validate_text,
)
from link_core.cli_memory import (
    render_brief_text as _core_render_brief_text,
    render_explain_memory_text as _core_render_explain_memory_text,
    render_forget_memory_text as _core_render_forget_memory_text,
    render_memory_audit_text as _core_render_memory_audit_text,
    render_memory_inbox_text as _core_render_memory_inbox_text,
    render_memory_log_text as _core_render_memory_log_text,
    render_memory_status_text as _core_render_memory_status_text,
    render_memory_wins_text as _core_render_memory_wins_text,
    render_profile_text as _core_render_profile_text,
    render_propose_memories_text as _core_render_propose_memories_text,
    render_recall_text as _core_render_recall_text,
    render_review_memory_text as _core_render_review_memory_text,
    render_remember_text as _core_render_remember_text,
    render_set_memory_visibility_text as _core_render_set_memory_visibility_text,
    render_update_memory_text as _core_render_update_memory_text,
)
from link_core.commit_pin import commit_pin as _core_commit_pin, commits_since as _core_commits_since
from link_core.provenance import detect_repo_root as _core_detect_repo_root
from link_core.capture import (
    capture_accept_memory_args as _core_capture_accept_memory_args,
    record_memory_provenance as _core_record_memory_provenance,
    capture_accept_payload as _core_capture_accept_payload,
    capture_inbox as _core_capture_inbox,
    capture_proposal_selection as _core_capture_proposal_selection,
    capture_proposal_source as _core_capture_proposal_source,
    contradicting_proposal as _core_contradicting_proposal,
    proposal_attention as _core_proposal_attention,
    capture_records as _core_capture_records,
    capture_proposal_fingerprints as _core_capture_proposal_fingerprints,
    capture_review_summary as _core_capture_review_summary,
    cli_capture_commands as _core_cli_capture_commands,
    dedup_pending_captures as _core_dedup_pending_captures,
    delete_capture_file as _core_delete_capture_file,
    find_conversation_capture as _core_find_conversation_capture,
    load_dismissed_fingerprints as _core_load_dismissed_fingerprints,
    pending_proposal_fingerprints as _core_pending_proposal_fingerprints,
    render_accept_capture_text as _core_render_accept_capture_text,
    render_capture_session_text as _core_render_capture_session_text,
    render_capture_inbox_text as _core_render_capture_inbox_text,
    render_delete_capture_text as _core_render_delete_capture_text,
    render_redact_capture_text as _core_render_redact_capture_text,
    render_session_end_text as _core_render_session_end_text,
    redact_capture_file as _core_redact_capture_file,
    write_session_capture as _core_write_session_capture,
)
from link_core.files import (
    atomic_write_json as _core_atomic_write_json,
    atomic_write_text as _core_atomic_write_text,
)
from link_core.guard import (
    guard_reminder as _core_guard_reminder,
    render_guard_text as _core_render_guard_text,
    note_guarded as _core_note_guarded,
    recently_guarded as _core_recently_guarded,
    render_switch_nudge as _core_render_switch_nudge,
    switch_intent as _core_switch_intent,
)
from link_core.handoff import (
    clear_handoff as _core_clear_handoff,
    handoff_brief_block as _core_handoff_brief_block,
    pending_handoffs as _core_pending_handoffs,
    write_handoff as _core_write_handoff,
)
from link_core.importers import (
    collect_import_units as _core_collect_import_units,
)
from link_core.agent_instructions import INSTRUCTIONS_TEMPLATE as _core_instructions_template
from link_core.agent_instructions import (
    instruction_file_status as _core_instruction_file_status,
    migrate_codex_instructions as _core_migrate_codex_instructions,
    refresh_instruction_file as _core_refresh_instruction_file,
)
from link_core.tool_events import render_reply as _core_render_reply
from link_core.cli_runtime import printable_streams as _core_printable_streams
from link_core.suggest import (
    render_suggest_nudge as _core_render_suggest_nudge,
    render_suggestion as _core_render_suggestion,
    sounds_like_correction as _core_sounds_like_correction,
    suggest_memory as _core_suggest_memory,
)
from link_core.transcripts import session_transcripts as _core_session_transcripts
from link_core.folder_trust import (
    set_folder_trust as _core_set_folder_trust,
    untrusted_folders as _core_untrusted_folders,
    untrusted_notice as _core_untrusted_notice,
    untrusted_parent as _core_untrusted_parent,
)
from link_core.tool_hooks import (
    hook_project as _core_hook_project,
    hook_project_dir as _core_hook_project_dir,
    new_delivery_id as _core_new_delivery_id,
    post_tool_output as _core_post_tool_output,
    emit_reply as _core_emit_reply,
    pre_tool_reply as _core_pre_tool_reply,
    read_hook_event as _core_read_hook_event,
    verify_deliveries as _core_verify_deliveries,
    wrap_for_delivery as _core_wrap_for_delivery,
)
from link_core.usage import (
    FORGOTTEN as _core_forgotten,
    load_usage as _core_load_usage,
    record_delivery as _core_record_delivery,
    memory_receipts as _core_memory_receipts,
    estimated_tokens as _core_estimated_tokens,
    record_query_packet as _core_record_query_packet,
    record_retrieval as _core_record_retrieval,
    usage_disabled as _core_usage_disabled,
    usage_summary as _core_usage_summary,
)
from link_core.sync import (
    SyncError as _core_sync_error,
    sync_init as _core_sync_init,
    sync_status as _core_sync_status,
    sync_workspace as _core_sync_workspace,
    team_config as _core_team_config,
    settle_team_conflict as _core_settle_team_conflict,
    TEAM_IMPORT_LEDGER as _core_team_import_ledger,
    team_init as _core_team_init,
    team_sync_workspace as _core_team_sync_workspace,
)
from link_core.ingest import (
    collect_ingest_status as _core_collect_ingest_status,
    render_ingest_status_text as _core_render_ingest_status_text,
)
from link_core.structured_ingest import (
    StructuredIngestError as _CoreStructuredIngestError,
    apply_structured_ingest as _core_apply_structured_ingest,
    plan_structured_ingest as _core_plan_structured_ingest,
    render_structured_ingest_text as _core_render_structured_ingest_text,
)
from link_core.log import (
    append_log as _core_append_log,
    utc_timestamp as _core_utc_timestamp,
)
from link_core.mcp_verify import (
    build_mcp_verify_status as _core_build_mcp_verify_status,
    check_link_mcp_import as _core_check_link_mcp_import,
    display_command as _core_display_command,
    provision_link_extras as _core_provision_link_extras,
    python_is_externally_managed as _core_python_is_externally_managed,
    render_mcp_verify_text as _core_render_mcp_verify_text,
    resolve_mcp_python as _core_resolve_mcp_python,
    set_link_command_override as _core_set_link_command_override,
)
from link_core.mcp_connect import (
    build_mcp_connect_payload as _core_build_mcp_connect_payload,
    detect_hook_only_agents as _core_detect_hook_only_agents,
    detect_installed_agents as _core_detect_installed_agents,
    disconnected_agents as _core_disconnected_agents,
    mark_disconnected as _core_mark_disconnected,
    read_agent_link_server as _core_read_agent_link_server,
    supported_agents as _core_supported_agents,
)
from link_core.agent_hooks import (
    build_agent_hooks_payload as _core_build_agent_hooks_payload,
    extract_transcript_text as _core_extract_transcript_text,
    hook_supported_agents as _core_hook_supported_agents,
    hooks_write_problems as _core_hooks_write_problems,
    supports_agent_hooks as _core_supports_agent_hooks,
    transcript_untrusted_inputs as _core_transcript_untrusted_inputs,
)
from link_core.consolidate import (
    build_consolidation_plan as _core_build_consolidation_plan,
    build_digest as _core_build_digest,
    render_digest_text as _core_render_digest_text,
    render_consolidate_text as _core_render_consolidate_text,
)
from link_core.semantic import (
    RERANK_CANDIDATES as _CORE_RERANK_CANDIDATES,
    load_reranker as _core_load_reranker,
    rerank_blend as _core_rerank_blend,
    build_semantic_status as _core_build_semantic_status,
    load_embedder as _core_load_semantic_embedder,
    refresh_memory_index as _core_refresh_semantic_index,
    render_semantic_status_text as _core_render_semantic_status_text,
    semantic_memory_scores as _core_semantic_memory_scores,
    semantic_provider as _core_semantic_provider,
)
from link_core.obsidian import (
    import_obsidian_vault as _core_import_obsidian_vault,
    render_import_obsidian_text as _core_render_import_obsidian_text,
)
from link_core.project_seed import (
    render_seed_project_text as _core_render_seed_project_text,
    seed_project_context as _core_seed_project_context,
)
from link_core.operations import (
    operation_report as _core_operation_report,
    recover_operation as _core_recover_operation,
    render_operation_recovery_text as _core_render_operation_recovery_text,
    render_operations_text as _core_render_operations_text,
)
from link_core.schema import (
    migrate_wiki as _core_migrate_wiki,
)
from link_core.security import (
    clean_text_input as _clean_text_input,
    injected_instruction_warnings as _core_injected_instruction_warnings,
)
from link_core.query import (
    query_link as _core_query_link,
)
from link_core.cli_query import (
    render_graph_summary_text as _core_render_graph_summary_text,
    render_query_text as _core_render_query_text,
)
from link_core.cli_runtime import (
    render_agent_hooks_text as _core_render_agent_hooks_text,
    render_demo_text as _core_render_demo_text,
    render_init_text as _core_render_init_text,
    render_mcp_connect_text as _core_render_mcp_connect_text,
    render_session_start_hook_text as _core_render_session_start_hook_text,
    render_onboard_text as _core_render_onboard_text,
    render_proof_text as _core_render_proof_text,
    render_start_text as _core_render_start_text,
    render_starter_prompts_text as _core_render_starter_prompts_text,
    render_try_text as _core_render_try_text,
    render_welcome_text as _core_render_welcome_text,
)
from link_core.prompts import (
    starter_prompt_payload as _core_starter_prompt_payload,
    welcome_payload as _core_welcome_payload,
)
from link_core.validation import (
    validate_wiki as _core_validate_wiki,
)
from link_core.version import (
    LINK_VERSION,
    workspace_runtime_is_older as _core_workspace_runtime_is_older,
)
from link_core.cli_style import (
    style_cli_text as _core_style_cli_text,
    terminal_text as _core_terminal_text,
)
from link_core.status import (
    link_status as _core_link_status,
)
from link_core.wiki import (
    build_backlinks_from_cache as _core_build_backlinks_from_cache,
    build_wiki_cache as _core_build_wiki_cache,
    close_wiki_cache as _core_close_wiki_cache,
    graph_summary as _core_graph_summary,
    rebuild_index as _core_rebuild_index,
)
del _BUNDLED_CORE



def _build_backlinks(wiki_dir: Path) -> dict[str, dict[str, list[str]]]:
    cache = _core_build_wiki_cache(wiki_dir, use_persistent_cache=False)
    try:
        return _core_build_backlinks_from_cache(cache, body_only=False)
    finally:
        _core_close_wiki_cache(cache)


def _wiki_pages(wiki_dir: Path) -> list[Path]:
    return sorted(
        md for md in wiki_dir.rglob("*.md")
        if not md.name.startswith(".")
    )


def _missing_wiki_error(wiki_dir: Path) -> int:
    """Explain a missing wiki with a next step instead of a dead end."""
    print(f"Missing wiki directory: {wiki_dir}", file=sys.stderr)
    print(
        "Point Link at your workspace (for example: "
        f"{_display_command(['lnk', 'status', str(Path.home() / 'link')])}) "
        f"or create one here: {_display_command(['lnk', 'init', '.'])}",
        file=sys.stderr,
    )
    return 1


def _resolve_wiki_dir(target: Path) -> Path:
    target = target.expanduser().resolve()
    if target.name == "wiki" and (target / "index.md").exists():
        return target
    return target / "wiki"


def _resolve_link_root(target: Path) -> Path:
    target = target.expanduser().resolve()
    if target.name == "wiki" and (target / "index.md").exists():
        return target.parent
    return target


def _default_project(target: Path) -> str:
    return _core_default_project_for_target(target)


def _utc_timestamp() -> str:
    return _core_utc_timestamp()


def _memory_records(wiki_dir: Path) -> list[dict[str, object]]:
    return _core_memory_records(wiki_dir)


def _memory_review_issues(record: dict[str, object]) -> list[dict[str, str]]:
    return _core_memory_review_issues(record, review_command="review-memory")


def _memory_inbox(
    wiki_dir: Path,
    limit: int = 20,
    include_archived: bool = False,
    project: str | None = None,
) -> dict[str, object]:
    root = wiki_dir.parent
    return _core_memory_inbox(
        _memory_records(wiki_dir),
        limit=limit,
        include_archived=include_archived,
        review_command="review-memory",
        project=project,
        command_target=root,
    )


def _memory_explanation(wiki_dir: Path, identifier: str) -> dict[str, object]:
    return _core_memory_explanation(
        wiki_dir,
        identifier,
        records=_memory_records(wiki_dir),
        review_command="review-memory",
        backlinks_body_only=False,
        command_target=wiki_dir.parent,
    )


def _count_values(records: list[dict[str, object]], field: str) -> dict[str, int]:
    return _core_count_values(records, field)


def _top_tags(records: list[dict[str, object]], limit: int = 12) -> list[dict[str, object]]:
    return _core_top_tags(records, limit=limit)


def _emit_json_or_text(
    payload: dict[str, object],
    json_output: bool,
    renderer: Callable[[dict[str, object]], tuple[int, str]],
    *,
    json_code: int = 0,
) -> int:
    if json_output:
        print(json.dumps(payload, indent=2))
        return json_code
    code, text = renderer(payload)
    _print_text(text)
    return code


def _print_text(text: object) -> None:
    print(_core_style_cli_text(_core_terminal_text(str(text))))


def _recent_memories(records: list[dict[str, object]]) -> list[dict[str, object]]:
    return _core_recent_memories(records)


def _memory_profile(wiki_dir: Path, limit: int = 10, project: str | None = None) -> dict[str, object]:
    return _core_memory_profile(
        _memory_records(wiki_dir),
        limit=limit,
        review_command="review-memory",
        project=project,
    )


def _memory_brief(
    wiki_dir: Path, query: str = "", limit: int = 6, project: str | None = None,
    context_path: str | None = None,
) -> dict[str, object]:
    records = _memory_records(wiki_dir)
    return _core_memory_brief(
        records,
        query=query,
        limit=limit,
        review_command="review-memory",
        project=project,
        command_target=wiki_dir.parent,
        semantic_scores=_core_semantic_memory_scores(wiki_dir.parent, query, records),
        context_path=context_path,
    )


def _query_link(wiki_dir: Path, query: str, budget: str = "medium", project: str | None = None) -> dict[str, object]:
    cache = _core_build_wiki_cache(wiki_dir)
    try:
        return _core_query_link(
            wiki_dir,
            query,
            cache,
            _memory_records(wiki_dir),
            budget=budget,
            project=project,
            review_command="review-memory",
            # Flag recalled memories naming files this repository no longer
            # has. Guarded inside: nothing happens unless cwd is a git repo.
            repo_root=Path.cwd(),
        )
    finally:
        _core_close_wiki_cache(cache)


def _recall_memories(
    wiki_dir: Path,
    query: str,
    limit: int = 10,
    include_archived: bool = False,
    project: str | None = None,
    as_of: str | None = None,
    memory_type: str | None = None,
) -> list[dict[str, object]]:
    records = _memory_records(wiki_dir)
    # Rerank tier (optional): over-fetch candidates and let a local
    # cross-encoder blend into the final order. Explicit recall only —
    # hooks and briefs never take this path.
    reranker = _core_load_reranker()
    fetch = max(limit, _CORE_RERANK_CANDIDATES) if reranker is not None else limit
    results = _core_recall_memories(
        records,
        query,
        limit=fetch,
        include_archived=include_archived,
        project=project,
        semantic_scores=_core_semantic_memory_scores(wiki_dir.parent, query, records),
        context_path=str(Path.cwd()),
        as_of=as_of,
        memory_type=memory_type,
    )
    if reranker is not None:
        results = _core_rerank_blend(query, results, limit=limit, reranker=reranker)
    return results[:limit]


def _propose_memories_from_text(
    wiki_dir: Path,
    text: str,
    source: str = "inline",
    limit: int = 10,
    project: str | None = None,
    command_target: str | Path = ".",
    exclude_fingerprints: Collection[str] = (),
    curated: bool = False,
) -> dict[str, object]:
    return _core_propose_memories_from_text(
        text, _memory_records(wiki_dir), source=source, limit=limit,
        writes_memory=False, project=project, command_target=command_target,
        exclude_fingerprints=exclude_fingerprints, curated=curated,
    )


def _append_log(wiki_dir: Path, timestamp: str, operation: str, description: str, lines: list[str]) -> None:
    _core_append_log(wiki_dir, timestamp, operation, description, lines)


def _resolve_memory_page(wiki_dir: Path, identifier: str) -> tuple[Path | None, dict[str, object] | None, str | None]:
    return _core_resolve_memory_page(wiki_dir, identifier, records=_memory_records(wiki_dir))


def _memory_runtime(target: Path) -> tuple[Path, list[dict[str, object]]]:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        raise FileNotFoundError(f"missing wiki directory: {wiki_dir}")
    return wiki_dir, _memory_records(wiki_dir)


def _log_writer_for(wiki_dir: Path) -> Callable[[str, str, str, list[str]], None]:
    return lambda ts, operation, description, lines: _append_log(
        wiki_dir,
        ts,
        operation,
        description,
        lines,
    )


def _rebuild_memory_backlinks(wiki_dir: Path) -> bool:
    try:
        backlinks = _build_backlinks(wiki_dir)
    except OSError as exc:
        print(f"Could not rebuild backlinks: {exc}", file=sys.stderr)
        return False
    _core_atomic_write_json(wiki_dir / "_backlinks.json", backlinks)
    return True


def _memory_mutation_options(
    wiki_dir: Path,
    records: list[dict[str, object]],
    timestamp: str | None,
    project: str | None = None,
) -> dict[str, object]:
    return {
        "timestamp": timestamp or _utc_timestamp(),
        "records": records,
        "project": project,
        "log_writer": _log_writer_for(wiki_dir),
        "rebuild_backlinks": lambda: _rebuild_memory_backlinks(wiki_dir),
    }


def _required_memory_text(text: str, message: str) -> str:
    clean_text = text.strip()
    if not clean_text:
        raise ValueError(message)
    return clean_text


def _set_memory_status(
    target: Path,
    identifier: str,
    status: str,
    reason: str | None = None,
    timestamp: str | None = None,
) -> dict[str, object]:
    wiki_dir, records = _memory_runtime(target)
    return _core_set_memory_status(
        wiki_dir,
        identifier,
        status,
        reason=reason,
        timestamp=timestamp or _utc_timestamp(),
        records=records,
        log_writer=_log_writer_for(wiki_dir),
    )


def _set_memory_visibility(
    target: Path,
    identifier: str,
    visibility: str,
    timestamp: str | None = None,
) -> dict[str, object]:
    wiki_dir, records = _memory_runtime(target)
    return _core_set_memory_visibility(
        wiki_dir,
        identifier,
        visibility,
        timestamp=timestamp or _utc_timestamp(),
        records=records,
        log_writer=_log_writer_for(wiki_dir),
    )


def _mark_memory_reviewed(
    target: Path,
    identifier: str,
    note: str | None = None,
    timestamp: str | None = None,
) -> dict[str, object]:
    wiki_dir, records = _memory_runtime(target)
    return _core_mark_memory_reviewed(
        wiki_dir,
        identifier,
        note=note,
        timestamp=timestamp or _utc_timestamp(),
        records=records,
        review_command="review-memory",
        log_writer=_log_writer_for(wiki_dir),
    )


def _update_memory_page(
    target: Path,
    identifier: str,
    text: str,
    source: str = "manual",
    timestamp: str | None = None,
    allow_conflict: bool = False,
    project: str | None = None,
) -> dict[str, object]:
    wiki_dir, records = _memory_runtime(target)
    clean_text = _required_memory_text(text, "memory update text required")
    options = _memory_mutation_options(wiki_dir, records, timestamp, project)

    return _core_update_memory_page(
        wiki_dir, identifier, clean_text, source=source,
        review_command="review-memory", allow_conflict=allow_conflict,
        **options,
    )


def _write_memory_page(
    target: Path, text: str, title: str | None = None,
    memory_type: str = "note", scope: str = "user",
    tags: str | None = None, source: str = "manual",
    timestamp: str | None = None, allow_duplicate: bool = False,
    allow_conflict: bool = False, allow_secret: bool = False,
    project: str | None = None,
    visibility: str | None = None,
    review_after: str | None = None,
    expires_at: str | None = None,
    trigger: str | None = None,
    applies_when: str | None = None,
    supersedes: str | None = None,
    context: str | None = None,
    project_explicit: bool = False,
    enforce: list[str] | None = None,
) -> dict[str, object]:
    wiki_dir, records = _memory_runtime(target)
    clean_text = _required_memory_text(text, "memory text required")
    options = _memory_mutation_options(wiki_dir, records, timestamp, project)
    return _core_write_memory_page(
        wiki_dir, clean_text, title=title, memory_type=memory_type,
        scope=scope, tags=tags, source=source,
        visibility=visibility,
        review_after=review_after,
        expires_at=expires_at,
        trigger=trigger,
        applies_when=applies_when,
        supersedes=supersedes,
        context=context,
        allow_duplicate=allow_duplicate, allow_conflict=allow_conflict,
        allow_secret=allow_secret, project_explicit=project_explicit, enforce=enforce,
        **options,
    )


def _collect_ingest_status(target: Path) -> dict[str, object]:
    return _core_collect_ingest_status(target, skip_dirs=SKIP_SCAN_DIRS)


def _required_paths(target: Path) -> list[Path]:
    return _core_required_paths(target)


def _apply_doctor_fixes(target: Path) -> list[str]:
    return _core_apply_doctor_fixes(target)


def doctor(target: Path, fix: bool = False) -> int:
    report = _core_build_doctor_report(
        target,
        fix=fix,
        skip_dirs=SKIP_SCAN_DIRS,
        secret_name_patterns=SECRET_NAME_PATTERNS,
        skip_suffixes=SKIP_SCAN_SUFFIXES,
    )
    _print_text(_core_render_doctor_report(report))
    return 0 if report.healthy else 1


def validate(target: Path, strict: bool = False, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    payload = _core_validate_wiki(wiki_dir, strict=strict)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload["passed"] else 1

    code, text = _core_render_validate_text(payload, wiki_dir=wiki_dir)
    _print_text(text)
    return code


def migrate(target: Path, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    payload = _core_migrate_wiki(wiki_dir)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload["ok"] else 1

    code, text = _core_render_migrate_text(payload, wiki_dir=wiki_dir)
    _print_text(text)
    return code


def status(target: Path, include_validation: bool = False, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=include_validation)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload["ready"] else 1

    code, text = _core_render_status_text(payload, wiki_dir=wiki_dir, version=LINK_VERSION)
    _print_text(text)
    return code


def _health_exit_code(payload: dict[str, object]) -> int:
    operations_payload = payload.get("operations")
    operation_count = 0
    if isinstance(operations_payload, dict):
        operation_count = int(operations_payload.get("operation_count") or 0)
    return 0 if payload.get("ready") and operation_count == 0 else 1


def _render_health_text(payload: dict[str, object]) -> str:
    status_payload = payload.get("status") if isinstance(payload.get("status"), dict) else {}
    operations_payload = payload.get("operations") if isinstance(payload.get("operations"), dict) else {}
    validation = status_payload.get("validation") if isinstance(status_payload.get("validation"), dict) else {}
    warnings = status_payload.get("warnings") if isinstance(status_payload.get("warnings"), list) else []
    operation_count = int(operations_payload.get("operation_count") or 0)
    stale_count = int(operations_payload.get("stale_count") or 0)
    failed_count = int(operations_payload.get("failed_count") or 0)
    active_count = int(operations_payload.get("active_count") or 0)
    validation_text = "not checked"
    if validation.get("checked"):
        validation_text = "passed" if validation.get("passed") else (
            f"failed ({validation.get('error_count', 0)} errors, {validation.get('warning_count', 0)} warnings)"
        )
    lines = [
        f"Link health: {status_payload.get('wiki')}",
        "",
        f"Version: {status_payload.get('version', LINK_VERSION)}",
        f"Ready: {'yes' if payload.get('ready') else 'no'}",
        f"Pages: {status_payload.get('page_count', 0)}",
        f"Memories: {status_payload.get('memory_count', 0)} total · {status_payload.get('needs_review_count', 0)} need review",
        f"Search backend: {status_payload.get('search_backend', 'unknown')}",
        f"Validation: {validation_text}",
        f"Operations: {operation_count} total · {stale_count} stale · {failed_count} failed · {active_count} active",
    ]
    if warnings:
        lines.extend(["", "Warnings:"])
        for warning in warnings[:8]:
            if isinstance(warning, dict):
                lines.append(f"- {warning.get('code', 'warning')}: {warning.get('message', '')}")
                if warning.get("detail"):
                    lines.append(f"  {warning.get('detail')}")
    actions = operations_payload.get("next_actions") if operation_count else status_payload.get("next_actions")
    if isinstance(actions, list) and actions:
        lines.extend(["", "Next:"])
        for action in actions[:5]:
            if not isinstance(action, dict):
                continue
            command = action.get("command")
            if command:
                lines.append(f"- {command}")
            else:
                label = action.get("label") or action.get("tool") or "next action"
                tool = action.get("tool")
                lines.append(f"- {label}" + (f" ({tool})" if tool else ""))
    return "\n".join(str(line) for line in lines)


def health(target: Path, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    status_payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=True)
    operations_payload = _core_operation_report(wiki_dir, limit=20)
    payload = {
        "version": LINK_VERSION,
        "ready": bool(status_payload.get("ready")) and not operations_payload.get("operation_count"),
        "status": status_payload,
        "operations": operations_payload,
    }
    code = _health_exit_code(payload)
    if json_output:
        print(json.dumps(payload, indent=2))
        return code
    _print_text(_render_health_text(payload))
    return code


def operations(
    target: Path,
    limit: int = 20,
    recover: str | None = None,
    confirm: bool = False,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if recover:
        payload = _core_recover_operation(wiki_dir, recover, confirm=confirm)
        code, text = _core_render_operation_recovery_text(payload, target=target)
        if json_output:
            print(json.dumps(payload, indent=2))
            return code
        _print_text(text)
        return code
    payload = _core_operation_report(wiki_dir, limit=limit)
    code, text = _core_render_operations_text(payload)
    if json_output:
        print(json.dumps(payload, indent=2))
        return code
    _print_text(text)
    return code


def backup(
    target: Path,
    *,
    label: str = "manual",
    include_raw: bool = False,
    list_only: bool = False,
    json_output: bool = False,
) -> int:
    target = _resolve_link_root(target)
    if list_only:
        payload = _core_list_backups(target)
        if json_output:
            print(json.dumps(payload, indent=2))
            return 0
        code, text = _core_render_backup_list_text(payload)
        _print_text(text)
        return code

    try:
        payload = _core_create_backup(target, label=label, include_raw=include_raw)
    except (FileNotFoundError, _CoreBackupError) as exc:
        if json_output:
            print(json.dumps({"created": False, "error": str(exc)}, indent=2))
        else:
            print(str(exc), file=sys.stderr)
        return 1

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    code, text = _core_render_backup_created_text(payload, include_raw=include_raw)
    _print_text(text)
    return code


def restore_backup(
    target: Path,
    backup: str,
    *,
    include_raw: bool = False,
    confirm: bool = False,
    safety_backup: bool = True,
    json_output: bool = False,
) -> int:
    target = _resolve_link_root(target)
    try:
        payload = _core_restore_backup(
            target,
            backup,
            include_raw=include_raw,
            confirm=confirm,
            safety_backup=safety_backup,
        )
    except (FileNotFoundError, _CoreBackupError, _CoreRestoreError) as exc:
        if json_output:
            print(json.dumps({"restored": False, "error": str(exc)}, indent=2))
        else:
            print(str(exc), file=sys.stderr)
        return 1

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload.get("restored") or payload.get("confirmation_required") else 1

    code, text = _core_render_backup_restore_text(payload, target=target)
    _print_text(text)
    return code


def compliance_export(
    target: Path,
    output: str | None = None,
    project: str | None = None,
    limit: int = 100,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    payload = _core_build_compliance_export(
        wiki_dir,
        version=LINK_VERSION,
        project=project or _default_project(target),
        limit=limit,
    )
    if output:
        output_path = Path(output).expanduser()
        _core_write_compliance_export(output_path, payload)
        if json_output:
            print(json.dumps({"wrote": str(output_path), "export": payload}, indent=2))
            return 0
        code, text = _core_render_compliance_export_text(payload, output=str(output_path))
        _print_text(text)
        return code
    print(json.dumps(payload, indent=2))
    return 0


def team_sync(
    target: Path,
    remote: str | None = None,
    init: bool = False,
    team_dir: str | None = None,
    json_output: bool = False,
    adopt: str | None = None,
    keep: str | None = None,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    try:
        if adopt or keep:
            if adopt and keep or init:
                print("Use one of --adopt, --keep or --init at a time.", file=sys.stderr)
                return 2
            config = _core_team_config(root)
            if not config:
                print("Team memory is not set up: "
                      + _shell_words_for_target("team-sync", target, "--init", "--remote", "<git-url>"), file=sys.stderr)
                return 1
            settled = _core_settle_team_conflict(
                Path(config["dir"]) / "wiki", wiki_dir, str(adopt or keep), adopt=bool(adopt),
                ledger_path=root / _core_team_import_ledger,
            )
            if adopt:
                _core_rebuild_index(wiki_dir)
                _rebuild_backlinks_quiet(wiki_dir)
            if json_output:
                print(json.dumps(settled, indent=2))
                return 0
            if adopt:
                _print_text(f"Took the team's version of {settled['name']}. It waits for your review, like any import:")
                _print_text("  " + _core_display_command(["lnk", "review-memory", settled["name"], str(target)]))
            else:
                _print_text(f"Kept your version of {settled['name']}; this team version will not be reported again.")
            return 0
        if init:
            if not wiki_dir.exists():
                return _missing_wiki_error(wiki_dir)
            chosen = Path(team_dir).expanduser() if team_dir else root.parent / f"{root.name}-team"
            payload: dict[str, object] = _core_team_init(root, chosen, remote=remote)
            if json_output:
                print(json.dumps(payload, indent=2))
                return 0
            lines = [f"Team workspace ready: {payload.get('team_dir')}"]
            if payload.get("remote"):
                lines.append(f"Shared remote: {payload.get('remote')}")
            else:
                lines.append("Add the shared remote your team pushes to: "
                             + _shell_words_for_target("team-sync", target, "--init", "--remote", "<git-url>"))
            lines.append("Only memories you mark visibility: team are ever shared.")
            lines.append(f"Daily: {_shell_words_for_target('team-sync', target)}")
            _print_text("\n".join(lines))
            return 0
        if _core_team_config(root):
            if not wiki_dir.exists():
                return _missing_wiki_error(wiki_dir)
            payload = _core_team_sync_workspace(
                root, wiki_dir,
                regenerate=lambda: (_core_rebuild_index(wiki_dir), _rebuild_backlinks_quiet(wiki_dir)),
            )
            if json_output:
                print(json.dumps(payload, indent=2))
                return 0
            exported_obj = payload.get("exported")
            exported: list[object] = exported_obj if isinstance(exported_obj, list) else []
            imported_obj = payload.get("imported")
            imported: list[object] = imported_obj if isinstance(imported_obj, list) else []
            conflicts_obj = payload.get("conflicts")
            conflicts: list[object] = conflicts_obj if isinstance(conflicts_obj, list) else []
            def _names(key: str) -> list[object]:
                value = payload.get(key)
                return value if isinstance(value, list) else []

            updated, withdrawn, held, retracted = (
                _names("updated"), _names("withdrawn"), _names("held_unreviewed"), _names("retracted"))
            parts = []
            if exported:
                parts.append(f"shared {len(exported)}")
            if retracted:
                parts.append(f"withdrew {len(retracted)}")
            if imported:
                parts.append(f"imported {len(imported)}")
            if updated:
                parts.append(f"updated {len(updated)}")
            rejected_obj = payload.get("rejected")
            rejected: list[object] = rejected_obj if isinstance(rejected_obj, list) else []
            if rejected:
                parts.append(f"rejected {len(rejected)}")
            _print_text("Team sync: " + (", ".join(parts) if parts else "already up to date"))
            sync_obj = payload.get("sync")
            if isinstance(sync_obj, dict) and sync_obj.get("synced") is False:
                _print_text("  Push to the team remote stopped — secrets never leave this machine:")
                findings_obj = sync_obj.get("secret_findings")
                for finding in findings_obj if isinstance(findings_obj, list) else []:
                    if isinstance(finding, dict):
                        _print_text(f"    {finding.get('path')}: {finding.get('label')}")
                _print_text(f"  {sync_obj.get('message') or ''}")
            for name in retracted:
                _print_text(f"  no longer shared (you archived, forgot or unshared it): {name}")
            for name in held:
                _print_text(f"  not shared until you review it: {name}")
            if held:
                _print_text("  Review, then sync again: " + _shell_words_for_target("memory-inbox", target))
            for name in imported:
                _print_text(f"  new from the team, pending your review: {name}")
            for name in updated:
                _print_text(f"  changed by the team before you reviewed it, now the newer version: {name}")
            if imported or updated:
                _print_text("  Review them: " + _shell_words_for_target("memory-inbox", target))
            for item in withdrawn:
                if not isinstance(item, dict):
                    continue
                if item.get("action") == "removed":
                    _print_text(f"  withdrawn by the team before you reviewed it, removed: {item.get('name')}")
                else:
                    _print_text(f"  withdrawn by the team, yours is kept: {item.get('name')}")
                    _print_text("    Drop it too: " + _core_display_command(["lnk", "archive-memory", str(item.get("name")), str(target)]))
            for item in rejected:
                if isinstance(item, dict):
                    _print_text(f"  not imported: {item.get('name')} ({item.get('reason')})")
            if conflicts:
                noun = "memory differs" if len(conflicts) == 1 else "memories differ"
                _print_text(f"  {len(conflicts)} {noun} from the team version — kept yours:")
                details = {str(item.get("name")): item for item in _names("conflict_details") if isinstance(item, dict)}
                for name in conflicts:
                    _print_text(f"    {name}")
                    detail = details.get(str(name))
                    if detail:
                        _print_text(f"      yours: {detail.get('yours')}")
                        _print_text(f"      team:  {detail.get('team')}")
                    _print_text("      take the team's: " + _shell_words_for_target("team-sync", target, "--adopt", str(name)))
                    _print_text("      keep yours:      " + _shell_words_for_target("team-sync", target, "--keep", str(name)))
            return 0
    except _core_sync_error as exc:
        print(f"Team sync failed: {exc}", file=sys.stderr)
        return 1
    # Unconfigured and not initializing: keep the read-only guidance plan.
    payload = _core_build_team_sync_payload(target, remote=remote)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    code, text = _core_render_team_sync_text(payload)
    _print_text(text)
    if code == 0:
        _print_text("\nOr let Link run the whole loop: "
                    + _shell_words_for_target("team-sync", target, "--init", "--remote", "<git-url>"))
    return code


def share(target: Path, identifier: str, port: int = 3000, host: str = "127.0.0.1", json_output: bool = False) -> int:
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    payload = _core_share_page_payload(wiki_dir, identifier, host=host, port=port)
    return _emit_json_or_text(payload, json_output, _core_render_share_text, json_code=0 if payload.get("found") else 1)


def snapshot(
    target: Path,
    output: str = "link-snapshot",
    include_memories: bool = False,
    include_private_memories: bool = False,
    allow_sensitive: bool = False,
    force: bool = False,
    title: str = "Link",
    json_output: bool = False,
) -> int:
    wiki_dir = _resolve_wiki_dir(target)
    payload = _core_export_snapshot(
        wiki_dir,
        Path(output),
        include_memories=include_memories,
        include_private_memories=include_private_memories,
        allow_sensitive=allow_sensitive,
        force=force,
        title=title,
    )
    return _emit_json_or_text(
        payload,
        json_output,
        _core_render_snapshot_text,
        json_code=0 if payload.get("created") else 1,
    )


def ingest_status(target: Path, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    status = _collect_ingest_status(target)

    if json_output:
        print(json.dumps(status, indent=2))
        return 0 if status["has_raw_dir"] and status["has_wiki_dir"] else 1

    _print_text(_core_render_ingest_status_text(str(target), status))
    return 0 if status["has_raw_dir"] and status["has_wiki_dir"] else 1


def structured_ingest(
    target: Path,
    source: Path,
    *,
    adapter: str,
    excludes: list[str] | None = None,
    apply: bool = False,
    replace_unmanaged: bool = False,
    prune: bool = False,
    json_output: bool = False,
) -> int:
    try:
        plan = _core_plan_structured_ingest(
            target,
            source,
            adapter=adapter,
            excludes=excludes,
            replace_unmanaged=replace_unmanaged,
            prune=prune,
        )
        result = _core_apply_structured_ingest(plan) if apply else plan
    except (_CoreStructuredIngestError, OSError) as exc:
        if json_output:
            print(json.dumps({"applied": False, "error": str(exc)}, indent=2))
        else:
            print(f"Structured ingest failed: {exc}", file=sys.stderr)
        return 1
    if json_output:
        printable = {key: value for key, value in result.items() if key != "outputs"}
        print(json.dumps(printable, indent=2))
        return 0 if not result.get("conflicts") else 1
    code, text = _core_render_structured_ingest_text(result)
    _print_text(text)
    return code


def import_obsidian(
    target: Path,
    vault: Path,
    overwrite: bool = False,
    dry_run: bool = False,
    limit: int | None = None,
    json_output: bool = False,
) -> int:
    try:
        payload = _core_import_obsidian_vault(
            target,
            vault,
            overwrite=overwrite,
            dry_run=dry_run,
            limit=limit,
        )
    except ValueError as exc:
        if json_output:
            print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        else:
            print(f"Could not import Obsidian vault: {exc}", file=sys.stderr)
        return 1
    return _emit_json_or_text(payload, json_output, _core_render_import_obsidian_text)


def _stale_instructions(target: Path, wiki_dir: Path, repo_dir: Path, *, json_output: bool = False) -> int:
    """`lnk stale --instructions`: the repository's agent instruction files, checked like memories."""
    from link_core.instruction_lint import lint_instructions
    from link_core.nli import load_contradiction_scorer

    # The contradiction model is used when it is already on disk; this
    # command never downloads it (that is `lnk semantic --setup --nli`).
    scorer = load_contradiction_scorer(allow_download=False)
    report = lint_instructions(
        repo_dir, _core_memory_records(wiki_dir),
        cache_path=_resolve_link_root(target) / ".link-cache" / "staleness-v1.json", scorer=scorer,
    )
    if json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if report["flagged"] else 0
    files = report["files"]
    if not files:
        print(f"No agent instruction files in {report['repo']}.")
        return 0
    for finding in report["findings"]:
        where = f"{finding['file']}:{finding['line']}" if finding.get("line") else str(finding["file"])
        label = {"stale": "stale", "budget": "too long" if finding.get("severity") == "truncated" else "long",
                 "contradiction": "contradicts"}.get(str(finding["kind"]), str(finding["kind"]))
        print(_core_terminal_text(f"{where}  [{label}] {finding['reason']}"))
        if finding["kind"] == "contradiction":
            print(_core_terminal_text(f"    {finding.get('text', '')}\n    vs {finding.get('other_text', '')}"))
    names = ", ".join(sorted({str(f["path"]) for f in files})[:6]) + (" ..." if len(files) > 6 else "")
    if not report["findings"]:
        print(f"No problems in {len(files)} instruction files ({names}).")
        return 0
    guidance = len(report["findings"]) - int(report["flagged"])
    print(f"\n{report['flagged']} finding(s) in {len(files)} instruction files"
          + (f", plus {guidance} length warning(s) that do not fail the check" if guidance else "")
          + ". Nothing was changed.")
    if not report["contradiction_model"]:
        print("Contradictions were checked with word rules; `lnk semantic --setup --nli` adds the local model.")
    return 1 if report["flagged"] else 0


def compile_memories(
    target: Path,
    *,
    repo: Path = Path("."),
    targets: str = "",
    check: bool = False,
    dry_run: bool = False,
    include_private: bool = False,
    project: str = "",
    json_output: bool = False,
    global_files: bool = False,
) -> int:
    """Render reviewed memories into this repository's agent instruction files."""
    from link_core.compile import TARGET_KEYS, apply_plan, plan_changes, plan_compile, plan_diff, plan_summary

    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    if global_files:
        return _compile_global(wiki_dir, targets=targets, check=check, dry_run=dry_run, json_output=json_output)
    repo_dir = Path(repo).expanduser().resolve()
    if not repo_dir.is_dir():
        print(f"{repo_dir} is not a directory", file=sys.stderr)
        return 2
    chosen = [key.strip() for key in targets.split(",") if key.strip()] if targets else None
    unknown = [key for key in chosen or [] if key not in TARGET_KEYS and key != "all"]
    if unknown:
        print(f"Unknown target(s): {', '.join(unknown)}. Choose from: {', '.join(TARGET_KEYS)}", file=sys.stderr)
        return 2
    plan = plan_compile(_core_memory_records(wiki_dir), repo_dir, project=project or None, targets=chosen,
                        include_private=include_private)
    changes = plan_changes(plan)
    if not (check or dry_run):
        apply_plan(plan)
    summary = plan_summary(plan, changes)
    summary["mode"] = "check" if check else "dry-run" if dry_run else "write"
    if json_output:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    elif check:
        if changes:
            print(f"Compiled agent files are out of date in {plan.repo} (run `lnk compile` to update):")
            for change in changes:
                print(f"  {change['action']:7} {change['path']}")
        else:
            print(f"Compiled agent files match the reviewed memories ({plan.repo}).")
    else:
        if dry_run:
            diff = plan_diff(plan)
            print(_core_terminal_text(diff if diff else "No changes."))
        else:
            for change in changes:
                print(f"{change['action']:7} {change['path']}")
            if not changes:
                print(f"Up to date: compiled agent files in {plan.repo} already match the reviewed memories.")
        counts = {key: len(names) for key, names in plan.included.items()}
        if counts:
            print("\nCompiled: " + ", ".join(f"{key} {count}" for key, count in sorted(counts.items())))
        for item in plan.dropped:
            print(f"Left out of {item['path']} (size limit): {item['title'] or item['name']} - {item['reason']}")
        for item in plan.conflicts:
            print(f"Not touched: {item['path']} - {item['reason']}")
        reasons: dict[str, int] = {}
        for item in plan.excluded:
            reasons[item["reason"]] = reasons.get(item["reason"], 0) + 1
        for reason, count in sorted(reasons.items(), key=lambda kv: -kv[1]):
            print(f"Not compiled ({count}): {reason}")
    if check:
        return 1 if changes else 0
    return 0


_WIKI_FINDING_LABELS = {
    "cites-changed-source": "Cites a source that changed or is gone since the page was written",
    "source-changed": "Source page older than its raw file",
    "source-raw-missing": "Source page whose raw file is gone",
    "cites-missing-source": "Cites a source that does not exist",
    "wiki-only-support": "Supported only by other wiki pages",
    "possible-duplicate": "Possible duplicate",
}


def _stale_wiki(root: Path, *, json_output: bool) -> int:
    """`lnk stale --wiki`: is the compiled wiki still standing on its sources?"""
    from link_core.wiki_integrity import wiki_findings

    report = wiki_findings(root)
    findings = report["findings"]
    assert isinstance(findings, list)
    if json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if findings else 0
    if not findings:
        print(f"Wiki checked: {report['pages_checked']} pages; every citation reaches a current source and no "
              "two pages look like the same one.")
        return 0
    print(f"Wiki checked: {report['pages_checked']} pages, {len(findings)} finding(s).")
    current = ""
    for finding in findings:
        label = _WIKI_FINDING_LABELS.get(str(finding["kind"]), str(finding["kind"]))
        if label != current:
            print(f"\n{label}:")
            current = label
        print(_core_terminal_text(f"  {finding['page']}: {finding['evidence']}"))
        if finding.get("other"):
            print(f"    and {finding['other']}")
    print("\nRe-read the changed sources and refresh the pages that cite them; nothing was rewritten.")
    return 1


def _compile_global(wiki_dir: Path, *, targets: str, check: bool, dry_run: bool, json_output: bool,
                    home: Path | None = None) -> int:
    """`lnk compile --global`: personal memory into agents' global instruction files.

    Always from the personal workspace, the one every later refresh follows:
    compiling some other workspace's memories would be undone by the next
    memory change. A workspace that was only resolved from the current
    directory gives way to it; one named explicitly is refused.
    """
    from link_core.global_compile import (
        GLOBAL_TARGET_KEYS,
        ZED_PERMISSIONS,
        apply_global_plan,
        detected_global_targets,
        personal_wiki_dir,
        plan_global_compile,
    )
    from link_core.zed_permissions import ZED_SETTINGS

    personal = personal_wiki_dir()
    if wiki_dir.resolve() != personal.resolve():
        if wiki_dir.resolve() != (Path.cwd() / "wiki").resolve():
            print(f"lnk compile --global writes your personal memory, from {personal.parent} (LINK_WORKSPACE, "
                  f"else ~/link), not from {wiki_dir.parent}: global files follow the personal workspace only. "
                  "Run it without a path, or set LINK_WORKSPACE to make that workspace your personal one.",
                  file=sys.stderr)
            return 2
        if not personal.exists():
            print(f"No personal workspace at {personal.parent} (LINK_WORKSPACE, else ~/link): "
                  "`lnk compile --global` writes your personal memory from it. Create it with `lnk onboard`.",
                  file=sys.stderr)
            return 2
        print(f"Global files follow your personal workspace: compiling from {personal.parent}, "
              f"not {wiki_dir.parent}.", file=sys.stderr)
        wiki_dir = personal

    chosen = [key.strip() for key in targets.split(",") if key.strip()] if targets else None
    if chosen == ["all"]:
        chosen = list(GLOBAL_TARGET_KEYS)
    known = (*GLOBAL_TARGET_KEYS, ZED_PERMISSIONS)
    unknown = [key for key in chosen or [] if key not in known]
    if unknown:
        print(f"Unknown global target(s): {', '.join(unknown)}. Choose from: {', '.join(known)}",
              file=sys.stderr)
        return 2
    if chosen and "zed" in chosen and ZED_PERMISSIONS not in chosen:
        chosen.append(ZED_PERMISSIONS)  # Zed's rules live in its settings, its memory in AGENTS.md
    plan = plan_global_compile(_core_memory_records(wiki_dir), home or Path.home(), targets=chosen)
    written = [] if (check or dry_run) else apply_global_plan(plan)
    summary = {
        "mode": "check" if check else "dry-run" if dry_run else "write",
        "changed": sorted(plan.files), "unchanged": plan.unchanged, "written": written,
        "included": plan.included, "dropped": plan.dropped, "excluded": plan.excluded, "conflicts": plan.conflicts,
        "zed_rules_skipped": plan.zed_rules_skipped, "zed_permissions_snippet": plan.zed_snippet,
        "no_room": plan.no_room, "skipped": plan.skipped,
    }
    if json_output:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        verb = "Would update" if (check or dry_run) else "Updated"
        for rel in sorted(plan.files):
            if plan.files[rel] is None:
                print(f"{'Would remove' if (check or dry_run) else 'Removed'}: ~/{rel} (Link wrote it; "
                      "it is no longer needed)")
            elif rel == ZED_SETTINGS:
                count = len(plan.included.get(ZED_PERMISSIONS, []))
                print(f"{verb}: ~/{rel} (Zed tool permissions from {count} "
                      f"{'memory' if count == 1 else 'memories'} with rules)")
            else:
                count = len(plan.included.get(_global_key(rel), []))
                print(f"{verb}: ~/{rel} ({count} {'memory' if count == 1 else 'memories'})")
        for rel in plan.unchanged:
            print(f"Up to date: ~/{rel}")
        if not plan.files and not plan.unchanged:
            if plan.conflicts or plan.dropped or plan.no_room or plan.skipped:
                print("Nothing written" + (f" to {', '.join(chosen)}" if chosen else "") + ": see why below.")
            elif chosen:  # every file asked for gets at least an empty block; only Zed's permissions wait
                print(f"Nothing written to {', '.join(chosen)}: no reviewed rule for Zed's permissions yet. "
                      "`--targets zed` keeps them in step from the first one.")
            elif not detected_global_targets(home or Path.home()):
                print("No global instruction files to write: no Windsurf, Kiro or Zed install found. "
                      "Pass --targets windsurf,kiro,zed to write anyway.")
            else:
                print("No global instruction files to write yet: no reviewed personal memory. "
                      "Pass --targets windsurf,kiro,zed to set the files up now; they fill in as memories are "
                      "reviewed.")
        for item in plan.dropped:
            print(f"Left out of {item['target']} (size limit): {item['name']} - {item['reason']}")
        for item in plan.no_room:
            print(f"No room: ~/{item['path']} - {item['reason']}")
        for item in plan.skipped:
            print(f"Not written: ~/{item['path']} - {item['reason']}")
        for item in plan.conflicts:
            print(f"Not touched: ~/{item['path']} - {item['reason']}")
        if plan.zed_snippet:
            print("Zed tool permissions to merge into ~/.config/zed/settings.json by hand:")
            print("\n".join(f"  {line}" for line in plan.zed_snippet.splitlines()))
        for item in plan.zed_rules_skipped:
            print(f"Not in Zed's permissions: {item['rule']} ({item['name']}) - {item['reason']}")
    return 1 if check and plan.files else 0


# Commands after which a memory may have joined, changed or left the reviewed set.
_MEMORY_CHANGING_COMMANDS = {
    "review-memory", "archive-memory", "restore-memory", "forget-memory", "update-memory", "remember",
    "accept-capture", "set-memory-visibility", "sync", "team-sync", "import", "enforce", "restore-backup",
    "migrate",
}


def _refresh_global_files(target: Path, home: Path | None = None) -> None:
    """Keep the global files `lnk compile --global` wrote in step with the reviewed memories.

    Only the personal workspace feeds them, so a change in some other
    workspace (a team's, a scratch one) never rewrites a person's global
    files. Only files that already carry Link's block are rewritten, so
    nothing new appears in a home directory without `lnk compile --global`.
    Never fails the command that triggered it.
    """
    try:
        from link_core.global_compile import refresh_after_memory_change

        warnings: list[dict[str, str]] = []
        refresh_after_memory_change(_resolve_wiki_dir(target), home, warnings)
        for item in warnings:
            print(f"No room for your memory in ~/{item['path']}: {item['reason']}", file=sys.stderr)
    except Exception as exc:  # the memory change itself already succeeded
        print(f"Could not refresh compiled global instruction files: {exc}", file=sys.stderr)


def _global_key(rel: str) -> str:
    from link_core.global_compile import GLOBAL_TARGETS

    return next((target.key for target in GLOBAL_TARGETS if target.path == rel), "")


_ORIGIN_FINDING_LABELS = {
    "origin_revised": "Revised where it came from",
    "origin_removed": "Removed where it came from",
    "origin_missing": "Its file is gone",
    "origin_line_gone": "Its line is gone from the file",
}


def _stale_imports(wiki_dir: Path, *, json_output: bool) -> int:
    """`lnk stale --imports`: has an imported memory's origin moved on?"""
    from link_core.importers import origin_findings

    records = [record for record in _core_memory_records(wiki_dir) if _core_is_active_memory(record)]
    report = origin_findings(records, Path.home())
    findings = report["findings"]
    assert isinstance(findings, list)
    if json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if findings else 0
    unchecked = int(str(report["unchecked"]))
    note = (f" {unchecked} could not be checked ({report['unchecked_reason'] or 'origin not readable here'})."
            if unchecked else "")
    if not report["checked"] and not unchecked:
        print("No imported memories to check: nothing here records where it was imported from. "
              "Memories accepted from `lnk import` from now on do.")
        return 0
    count = int(str(report["checked"]))
    checked = f"{count} imported memor{'y' if count == 1 else 'ies'}"
    if not findings:
        print(f"Checked {checked}: {'it is' if count == 1 else 'each is'} still as its origin has it.{note}")
        return 0
    print(f"Checked {checked}: {len(findings)} finding{'' if len(findings) == 1 else 's'}.{note}")
    current = ""
    for finding in sorted(findings, key=lambda item: str(item["kind"])):
        label = _ORIGIN_FINDING_LABELS.get(str(finding["kind"]), str(finding["kind"]))
        if label != current:
            print(f"\n{label}:")
            current = label
        print(_core_terminal_text(f"  {finding['name']}: {finding['evidence']}"))
        name = str(finding["name"])
        if finding.get("now"):
            print("    Replace it: " + _display_command(
                ["lnk", "remember", str(finding["now"]), str(wiki_dir.parent), "--supersedes", name]))
        else:
            print("    Retire it:  " + _display_command(["lnk", "archive-memory", name, str(wiki_dir.parent)]))
    print("\nNothing was rewritten. Each line above is yours to run, or not: an origin that moved on "
          "does not mean your memory is wrong.")
    return 1


def folder(
    target: Path, *, untrusted: str | None = None, trusted: str | None = None, json_output: bool = False,
) -> int:
    """Mark a folder untrusted (no memory given or captured there), trust it again, or list them."""
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    root = _resolve_link_root(target)
    if untrusted and trusted:
        print("Use --untrusted or --trusted, not both.", file=sys.stderr)
        return 2
    if untrusted or trusted:
        try:
            result = _core_set_folder_trust(root, str(untrusted or trusted), untrusted=bool(untrusted))
        except ValueError as exc:
            print(f"Could not change the folder: {exc}", file=sys.stderr)
            return 1
        if json_output:
            print(json.dumps(result, indent=2))
            return 0
        where = result["folder"]
        if untrusted:
            _print_text(
                (f"Marked untrusted: {where}" if result["changed"] else f"Already marked untrusted: {where}")
                + "\nIn it and every folder below, Link gives agents no memory and proposes none from their "
                "sessions. Rules on tool calls still apply."
                + "\nUndo: " + _display_command(["lnk", "folder", "--trusted", str(where), str(target)])
            )
        elif result["covered_by"]:
            _print_text(
                f"{where} was not marked itself; it is inside {result['covered_by']}, which still is."
                + "\nTrust that one: " + _display_command(["lnk", "folder", "--trusted", str(result["covered_by"]), str(target)])
            )
        else:
            _print_text(f"Trusted again: {where}" if result["changed"] else f"Was not marked untrusted: {where}")
        return 0
    folders = _core_untrusted_folders(root)
    here = _core_untrusted_parent(root, Path.cwd())
    if json_output:
        print(json.dumps({"folders": folders, "current_folder_untrusted": bool(here)}, indent=2))
        return 0
    if not folders:
        _print_text(
            "No folder is marked untrusted: Link works the same everywhere."
            "\nWorking in code you have not vetted? Keep memory out of it: "
            + _display_command(["lnk", "folder", "--untrusted", ".", str(target)])
        )
        return 0
    lines = [f"Untrusted folders ({len(folders)}): no memory given to agents there, none proposed from their sessions."]
    lines += [f"  {item}" + ("   <- you are here" if item == here else "") for item in folders]
    lines.append("Trust one again: " + _display_command(["lnk", "folder", "--trusted", "<folder>", str(target)]))
    _print_text("\n".join(lines))
    return 0


def checkup(repo: Path = Path("."), *, every_project: bool = False, limit: int = 20, json_output: bool = False) -> int:
    """What agents already remember here, and what is wrong with it. No workspace needed; reads only."""
    from link_core.checkup import render_checkup_text, run_checkup

    folder = repo.expanduser().resolve()
    if not folder.is_dir():
        print(f"lnk checkup: {folder} is not a folder", file=sys.stderr)
        return 2
    report = run_checkup(_core_detect_repo_root(folder) or folder, every_project=every_project)
    if json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        _print_text(render_checkup_text(report, limit=max(1, limit)))
    return 0


def stale(target: Path, *, repo: Path = Path("."), json_output: bool = False, instructions: bool = False,
          wiki: bool = False, imports: bool = False) -> int:
    """Report memories that name repository paths git no longer has.

    Read-only by design. A memory that mentions something that moved is a
    question for a person, not a rewrite to apply automatically, so findings
    are printed and the review gate stays where it is.
    """
    from link_core.staleness import StalenessChecker, describe_findings

    if sum((wiki, instructions, imports)) > 1:
        # Checks of different things, each with its own report and exit code: one at a time.
        print("lnk stale: --wiki, --instructions and --imports are separate checks; run them one after "
              "the other.", file=sys.stderr)
        return 2
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    if wiki:
        return _stale_wiki(_resolve_link_root(target), json_output=json_output)
    if imports:
        return _stale_imports(wiki_dir, json_output=json_output)
    repo_dir = Path(repo).expanduser().resolve()
    inside = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "--is-inside-work-tree"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    ) if repo_dir.is_dir() else None
    if inside is None or inside.returncode != 0 or inside.stdout.strip() != "true":
        # Saying "no stale references" about a folder git cannot read was a
        # false all-clear; a script checking the exit code believed it.
        message = f"{repo_dir} is not a git repository; lnk stale checks memories against git history"
        if json_output:
            print(json.dumps({"repo": str(repo_dir), "error": message}, indent=2))
        else:
            print(message, file=sys.stderr)
        return 2
    if instructions:
        return _stale_instructions(target, wiki_dir, repo_dir, json_output=json_output)
    # Archived and expired memories are already out of the way; questioning
    # them would only add noise to a report that must stay quiet by default.
    records = [record for record in _core_memory_records(wiki_dir) if _core_is_active_memory(record)]
    # History answers are cached per HEAD beside the workspace's other
    # caches, so re-running `lnk stale` on a large repository is fast.
    checker = StalenessChecker(repo_dir, cache_path=_resolve_link_root(target) / ".link-cache" / "staleness-v1.json")
    flagged: list[dict[str, object]] = []
    for record in records:
        text = f"{record.get('body') or ''}\n{record.get('context') or ''}"
        anchors = record.get("anchors")
        findings = checker.findings(text) + checker.anchor_findings(anchors if isinstance(anchors, list) else None)
        if not findings:
            continue
        flagged.append({
            "name": str(record.get("name") or ""),
            "title": str(record.get("title") or record.get("name") or ""),
            "path": str(record.get("path") or ""),
            "findings": [
                {
                    key: finding.get(key, "")
                    for key in ("kind", "path", "reference", "reason", "successor", "evidence")
                    if key in finding or key in {"path", "successor"}
                }
                for finding in findings
            ],
            "lines": describe_findings(findings),
        })
    checked = len(records)
    checker.save_cache()
    if json_output:
        # Same facts as the text report, for surfaces such as LinkBar that
        # show them without re-running git themselves.
        print(json.dumps({
            "repo": str(repo_dir),
            "checked": checked,
            "flagged": len(flagged),
            "memories": flagged,
            "changed": False,
        }, indent=2, ensure_ascii=False))
        return 1 if flagged else 0
    for entry in flagged:
        print(_core_terminal_text(entry["name"] or entry["path"]))
        for line in entry["lines"]:  # type: ignore[union-attr]
            print(_core_terminal_text(f"  {line}"))
    if not flagged:
        print(f"No stale repository references in {checked} active memories ({repo_dir}).")
        return 0
    print(
        f"\n{len(flagged)} of {checked} active memories name things that changed in {repo_dir}."
        "\nNothing was changed. Review each one and update or archive it."
    )
    # Exit 1 when anything is flagged, like a linter, so CI and scripts can
    # act on it; 2 is reserved for "could not check".
    return 1


def approve_held_call(target: Path, request_id: str | None, *, json_output: bool = False, yes: bool = False) -> int:
    """Let one held tool call through once, or list the calls waiting for you.

    The call is shown before anything is granted; at a terminal the person
    confirms it (`--yes` skips that). LinkBar runs this without a terminal
    and shows the call itself. `--json` shows nothing to confirm, so at a
    terminal it approves only with `--yes`.
    """
    from link_core import approvals

    printable = approvals.printable  # requests filed before Link wrote out control characters

    root = _resolve_link_root(target)
    if not request_id:
        waiting = approvals.pending(root)
        if json_output:
            print(json.dumps({"pending": waiting}, indent=2))
            return 0
        if not waiting:
            print("No tool calls are waiting for your OK.")
            return 0
        print("Tool calls waiting for your OK (each approval lets the exact call through once):")
        for row in waiting:
            held_on = f"held on {row.get('agent')} by \"{row.get('title')}\" ({row.get('rule')})"
            print(printable(f"\n  {row['id']}  {held_on}"))
            for line in str(row.get("display") or "").splitlines():
                print(f"      {printable(line)}")
        print(f"Approve one: {_display_command(['lnk', 'approve', '<id>', str(target)])}")
        return 0
    missing = f"No held call {request_id!r} is waiting (requests expire after a day, approvals after 10 minutes)."
    row = next((row for row in approvals.pending(root) if row["id"] == request_id.strip().lower()), None)
    if row is None:
        print(json.dumps({"approved": False, "error": missing}) if json_output else missing,
              file=sys.stdout if json_output else sys.stderr)
        return 1
    # Both ends at a terminal: on Windows the NUL device reports itself as one, and a
    # caller that captures the output (LinkBar, a script) shows the call itself.
    interactive = not yes and sys.stdin.isatty() and sys.stdout.isatty()
    if json_output and interactive:
        plain = _display_command(["lnk", "approve", request_id, str(target)])
        print(json.dumps({"approved": False, "error": f"At a terminal, --json approves only with --yes: run {plain} "
                          "to see the call first, or add --yes."}))
        return 1
    if not json_output:
        print(printable(f"Held on {row.get('agent')} by \"{row.get('title')}\" ({row.get('rule')}):"))
        for line in str(row.get("display") or "").splitlines():
            print(f"  {printable(line)}")
        if interactive:
            try:
                answer = input("Approve once? [y/N] ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in {"y", "yes"}:
                print("Not approved; the call stays held.")
                return 1
    try:
        entry = approvals.approve(root, request_id)
    except TimeoutError:
        busy = "Link's approvals file is busy; nothing was approved. Try again in a moment."
        print(json.dumps({"approved": False, "error": busy}) if json_output else busy,
              file=sys.stdout if json_output else sys.stderr)
        return 1
    if entry is None:
        print(json.dumps({"approved": False, "error": missing}) if json_output else missing,
              file=sys.stdout if json_output else sys.stderr)
        return 1
    if json_output:
        print(json.dumps({"approved": True, "id": request_id, "call": entry.get("display")}))
    else:
        print(f"Approved once. The agent can now run exactly that again within {approvals.GRANT_MINUTES} minutes; "
              "after that, or for anything different, it asks again.")
    return 0


def receipt(target: Path, *, sessions: int = 3, json_output: bool = False) -> int:
    """What reached the agents from memory, session by session.

    Built from the local retrieval ledger, which never records queries: the
    receipt says which memories an agent was given and what it cost, not
    what was asked.
    """
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    root = _resolve_link_root(target)
    receipts = _core_memory_receipts(_core_load_usage(root), sessions=max(1, min(sessions, 20)))
    titles = {str(record.get("name") or ""): str(record.get("title") or "") for record in _core_memory_records(wiki_dir)}
    for item in receipts:
        used_list = item.get("memories_used")
        for used in used_list if isinstance(used_list, list) else []:
            if isinstance(used, dict):
                used["title"] = titles.get(str(used.get("name") or ""), "")
                used["exists"] = str(used.get("name") or "") in titles
    if json_output:
        print(json.dumps({
            "recording": not _core_usage_disabled(),
            "sessions": receipts,
        }, indent=2, ensure_ascii=False))
        return 0
    if _core_usage_disabled():
        print("Link is not recording retrievals (LINK_USAGE=off), so there is no receipt to show.")
        return 0
    if not receipts:
        print("No memory has reached an agent yet. Start a session with Link connected, then run this again.")
        return 0
    lines = [f"Link memory receipt - last {len(receipts)} session(s)", ""]
    for item in receipts:
        started = str(item["started"]).replace("T", " ").replace("Z", " UTC")
        surfaces = ", ".join(item["surfaces"]) or "unknown surface"  # type: ignore[arg-type]
        project_note = f" · project {item['project']}" if item["project"] else ""
        lines.append(f"Session from {started}{project_note} · via {surfaces}")
        arrival = {"delivered": "arrived", "truncated": "ARRIVED CUT OFF", "missing": "DID NOT ARRIVE",
                   "unverified": "arrival not checked"}
        for brief in item["briefs"]:  # type: ignore[union-attr]
            size = f" · ~{brief['tokens']} tokens" if brief.get("tokens") else ""
            cut = " · cut to fit" if brief.get("truncated") else ""
            landed = f" · {arrival.get(str(brief['delivery']), brief['delivery'])}" if brief.get("delivery") else ""
            lines.append(f"  Session brief: {brief['memories']} memories{size}{cut}{landed}")
        lines.append(f"  Recalls: {item['recalls']}")
        if item["guard_reminders"]:
            lines.append(f"  Guard reminders: {', '.join(item['guard_reminders'])}")  # type: ignore[arg-type]
        reminders = item.get("code_reminders") or []
        if reminders:
            named = sorted({name for entry in reminders for name in entry.get("memories", [])})  # type: ignore[union-attr]
            lines.append(f"  Shown when the agent opened anchored code: {', '.join(named)}")
        checks = item.get("rule_checks") or []
        if checks:
            decisions = [str(check.get("decision")) for check in checks]  # type: ignore[union-attr]
            asked = sum(1 for decision in decisions if decision in {"ask", "held"})
            blocked = decisions.count("deny")
            approved = decisions.count("approved")
            line = f"  Rules enforced on tool calls: {asked} asked for your OK, {blocked} blocked"
            lines.append(line + (f", {approved} let through once after your approval" if approved else ""))
        delivery = item.get("delivery") or {}
        if item.get("anything_undelivered"):
            lines.append(
                "  Warning: the transcript shows "
                f"{delivery.get('missing', 0)} injection(s) never arrived and {delivery.get('truncated', 0)} "  # type: ignore[union-attr]
                "arrived cut off; the agent worked without some of that memory."
            )
        used_list = item["memories_used"]
        if used_list:
            lines.append("  Memories your agent was given:")
            for used in used_list:  # type: ignore[union-attr]
                if used["name"] == _core_forgotten:
                    lines.append(f"    - a memory you have since forgotten x{used['times']}")
                    continue
                label = used.get("title") or used.get("name")
                gone = "" if used.get("exists") else " (no longer in the store)"
                lines.append(f"    - {label} [{used['name']}] x{used['times']}{gone}")
        total = item["estimated_tokens"]
        size_line = f"  About {total} tokens of memory in total" if total else "  Size not recorded (older events)"
        lines.append(size_line + ("; something was cut to fit a budget." if item["anything_truncated"] else "."))
        lines.append("")
    lines.append(f"Why is a memory there? {_display_command(['lnk', 'explain-memory', '<name>', str(target)])}")
    lines.append(f"Wrong? {_display_command(['lnk', 'forget-memory', '<name>', str(target), '--confirm'])}")
    print("\n".join(lines))
    return 0


def rebuild_backlinks(target: Path) -> int:
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        backlinks = _build_backlinks(wiki_dir)
    except OSError as exc:
        print(f"Could not rebuild backlinks: {exc}", file=sys.stderr)
        return 1
    out_path = wiki_dir / "_backlinks.json"
    _core_atomic_write_json(out_path, backlinks)
    page_count = len(_wiki_pages(wiki_dir))
    edge_count = sum(len(targets) for targets in backlinks["forward"].values())
    code, text = _core_render_rebuild_backlinks_text(
        out_path=out_path,
        page_count=page_count,
        edge_count=edge_count,
    )
    _print_text(text)
    return code


def rebuild_index(target: Path) -> int:
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        result = _core_rebuild_index(wiki_dir)
    except OSError as exc:
        print(f"Could not rebuild index: {exc}", file=sys.stderr)
        return 1
    code, text = _core_render_rebuild_index_text(result, index_path=wiki_dir / "index.md")
    _print_text(text)
    return code


def remember(
    target: Path,
    text: str,
    title: str | None = None,
    memory_type: str | None = None,
    scope: str = "user",
    tags: str | None = None,
    source: str = "manual",
    allow_duplicate: bool = False,
    allow_conflict: bool = False,
    allow_secret: bool = False,
    project: str | None = None,
    visibility: str | None = None,
    review_after: str | None = None,
    expires_at: str | None = None,
    trigger: str | None = None,
    applies_when: str | None = None,
    supersedes: str | None = None,
    context: str | None = None,
    enforce: list[str] | None = None,
    json_output: bool = False,
) -> int:
    if not text or not text.strip():
        print("Memory text is required", file=sys.stderr)
        return 1
    if memory_type is None:
        # "I prefer X" saved as a generic note gets the wrong trust window
        # and misses preference-scoped conflict checks. When the user didn't
        # choose a type, use the same cues the capture pipeline trusts.
        classified = _core_classify_memory_segment(text.strip().splitlines()[0], explicit=True)
        memory_type = str(classified["memory_type"]) if classified else "note"
    try:
        result = _write_memory_page(
            target,
            text,
            title=title,
            memory_type=memory_type,
            scope=scope,
            tags=tags,
            source=source,
            allow_duplicate=allow_duplicate,
            allow_conflict=allow_conflict,
            allow_secret=allow_secret,
            project=project or _default_project(target),
            project_explicit=bool(project),
            visibility=visibility,
            review_after=review_after,
            expires_at=expires_at,
            trigger=trigger,
            applies_when=applies_when,
            supersedes=supersedes,
            context=context,
            enforce=enforce,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not remember: {exc}", file=sys.stderr)
        if "missing wiki directory" in str(exc):
            print(
                f"No workspace yet? Create one with {_display_command(['lnk', 'onboard'])} "
                f"(builds {_default_workspace()}), then pathless commands find it automatically.",
                file=sys.stderr,
            )
        return 1

    return _emit_json_or_text(
        result,
        json_output,
        lambda payload: _core_render_remember_text(payload, target=target),
    )


def _read_proposal_input(target: Path, value: str) -> tuple[str, str]:
    raw = value.strip()
    if raw == "-":
        return sys.stdin.read(), "stdin"
    candidates = [Path(raw).expanduser()]
    target_path = target.expanduser()
    if not Path(raw).is_absolute():
        candidates.append((target_path / raw).expanduser())
    for candidate in candidates:
        try:
            is_file = candidate.exists() and candidate.is_file()
        except OSError:
            is_file = False
        if is_file:
            return candidate.read_text(encoding="utf-8", errors="replace"), str(candidate)
    return value, "inline"


def propose_memories(
    target: Path,
    source_input: str,
    limit: int = 10,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    text, source = _read_proposal_input(target, source_input)
    if not text.strip():
        print("Memory proposal input is required", file=sys.stderr)
        return 1
    result = _propose_memories_from_text(
        wiki_dir,
        text,
        source=source,
        limit=max(1, min(limit, 20)),
        project=project or _default_project(target),
        command_target=target,
    )

    if json_output:
        print(json.dumps(result, indent=2))
        return 0

    code, text = _core_render_propose_memories_text(result)
    _print_text(text)
    return code


def suggest(
    target: Path, memory: str, quote: str, *, memory_type: str = "preference",
    project: str = "", title: str = "", json_output: bool = False,
) -> int:
    """An agent's suggestion, checked against what the user typed; saves nothing."""
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    root = _resolve_link_root(target)
    marked = _core_untrusted_parent(root, Path.cwd())
    if marked:
        print(_core_untrusted_notice(marked), file=sys.stderr)
        return 1
    own, recent = _core_session_transcripts()
    payload = _core_suggest_memory(
        root, memory, quote, records=_memory_records(wiki_dir), memory_type=memory_type,
        project=project, title=title, own_transcripts=own, recent_transcripts=recent,
    )
    if payload["suggested"]:
        _append_log(wiki_dir, _utc_timestamp(), "suggest", f"Suggested a memory for review at {payload['capture']}",
                    [f"Quote found in the session: {'yes' if payload['quote_found'] else 'could not check'}"])
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        _print_text(_core_render_suggestion(payload))
    return 0 if payload["suggested"] else 1


def capture_session(
    target: Path,
    source_input: str,
    title: str | None = None,
    limit: int = 10,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)

    text, source = _read_proposal_input(root, source_input)
    if not text.strip():
        print("Session capture input is required", file=sys.stderr)
        return 1

    project_name = project or _default_project(root)
    capture_record = _core_write_session_capture(
        root,
        text=text,
        source=source,
        title=title,
        project=project_name,
        default_source="inline",
        path_source=True,
    )
    rel_path = str(capture_record["path"])
    result = _propose_memories_from_text(
        wiki_dir,
        text,
        source=rel_path,
        limit=max(1, min(limit, 20)),
        project=project_name,
        command_target=root,
    )
    payload = {
        "captured": True,
        "path": rel_path,
        "source_input": source,
        "title": capture_record["title"],
        "project": capture_record["project"],
        "secret_warnings": capture_record["secret_warnings"],
        "proposals": result,
    }
    _append_log(
        wiki_dir,
        str(capture_record["timestamp"]),
        "capture-session",
        f"Captured proposal-only session notes at {rel_path}",
        [
            f"Source input: {source}",
            f"Project: {capture_record['project'] or 'none'}",
            f"Secret warnings: {', '.join(capture_record['secret_warnings']) if capture_record['secret_warnings'] else 'none'}",
            f"Proposals: {result['count']}",
        ],
    )

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    _print_text(_core_render_capture_session_text(payload))
    return 0


def session_end(
    target: Path,
    source_input: str,
    title: str | None = None,
    limit: int = 3,
    project: str | None = None,
    proposal_text: str | None = None,
    decision_trail: list[str] | None = None,
    conversation_id: str | None = None,
    exclude_fingerprints: Collection[str] = (),
    json_output: bool = False,
    untrusted_inputs: list[str] | None = None,
    commit: str = "",
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)

    text, source = _read_proposal_input(root, source_input)
    if not text.strip():
        print("Session-end input is required", file=sys.stderr)
        return 1

    project_name = project or _default_project(root)
    capture_record = _core_write_session_capture(
        root,
        text=text,
        source=source,
        title=title or "Session end",
        project=project_name,
        default_source="session-end",
        path_source=True,
        proposal_text=proposal_text,
        decision_trail=decision_trail,
        conversation_id=conversation_id,
        untrusted_inputs=untrusted_inputs,
        commit=commit,
    )
    rel_path = str(capture_record["path"])
    # The raw capture keeps the full session for review context, but memory
    # proposals are mined from proposal_text when given (the user's turns only)
    # so the assistant's prose is never proposed as the user's preference.
    result = _propose_memories_from_text(
        wiki_dir,
        proposal_text if proposal_text is not None else text,
        source=rel_path,
        limit=max(1, min(limit, 10)),
        project=project_name,
        command_target=root,
        exclude_fingerprints=exclude_fingerprints,
    )
    payload = {
        "captured": True,
        "path": rel_path,
        "source_input": source,
        "title": capture_record["title"],
        "project": capture_record["project"],
        "secret_warnings": capture_record["secret_warnings"],
        "proposals": result,
    }
    _append_log(
        wiki_dir,
        str(capture_record["timestamp"]),
        "session-end",
        f"Captured proposal-only session end notes at {rel_path}",
        [
            f"Source input: {source}",
            f"Project: {capture_record['project'] or 'none'}",
            f"Secret warnings: {', '.join(capture_record['secret_warnings']) if capture_record['secret_warnings'] else 'none'}",
            f"Proposals: {result['count']}",
        ],
    )

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    _print_text(_core_render_session_end_text(payload))
    return 0


def _capture_records(target: Path, limit: int = 20, project: str | None = None) -> list[dict[str, object]]:
    root = _resolve_link_root(target)
    return _core_capture_records(
        root,
        limit=limit,
        project=project,
        commands_for=lambda rel_path: _core_cli_capture_commands(rel_path, root),
    )


def capture_inbox(
    target: Path,
    limit: int = 20,
    project: str | None = None,
    json_output: bool = False,
    proposal_limit: int = 3,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    payload = _core_capture_inbox(
        root,
        limit=limit,
        project=project,
        proposal_limit=max(1, min(proposal_limit, 50)),
        commands_for=lambda rel_path: _core_cli_capture_commands(rel_path, root),
    )
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    _print_text(_core_render_capture_inbox_text(payload))
    return 0


def _capture_review_summary(target: Path, project: str | None = None, limit: int = 3) -> dict[str, object]:
    root = _resolve_link_root(target)
    summary = _core_capture_review_summary(
        root,
        limit=limit,
        project=project,
        commands_for=lambda rel_path: _core_cli_capture_commands(rel_path, root),
    )
    project_args = ["--project", str(summary["project"])] if summary["project"] else []
    summary["next_action"] = _core_display_command(["lnk", "capture-inbox", str(root), *project_args])
    return summary


def _clear_capture_if_handled(root: Path, wiki_dir: Path, capture_path: object, project: str | None) -> bool:
    """Remove a capture once everything it offers is memory or dismissed."""
    try:
        if not isinstance(capture_path, Path) or not capture_path.is_file():
            return False
        remaining = _core_capture_proposal_fingerprints(
            capture_path.read_text(encoding="utf-8", errors="replace"), project=project or None,
        )
        saved = {
            _core_proposal_fingerprint(str(record.get("tldr") or record.get("snippet") or ""))
            for record in _memory_records(wiki_dir)
        }
        if remaining and remaining <= saved | set(_core_load_dismissed_fingerprints(root)):
            capture_path.unlink()
            return True
    except OSError:
        pass
    return False


def _accept_capture_all(
    target: Path, root: Path, wiki_dir: Path, capture: str,
    *, project: str | None, json_output: bool, keep_pending: bool = False,
    routine_only: bool = False,
) -> int:
    """Accept every proposal in one capture; duplicates, conflicts and
    injection-shaped proposals are skipped and reported, never forced.
    Accepting is the person's review: each saved memory is marked reviewed
    unless they asked to keep it pending.

    `routine_only` also leaves anything that came from something an agent
    read (another agent's store, an imported file, outside content) for a
    look of its own, so one keystroke only ever saves what you said."""
    try:
        selection = _core_capture_proposal_selection(
            root, capture, index=1, project=project,
            default_project=_default_project(root),
            propose_memories=lambda notes, rel_path, proposal_limit, project_name, curated=False: _propose_memories_from_text(
                wiki_dir, notes, source=rel_path, limit=50,
                project=project_name, command_target=root,
                exclude_fingerprints=set(_core_load_dismissed_fingerprints(root)),
                curated=curated,
            ),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    proposals_obj = selection.get("proposals")
    items = proposals_obj.get("proposals") if isinstance(proposals_obj, dict) else []
    items = [item for item in items if isinstance(item, dict)]
    created, skipped = [], []
    already = 0
    saved_before = {
        _core_proposal_fingerprint(str(record.get("tldr") or record.get("snippet") or ""))
        for record in _memory_records(wiki_dir)
    }
    capture_meta = selection.get("meta") if isinstance(selection.get("meta"), dict) else {}
    try:
        capture_text = Path(str(selection.get("capture_path"))).read_text(encoding="utf-8", errors="replace")
    except OSError:
        capture_text = ""
    from_user = _core_capture_proposal_source(capture_text) is not None
    live_records = _memory_records(wiki_dir)
    for position, proposal in enumerate(items, start=1):
        # Accepted earlier from this capture (or saved some other way): done,
        # not a duplicate that needs a decision.
        if _core_proposal_fingerprint(_core_memory_summary_line(str(proposal.get("memory") or ""))) in saved_before:
            already += 1
            continue
        if routine_only:
            attention = _core_proposal_attention(
                proposal, records=live_records, meta=capture_meta,
                mined_from_user_turns=from_user, project=str(selection.get("project") or ""), others=items,
            )
            if attention:
                skipped.append({"index": position, "title": str(proposal.get("title") or ""),
                                "reason": "; ".join(item["detail"] for item in attention)})
                continue
        said_both = _core_contradicting_proposal(proposal, items, project=str(selection.get("project") or ""))
        if said_both:
            skipped.append({"index": position, "title": str(proposal.get("title") or ""),
                            "reason": f"the same session also says \u201c{said_both}\u201d"})
            continue
        # One keystroke must never turn an injection-shaped proposal into
        # memory: it waits for a look and an --index accept, like a conflict.
        labels = proposal.get("injection_warnings")
        held = [str(label) for label in labels] if isinstance(labels, list) else []
        held = held or _core_injected_instruction_warnings(
            f"{proposal.get('title') or ''}\n{proposal.get('memory') or ''}")
        if held:
            skipped.append({"index": position, "title": str(proposal.get("title") or ""),
                            "reason": "reads like an injected instruction: " + ", ".join(held)})
            continue
        pseudo = dict(selection)
        pseudo["proposal"] = proposal
        pseudo["proposal_index"] = position
        args = _core_capture_accept_memory_args(pseudo)
        result = _write_memory_page(
            target, str(args["text"]), title=str(args["title"]),
            memory_type=str(args["memory_type"]), scope=str(args["scope"]),
            visibility=str(args["visibility"] or "") or None,
            tags=args["tags"] if isinstance(args["tags"], str) else None,
            source=str(args["source"]), allow_duplicate=False, allow_conflict=False,
            project=str(args["project"]),
            trigger=str(args.get("trigger") or "") or None,
            context=str(args.get("context") or "") or None,
        )
        if result.get("created"):
            created.append(str(result.get("name")))
            _core_record_memory_provenance(root, str(result.get("path") or ""), pseudo)
            if not keep_pending:
                _review_accepted_memory(target, str(result.get("name")))
        else:
            reason = "conflict" if result.get("conflict") else "duplicate"
            skipped.append({"index": position, "title": str(args["title"]), "reason": reason})
    cleared = False
    if not skipped:
        cleared = _clear_capture_if_handled(root, wiki_dir, selection.get("capture_path"), project)
    if created:
        _append_log(
            wiki_dir, _core_utc_timestamp(), "accept-capture",
            f"Accepted {len(created)} proposal(s) from {selection['capture']}",
            [f"- {name}" for name in created],
        )
    if json_output:
        print(json.dumps({
            "accepted": created, "skipped": skipped, "already_saved": already, "capture_cleared": cleared,
            "reviewed": [] if keep_pending else created,
        }, indent=2))
        return 0
    _print_text(f"Accepted {len(created)} of {len(items) - already} proposal(s)"
                + (f" ({already} already saved)" if already else "")
                + ("" if keep_pending or not created else "; accepting them was your review"))
    for name in created:
        _print_text(f"  + {name}")
    for item in skipped:
        _print_text(f"  \u00b7 skipped #{item['index']} ({item['reason']}): {item['title']}")
    if skipped:
        _print_text("\nSkipped items need a human call: accept individually with --index N"
                    " (add --allow-duplicate/--allow-conflict only after checking).")
        if any(str(item["reason"]).startswith("reads like") for item in skipped):
            _print_text("An injected instruction is accepted only if you gave that rule yourself;"
                        " otherwise delete the capture and its proposals stay dismissed.")
    if cleared:
        _print_text("Capture cleared - everything it offered is now memory.")
    return 0


def _review_accepted_memory(target: Path, name: str) -> bool:
    """A person accepting a proposal at the CLI (or in LinkBar) has read it:
    that is their review, so it is not asked for a second time. An agent
    running this command is asked first, like review-memory; the MCP accept
    tool leaves the memory pending."""
    try:
        _mark_memory_reviewed(target, name, note="accepted from a capture")
    except (FileNotFoundError, ValueError):
        return False
    return True


def accept_capture(
    target: Path,
    capture: str,
    index: int = 1,
    title: str | None = None,
    memory_type: str | None = None,
    scope: str | None = None,
    tags: str | None = None,
    project: str | None = None,
    visibility: str | None = None,
    allow_duplicate: bool = False,
    allow_conflict: bool = False,
    accept_all: bool = False,
    keep_pending: bool = False,
    json_output: bool = False,
    routine: bool = False,
    replace: bool = False,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    if replace and (accept_all or routine):
        # Which memory a proposal retires is a call made one proposal at a
        # time, after reading both.
        print("--replace works on one proposal: use it with --index N, not --all or --routine", file=sys.stderr)
        return 1
    if accept_all or routine:
        return _accept_capture_all(target, root, wiki_dir, capture, project=project,
                                   json_output=json_output, keep_pending=keep_pending,
                                   routine_only=routine)
    try:
        selection = _core_capture_proposal_selection(
            root,
            capture,
            index=index,
            project=project,
            default_project=_default_project(root),
            # Exclude dismissed proposals exactly like inbox previews do, so
            # "accept proposal 1" targets the same item the user saw listed.
            propose_memories=lambda notes, rel_path, proposal_limit, project_name, curated=False: _propose_memories_from_text(
                wiki_dir,
                notes,
                source=rel_path,
                limit=proposal_limit,
                project=project_name,
                command_target=root,
                exclude_fingerprints=set(_core_load_dismissed_fingerprints(root)),
                curated=curated,
            ),
        )
    except ValueError as exc:
        message = str(exc)
        if message.startswith("capture not found:"):
            message = f"Capture not found under {root}: {capture}"
        elif message == "capture has no notes":
            message = f"Capture has no notes: {capture}"
        elif message.startswith("proposal index"):
            message = message[:1].upper() + message[1:]
        elif message.startswith("capture has"):
            message = message[:1].upper() + message[1:]
        print(message, file=sys.stderr)
        return 1

    rel_path = str(selection["capture"])
    memory_args = _core_capture_accept_memory_args(
        selection,
        title=title,
        memory_type=memory_type,
        scope=scope,
        visibility=visibility,
        tags=tags,
    )
    result = _write_memory_page(
        target,
        str(memory_args["text"]),
        title=str(memory_args["title"]),
        memory_type=str(memory_args["memory_type"]),
        scope=str(memory_args["scope"]),
        visibility=str(memory_args["visibility"] or "") or None,
        tags=memory_args["tags"] if isinstance(memory_args["tags"], str) else None,
        source=str(memory_args["source"]),
        allow_duplicate=allow_duplicate,
        # --replace asks to retire what this contradicts: find it first,
        # instead of letting --allow-conflict save both live.
        allow_conflict=allow_conflict and not replace,
        project=str(memory_args["project"]),
        trigger=str(memory_args.get("trigger") or "") or None,
        context=str(memory_args.get("context") or "") or None,
    )
    replaced = ""
    candidates = result.get("conflict_candidates")
    if replace and result.get("conflict") and isinstance(candidates, list) and len(candidates) == 1:
        # The proposal revises one memory: the old claim is archived with
        # lineage instead of being left live beside the new one. More than
        # one candidate is a call --replace cannot make for you.
        replaced = str(candidates[0].get("name") or "")
        try:
            result = _write_memory_page(
                target,
                str(memory_args["text"]),
                title=str(memory_args["title"]),
                memory_type=str(memory_args["memory_type"]),
                scope=str(memory_args["scope"]),
                visibility=str(memory_args["visibility"] or "") or None,
                tags=memory_args["tags"] if isinstance(memory_args["tags"], str) else None,
                source=str(memory_args["source"]),
                allow_duplicate=allow_duplicate,
                allow_conflict=False,
                project=str(memory_args["project"]),
                trigger=str(memory_args.get("trigger") or "") or None,
                context=str(memory_args.get("context") or "") or None,
                supersedes=replaced,
            )
        except ValueError as exc:
            # An enforced rule is retired on purpose, never as a side effect.
            print(str(exc), file=sys.stderr)
            return 1
    elif replace and result.get("conflict") and isinstance(candidates, list) and len(candidates) > 1:
        print(f"--replace retires one memory, and this contradicts {len(candidates)}: "
              "archive the ones it replaces (lnk archive-memory NAME), then accept it again", file=sys.stderr)
    payload = _core_capture_accept_payload(selection, result)
    if replaced and result.get("created"):
        payload["replaced"] = replaced
    if result.get("created"):
        payload["provenance"] = _core_record_memory_provenance(root, str(result.get("path") or ""), selection)
        payload["reviewed"] = False if keep_pending else _review_accepted_memory(target, str(result.get("name")))
        # A capture is proposal-only staging. Once its accepted claim is a
        # memory, the file only earns its inbox slot if it still offers
        # something fresh — otherwise the user would have to delete what
        # they already handled (found in the cold walk).
        if _clear_capture_if_handled(root, wiki_dir, selection.get("capture_path"),
                                     str(memory_args["project"]) or None):
            payload["capture_cleared"] = True
        _append_log(
            wiki_dir,
            _utc_timestamp(),
            "accept-capture",
            f"Accepted proposal {selection['proposal_index']} from {rel_path}",
            [
                f"Memory: {result['path']}",
                f"Project: {result.get('project') or 'none'}",
            ] + (["Capture cleared: nothing left to review."] if payload.get("capture_cleared") else []),
        )

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload["accepted"] else 1

    code, text = _core_render_accept_capture_text(payload, target=target)
    _print_text(text)
    return code


def redact_capture(
    target: Path,
    capture: str,
    replacement: str = "[redacted-secret]",
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        payload = _core_redact_capture_file(
            root,
            capture,
            replacement=replacement,
        )
    except ValueError:
        print(f"Capture not found under {root}: {capture}", file=sys.stderr)
        return 1

    if payload["redacted"]:
        labels = payload.get("labels") if isinstance(payload.get("labels"), list) else []
        _append_log(
            wiki_dir,
            _utc_timestamp(),
            "redact-capture",
            f"Redacted secret-looking values from {payload['path']}",
            [
                f"Labels: {', '.join(labels)}",
                f"Replacement count: {payload['replacement_count']}",
            ],
        )
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    _print_text(_core_render_redact_capture_text(payload))
    return 0


def delete_capture(
    target: Path,
    capture: str | None,
    confirm: bool = False,
    delete_all: bool = False,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    if delete_all:
        records = _core_capture_records(root, limit=500)
        if not records:
            _print_text("No pending captures.")
            return 0
        if not confirm:
            _print_text(
                f"Would delete {len(records)} pending capture(s) from {root}, "
                "recording their dismissals so the same proposals never return. "
                "Re-run with --confirm."
            )
            return 0
        deleted = []
        for record in records:
            try:
                _core_delete_capture_file(root, str(record.get("path")), confirm=True)
                deleted.append(str(record.get("path")))
            except ValueError:
                continue
        if json_output:
            print(json.dumps({"deleted": deleted, "count": len(deleted)}, indent=2))
        else:
            _print_text(f"Deleted {len(deleted)} capture(s); dismissals recorded.")
        return 0
    if not capture:
        print("delete-capture needs a capture filename, or --all --confirm", file=sys.stderr)
        return 1
    try:
        payload = _core_delete_capture_file(root, capture, confirm=confirm)
    except ValueError:
        print(f"Capture not found under {root}: {capture}", file=sys.stderr)
        return 1

    if not confirm:
        if json_output:
            print(json.dumps(payload, indent=2))
        else:
            _, text = _core_render_delete_capture_text(payload, target=target)
            _print_text(text)
        return 1

    _append_log(
        wiki_dir,
        _utc_timestamp(),
        "delete-capture",
        f"Deleted raw capture {payload['path']}",
        ["Deleted file only; capture contents were not logged."],
    )
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    code, text = _core_render_delete_capture_text(payload, target=target)
    _print_text(text)
    return code


def dedup_captures(
    target: Path,
    confirm: bool = False,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    accepted = {
        _core_proposal_fingerprint(str(record.get("tldr") or record.get("snippet") or ""))
        for record in _memory_records(wiki_dir)
    }
    payload = _core_dedup_pending_captures(root, accepted_fingerprints=accepted, apply=confirm)
    if confirm and payload["removed"]:
        _append_log(
            wiki_dir,
            _utc_timestamp(),
            "dedup-captures",
            f"Removed {len(payload['removed'])} redundant capture(s) from the review inbox",
            [f"Removed: {path}" for path in payload["removed"][:20]],
        )
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    removable = payload["removable"] if isinstance(payload["removable"], list) else []
    kept_count = payload["kept_count"]
    lines = ["Capture inbox dedup"]
    if not removable:
        lines.append(f"Nothing redundant: {kept_count} capture(s), each offers something new.")
        _print_text("\n".join(lines))
        return 0
    verb = "Removed" if confirm else "Would remove"
    lines.append(f"{verb} {len(removable)} capture(s); keeping {kept_count} with fresh proposals.")
    for item in removable:
        if isinstance(item, dict):
            reason = "no proposals" if item.get("reason") == "no_proposals" else "everything already covered"
            lines.append(f"  - {item.get('path')} ({reason})")
    if not confirm:
        lines.extend(["", "Apply:", f"  {_shell_words_for_target('dedup-captures', target, '--confirm')}"])
    _print_text("\n".join(lines))
    return 0


def _cli_invocation(python: str, root: Path | None = None) -> list[str]:
    """How another Python runs this CLI: the script in a checkout or Homebrew, the module in a pip install.

    pip installs this file as the `link_cli` module, with no link.py beside
    it, so `python ROOT/link.py` failed there ("can't open file") and lnk
    setup skipped the recall model with a Python error on screen.
    """
    script = (root or ROOT) / "link.py"
    return [python, str(script)] if script.is_file() else [python, "-m", "link_cli"]


def _shell_words_for_target(command: str, target: Path, *flags: str) -> str:
    return _core_display_command(["link", command, str(target), *flags])


def update_memory(
    target: Path,
    identifier: str,
    text: str,
    source: str = "manual",
    allow_conflict: bool = False,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    if not text or not text.strip():
        print("Memory update text is required", file=sys.stderr)
        return 1
    try:
        result = _update_memory_page(
            target,
            identifier,
            text,
            source=source,
            allow_conflict=allow_conflict,
            project=project or _default_project(target),
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not update memory: {exc}", file=sys.stderr)
        return 1

    return _emit_json_or_text(
        result,
        json_output,
        lambda payload: _core_render_update_memory_text(payload, target=target),
    )


def enforce_memory(
    target: Path,
    identifier: str,
    rules: list[str] | None = None,
    clear: bool = False,
    suggest: bool = False,
    json_output: bool = False,
) -> int:
    """Set, clear or suggest the rules a memory enforces on tool calls."""
    wiki_dir, records = _memory_runtime(target)
    if suggest:
        page_path, record, error = _core_resolve_memory_page(wiki_dir, identifier, records=records)
        if error or record is None:
            print(f"Could not suggest rules: {error}", file=sys.stderr)
            return 1
        from link_core.enforce_rules import suggest_enforce_rules

        suggestions = suggest_enforce_rules(f"{record.get('title')}\n{record.get('tldr')}")
        payload = {"name": record["name"], "title": record["title"], "suggestions": suggestions,
                   "enforce": list(record.get("enforce") or [])}
        if json_output:
            print(json.dumps(payload, indent=2))
            return 0
        if not suggestions:
            current = [str(rule) for rule in record.get("enforce") or []]
            if current:
                print(f"{record['name']} already enforces: " + "; ".join(current))
            else:
                print(
                    f"No rule to suggest for {record['name']}: it names no command or file in backticks "
                    "after a \"never\", and none of the actions Link knows by name (force push, hard reset, "
                    "rm -rf, skipping commit hooks).\nWrite one yourself: "
                    + _display_command(["lnk", "enforce", str(record["name"]), str(target), "--rule",
                                        "ask command: <command> *"])
                )
            return 0
        print(f"Rules Link can enforce for {record['name']}:")
        for rule in suggestions:
            print("  " + _display_command(["lnk", "enforce", str(record["name"]), str(_resolve_link_root(target)),
                                            "--rule", rule]))
        return 0
    if not clear and not rules:
        print("Give at least one --rule, or --clear, or --suggest.", file=sys.stderr)
        return 1
    try:
        result = _core_set_memory_enforce(
            wiki_dir, identifier, [] if clear else list(rules or []),
            timestamp=_utc_timestamp(), records=records, log_writer=_log_writer_for(wiki_dir),
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not set rules: {exc}", file=sys.stderr)
        return 1
    if json_output:
        print(json.dumps(result, indent=2))
        return 0
    if not result["enforce"]:
        print(f"{result['name']}: no rules." if not result["updated"] else f"{result['name']}: rules cleared.")
        return 0
    print(f"{result['name']}:")
    for rule in result["enforce"]:
        print(f"  {rule}")
    if result["review_status"] == "pending":
        print("These rules act after you review the memory: "
              + _display_command(["lnk", "review-memory", str(result["name"]), str(_resolve_link_root(target))]))
    print("Install the tool hook once so agents are checked: "
          + _display_command(["lnk", "connect", "claude-code", str(_resolve_link_root(target)), "--hooks", "--write"]))
    return 0


def set_memory_visibility(
    target: Path,
    identifier: str,
    visibility: str,
    json_output: bool = False,
) -> int:
    try:
        result = _set_memory_visibility(target, identifier, visibility)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not set memory visibility: {exc}", file=sys.stderr)
        return 1

    return _emit_json_or_text(
        result,
        json_output,
        lambda payload: _core_render_set_memory_visibility_text(payload, target=target),
    )


def recall(
    target: Path,
    query: str,
    limit: int = 10,
    json_output: bool = False,
    include_archived: bool = False,
    project: str | None = None,
    as_of: str | None = None,
    memory_type: str | None = None,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    project_name = project or _default_project(target)
    # Temporal recall in plain language: "what did we decide last quarter"
    # resolves to the exact as-of date and the topic is ranked without the
    # date words. An explicit --as-of always wins.
    search_query = query
    temporal = None if as_of else _core_parse_time_expression(query)
    if temporal and temporal.get("as_of"):
        as_of = str(temporal["as_of"])
        search_query = str(temporal["residual_query"]) or query
    try:
        results = _recall_memories(
            wiki_dir,
            search_query,
            limit=limit,
            include_archived=include_archived,
            project=project_name,
            as_of=as_of,
            memory_type=memory_type,
        )
    except ValueError as exc:
        print(f"Could not recall: {exc}", file=sys.stderr)
        return 1

    _core_record_retrieval(
        _resolve_link_root(target), "recall",
        [str(item.get("name") or "") for item in results], project=project_name or "",
        surface="cli", tokens=_core_estimated_tokens(results) if results else 0,
    )

    if json_output:
        print(json.dumps({
            "query": query,
            "count": len(results),
            "include_archived": include_archived,
            "project": project_name,
            "as_of": as_of or "",
            "temporal": temporal or {},
            "abstention": _core_recall_abstention(results),
            "memories": results,
        }, indent=2))
        return 0

    if temporal and temporal.get("as_of"):
        _print_text(
            f"Temporal recall: \"{temporal['phrase']}\" -> as of {as_of} "
            f"(what was active then, not what is true now)\n"
        )
    elif temporal and temporal.get("unresolved_event"):
        _print_text(
            f"Note: \"{temporal['unresolved_event']}\" names an event, not a date — "
            f"searching by topic. Use --as-of YYYY-MM-DD to pin the moment.\n"
        )

    miss_hint = ""
    all_records = _memory_records(wiki_dir) if not results else []
    if not results:
        # A teammate's memory nobody here has reviewed is kept out of recall on
        # purpose. Saying "no match" for one would send the user looking for
        # different words when the answer is sitting in their inbox.
        words = {word for word in re.findall(r"[a-z0-9]+", search_query.lower()) if len(word) > 2}
        waiting = [
            record for record in all_records
            if _core_memory_quarantined(record)
            and words & set(re.findall(r"[a-z0-9]+", f"{record.get('title') or ''} {record.get('tldr') or ''}".lower()))
        ]
        if waiting:
            noun = "memory from your team matches but is" if len(waiting) == 1 else "memories from your team match but are"
            miss_hint = (
                f"{len(waiting)} {noun} waiting for your review, so recall leaves "
                f"{'it' if len(waiting) == 1 else 'them'} out: "
                + _display_command(["lnk", "memory-inbox", str(target)])
            )
    if not results and not miss_hint and as_of:
        miss_hint = (f"Nothing matching was active on {as_of}. "
                     "Leave out the date to search what is active now.")
    code, text = _core_render_recall_text(
        query=query,
        results=results,
        include_archived=include_archived,
        project=project_name,
        target=target,
        store_count=len(all_records) if not results else -1,
        miss_hint=miss_hint,
    )
    _print_text(text)
    return code


def archive_memory(target: Path, identifier: str, reason: str | None = None, json_output: bool = False) -> int:
    try:
        result = _set_memory_status(target, identifier, "archived", reason=reason)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not archive memory: {exc}", file=sys.stderr)
        return 1

    return _emit_json_or_text(
        result,
        json_output,
        lambda payload: _core_render_memory_status_text(payload, action="archive", target=target),
    )


def restore_memory(target: Path, identifier: str, json_output: bool = False) -> int:
    try:
        result = _set_memory_status(target, identifier, "active")
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not restore memory: {exc}", file=sys.stderr)
        return 1

    return _emit_json_or_text(
        result,
        json_output,
        lambda payload: _core_render_memory_status_text(payload, action="restore", target=target),
    )


def forget_memory(target: Path, identifier: str, confirm: bool = False, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)

    def rebuild_memory_backlinks() -> bool:
        backlinks = _build_backlinks(wiki_dir)
        _core_atomic_write_json(wiki_dir / "_backlinks.json", backlinks)
        return True

    result = _core_forget_memory_page(
        wiki_dir,
        identifier,
        confirm=confirm,
        records=_memory_records(wiki_dir),
        timestamp=_utc_timestamp(),
        log_writer=lambda ts, operation, description, lines: _append_log(
            wiki_dir,
            ts,
            operation,
            description,
            lines,
        ),
        rebuild_backlinks=rebuild_memory_backlinks,
    )
    if json_output:
        print(json.dumps(result, indent=2))
        return 0 if result.get("forgotten") else 1

    code, text = _core_render_forget_memory_text(result, identifier=identifier, target=target)
    if not result.get("found"):
        print(text, file=sys.stderr)
    else:
        _print_text(text)
    return code


def memory_inbox(
    target: Path,
    limit: int = 20,
    include_archived: bool = False,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    inbox = _memory_inbox(wiki_dir, limit=limit, include_archived=include_archived, project=project)

    return _emit_json_or_text(
        inbox,
        json_output,
        lambda payload: _core_render_memory_inbox_text(
            payload,
            target=target,
            include_archived=include_archived,
        ),
    )


def memory_log(target: Path, limit: int = 50, include_captures: bool = True, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    payload = _core_memory_log_payload(wiki_dir, limit=limit, include_captures=include_captures)
    return _emit_json_or_text(
        payload,
        json_output,
        lambda data: _core_render_memory_log_text(data, target=target),
    )


def memory_wins(target: Path, limit: int = 6, project: str | None = None, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    payload = _core_memory_wins_payload(
        wiki_dir, limit=limit, project=project,
        usage=_core_usage_summary(
            _resolve_link_root(target), days=30,
            records=[r for r in _memory_records(wiki_dir) if str(r.get("status") or "active") == "active"],
        ),
    )
    return _emit_json_or_text(
        payload,
        json_output,
        lambda data: _core_render_memory_wins_text(data, target=target),
    )


def review_memory(
    target: Path,
    identifier: str | None,
    note: str | None = None,
    review_all: bool = False,
    confirm: bool = False,
    json_output: bool = False,
) -> int:
    if review_all:
        return _review_all_pending(target, note=note, confirm=confirm, json_output=json_output)
    if not identifier:
        print("Memory identifier is required (or pass --all).", file=sys.stderr)
        return 1
    try:
        result = _mark_memory_reviewed(target, identifier, note=note)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not review memory: {exc}", file=sys.stderr)
        return 1

    return _emit_json_or_text(result, json_output, _core_render_review_memory_text)


def _review_all_pending(
    target: Path, note: str | None, confirm: bool, json_output: bool,
) -> int:
    """Bulk review: the human confirms the whole pending/due list at once.

    Still deliberate — the dry run lists exactly which memories will be
    marked reviewed, and nothing happens without --confirm.
    """
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    due: list[dict[str, object]] = []
    for record in _memory_records(wiki_dir):
        if str(record.get("status") or "active") != "active":
            continue
        codes = {issue["code"] for issue in _core_memory_review_issues(record)}
        if codes & {"pending_review", "review_due"}:
            due.append(record)
    if not due:
        payload: dict[str, object] = {"reviewed": [], "count": 0, "confirmed": confirm}
        if json_output:
            print(json.dumps(payload, indent=2))
        else:
            _print_text("Nothing pending: every active memory is reviewed and inside its trust window.")
        return 0
    if not confirm:
        lines = [f"{len(due)} memories would be marked reviewed:"]
        lines.extend(f"  - {record.get('title')} ({record.get('memory_type')})" for record in due)
        lines.extend(["", "Only proceed if the human confirmed each one is still accurate.",
                      f"Apply: {_shell_words_for_target('review-memory', target, '--all', '--confirm')}"])
        if json_output:
            print(json.dumps({"reviewed": [], "count": len(due), "confirmed": False,
                              "pending": [str(r.get("name")) for r in due]}, indent=2))
        else:
            _print_text("\n".join(lines))
        return 1
    reviewed: list[str] = []
    for record in due:
        try:
            _mark_memory_reviewed(target, str(record.get("name")), note=note)
            reviewed.append(str(record.get("name")))
        except (FileNotFoundError, ValueError) as exc:
            print(f"Could not review {record.get('name')}: {exc}", file=sys.stderr)
    if json_output:
        print(json.dumps({"reviewed": reviewed, "count": len(reviewed), "confirmed": True}, indent=2))
    else:
        _print_text(f"Marked {len(reviewed)} memories reviewed; trust windows re-armed.")
    return 0


def explain_memory(target: Path, identifier: str, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        explanation = _memory_explanation(wiki_dir, identifier)
    except ValueError as exc:
        print(f"Could not explain memory: {exc}", file=sys.stderr)
        return 1
    provenance = explanation.get("provenance")
    if isinstance(provenance, dict) and provenance.get("commit"):
        # Read from the checkout you are in; another repository cannot say.
        provenance["commits_since"] = _core_commits_since(provenance["commit"], _core_detect_repo_root())

    if json_output:
        print(json.dumps(explanation, indent=2))
        return 0

    code, text = _core_render_explain_memory_text(explanation)
    _print_text(text)
    return code


def query(
    target: Path,
    query_text: str,
    budget: str = "medium",
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    query_text = _clean_text_input(query_text, max_len=500)
    project_name = project or _default_project(target)
    payload = _query_link(wiki_dir, query_text, budget=budget, project=project_name)
    # AGENTS.md sends CLI-only agents here; unrecorded, their sessions had no receipt.
    _core_record_query_packet(_resolve_link_root(target), payload, project=project_name or "", surface="cli")
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    code, text = _core_render_query_text(payload, query_text=query_text, command_target=str(target))
    _print_text(text)
    return code


def graph_summary(
    target: Path,
    topic: str = "",
    limit: int = 40,
    depth: int = 1,
    max_edges: int = 120,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    topic = _clean_text_input(topic, max_len=500)
    cache = _core_build_wiki_cache(wiki_dir)
    payload = _core_graph_summary(
        cache,
        topic=topic,
        limit=limit,
        depth=depth,
        max_edges=max_edges,
    )
    _core_close_wiki_cache(cache)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    code, text = _core_render_graph_summary_text(payload, topic=topic)
    _print_text(text)
    return code


def benchmark(
    target: Path,
    query_text: str = "agent memory",
    budget: str = "small",
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    query_text = _clean_text_input(query_text, max_len=500)
    project_name = project or _default_project(target)
    payload = _core_build_benchmark_payload(
        target,
        wiki_dir,
        query_text=query_text,
        budget=budget,
        project=project_name,
        review_command="review-memory",
    )
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    _print_text(_core_render_benchmark_text(payload))
    return 0


def brief(
    target: Path,
    query: str = "",
    limit: int = 6,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    query = _clean_text_input(query, max_len=500)
    project_name = project or _default_project(target)
    payload = _memory_brief(wiki_dir, query=query, limit=limit, project=project_name)
    payload = _core_add_capture_review_to_brief(
        payload,
        _capture_review_summary(target, project=project_name),
    )
    relevant_obj = payload.get("relevant_memories")
    _core_record_retrieval(
        _resolve_link_root(target), "brief",
        [str(item.get("name") or "") for item in (relevant_obj if isinstance(relevant_obj, list) else [])
         if isinstance(item, dict)],
        project=project_name or "", surface="cli",
    )

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    code, text = _core_render_brief_text(payload, query=query, project=project_name)
    _print_text(text)
    return code


def start(
    target: Path,
    task: str = "",
    limit: int = 6,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    task = _clean_text_input(task, max_len=500)
    project_name = project or _default_project(target)
    status_payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=True)
    brief_payload = _memory_brief(wiki_dir, query=task, limit=limit, project=project_name)
    brief_payload = _core_add_capture_review_to_brief(
        brief_payload,
        _capture_review_summary(target, project=project_name),
        command_target=_resolve_link_root(target),
    )
    query_text = task or "your current task"
    relevant_obj = brief_payload.get("relevant_memories")
    relevant_list: list[object] = relevant_obj if isinstance(relevant_obj, list) else []
    # The push path: memory reached the agent without it deciding anything.
    # Recording it is what turns "your agents have memory" into a number.
    _core_record_retrieval(
        _resolve_link_root(target), "brief",
        [str(item.get("name") or "") for item in relevant_list if isinstance(item, dict)],
        project=project_name or "", surface="cli",
    )
    relevant_count = int(brief_payload.get("relevant_count") or len(relevant_list))
    project_seed_recommended = bool(status_payload.get("ready")) and not relevant_count and not int(
        status_payload.get("content_page_count") or 0
    )
    seed_command = _display_command(["link", "seed", ".", str(target)])
    context_preview: dict[str, object] | None = None
    if task and int(status_payload.get("content_page_count") or 0):
        preview_payload = _query_link(wiki_dir, task, budget="micro", project=project_name)
        if preview_payload.get("found"):
            context_preview = {
                "query": preview_payload.get("query", task),
                "budget": preview_payload.get("budget", "micro"),
                "recall_capsule": preview_payload.get("recall_capsule", {}),
                "follow_up": preview_payload.get("follow_up", []),
            }
    payload = {
        "target": str(target),
        "wiki": str(wiki_dir),
        "task": task,
        "project": project_name,
        "status": status_payload,
        "brief": brief_payload,
        "context_preview": context_preview or {},
        "commands": {
            "health": _display_command(["link", "health", str(target)]),
            "query": _display_command(["link", "query", query_text, str(target), "--budget", "micro"]),
            "brief": _display_command(["link", "brief", query_text, str(target)]),
            "remember": _display_command(["link", "remember", "<approved memory>", str(target)]),
            "review": _display_command(["link", "memory-inbox", str(target)]),
            "seed_project": seed_command,
        },
        "project_seed": {
            "recommended": project_seed_recommended,
            "reason": (
                "No source-backed project context or relevant memory found in this startup packet."
                if project_seed_recommended
                else ""
            ),
            "command": seed_command,
            "safety": (
                "Run from the project repo. Link reads allowlisted project docs/rules, "
                "secret-scans them, and writes source-backed wiki context without creating durable memory."
            ),
        },
        "agent_loop": [
            "Use this brief before asking the user to repeat durable context.",
            "Use query for task-specific context when this brief is not enough.",
            "Save memory only after explicit user approval.",
        ],
    }
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if status_payload["ready"] else 1

    _, brief_text = _core_render_brief_text(brief_payload, query=task, project=project_name)
    text_payload = {**payload, "brief_text": brief_text}
    code, text = _core_render_start_text(text_payload)
    _print_text(text)
    return code


def _read_hook_stdin() -> dict[str, object]:
    """Read the agent hook event JSON from stdin, if one was piped in."""
    return _core_read_hook_event(sys.stdin)


def semantic(
    target: Path, setup: bool = False, rebuild: bool = False, json_output: bool = False, nli: bool = False,
) -> int:
    """Show, set up, or rebuild the optional local semantic recall layer."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    records = _memory_records(wiki_dir)
    # The index embeds every memory (archived included — they stay inert in
    # default recall but let --include-archived benefit from semantic
    # matching), so the "Indexed X of Y" denominator must be the total,
    # not the active count: 16-of-6 was nonsense.
    total_count = len(records)
    action_error = ""
    action_result = ""
    if setup or rebuild:
        if setup and not json_output:
            _print_text(
                "Setting up semantic recall: this may download the local embedding model once. "
                "Recall itself never uses the network."
            )
        embedder = _core_load_semantic_embedder(allow_download=setup)
        if embedder is None and setup and _core_python_is_externally_managed():
            # PEP 668 (e.g. the Homebrew runtime python): a direct pip install
            # here would be refused, so provision Link's managed venv and run
            # the setup under it — same venv the MCP server uses.
            if not json_output:
                _print_text(
                    f"{sys.executable} cannot host the semantic extras (externally managed). "
                    "Provisioning ~/.link-mcp-venv with them instead..."
                )
            outcome = _core_provision_link_extras(sys.executable, LINK_VERSION)
            for note in outcome.get("notes", []):
                if not json_output:
                    _print_text(f"  {note}")
            if outcome.get("ready"):
                rerun = [*_cli_invocation(str(outcome["python"])), "semantic", str(root), "--setup"]
                if nli:
                    rerun.append("--nli")
                if json_output:
                    rerun.append("--json")
                return subprocess.run(rerun, check=False, stdin=subprocess.DEVNULL).returncode
            action_error = (
                "Could not provision the semantic extras into ~/.link-mcp-venv. "
                "Create it by hand: python3 -m venv ~/.link-mcp-venv && "
                f'~/.link-mcp-venv/bin/python -m pip install "link-mcp[semantic,semantic-quality,rerank]=={LINK_VERSION}" '
                f"then rerun: ~/.link-mcp-venv/bin/python {ROOT / 'link.py'} semantic {root} --setup"
            )
        elif embedder is None:
            install_hint = f'{sys.executable} -m pip install "link-mcp[semantic]"'
            action_error = (
                f"Semantic provider unavailable for {sys.executable}. Install it first: {install_hint}"
                if setup
                else "Semantic model not available offline. Run: lnk semantic --setup"
            )
            mcp_python = _core_resolve_mcp_python(target, wiki_dir, None, default_python=sys.executable)
            if mcp_python != sys.executable:
                action_error += (
                    f"\nYour Link MCP Python is {mcp_python}. If you installed the extra there, "
                    f"set it up through the MCP runtime instead: "
                    f"{mcp_python} -m link_mcp --semantic-setup --wiki {wiki_dir}"
                )
        else:
            index = _core_refresh_semantic_index(root, records, embedder=embedder)
            items = index.get("items") if isinstance(index.get("items"), dict) else {}
            action_result = f"Indexed {len(items)} memories."
            if setup:
                # The rerank tier shares the fastembed dependency; setup is the
                # one sanctioned moment to fetch its model too. Never required:
                # a missing reranker just means retrieval-order results.
                reranker = _core_load_reranker(allow_download=True)
                if reranker is not None:
                    action_result += " Rerank tier ready: explicit recall now blends a local cross-encoder."
            if setup and _core_semantic_provider() == "fastembed":
                action_result += (
                    " Quality tier active: expect a ~5s model load per short-lived CLI command; "
                    "the MCP server loads it once and stays fast. Prefer instant CLI recall? "
                    "Set LINK_SEMANTIC_PROVIDER=model2vec (fast tier)."
                )
    if setup and nli:
        # The contradiction model is its own opt-in: flags at write time,
        # never on the recall path, and never downloaded without --nli.
        from link_core.nli import setup_nli

        nli_outcome = setup_nli()
        if nli_outcome.get("ready"):
            action_result = (action_result + " " if action_result else "") + (
                "Contradiction flags ready: new memories that may contradict a stored one are "
                "noted for review (never blocked)."
            )
        else:
            action_error = (action_error + " " if action_error else "") + (
                f"Contradiction model not set up: {nli_outcome.get('reason') or 'download failed'}."
            )
    payload = _core_build_semantic_status(
        root,
        memory_count=total_count,
        command_target=root,
        python_cmd=sys.executable,
        externally_managed=_core_python_is_externally_managed(),
    )
    from link_core.nli import nli_status

    payload["contradiction_flags"] = nli_status()
    if action_result:
        payload["action_result"] = action_result
    if action_error:
        payload["action_error"] = action_error
    if json_output:
        print(json.dumps(payload, indent=2))
        return 1 if action_error else 0
    code, text = _core_render_semantic_status_text(payload)
    if action_result:
        _print_text(action_result)
    if action_error:
        print(action_error, file=sys.stderr)
        code = 1
    _print_text(text)
    return code


def recipes(target: Path, project: str | None = None, limit: int = 50, json_output: bool = False) -> int:
    """List saved procedure memories with their triggers."""
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    project_name = project or _default_project(target)
    items = _core_list_recipes(_memory_records(wiki_dir), project=project_name, limit=limit)
    if json_output:
        print(json.dumps({"count": len(items), "project": project_name, "recipes": items}, indent=2))
        return 0
    code, text = _core_render_recipes_text(items, target=target)
    _print_text(text)
    return code


def consolidate(target: Path, limit: int = 50, project: str | None = None, json_output: bool = False) -> int:
    """Print a read-only consolidation plan for capture and review backlogs."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    captures_payload = _core_capture_inbox(
        root,
        limit=max(1, min(limit, 50)),
        project=project,
        commands_for=lambda rel_path: _core_cli_capture_commands(rel_path, root),
    )
    inbox_payload = _memory_inbox(wiki_dir, limit=max(1, min(limit, 50)), project=project)
    payload = _core_build_consolidation_plan(
        captures_payload=captures_payload,
        inbox_payload=inbox_payload,
        command_target=root,
        project=project,
        merge_candidates=_core_memory_merge_candidates(_memory_records(wiki_dir)),
    )
    return _emit_json_or_text(payload, json_output, _core_render_consolidate_text)


def _hook_project_dir(hook_event: dict[str, object]) -> str:
    """Return the project directory the hook fired in, across agent schemas."""
    return _core_hook_project_dir(hook_event)


def _emit_session_start(text: str, emit: str, *, instructions: bool = False) -> None:
    """The session-start brief in the envelope each agent reads (plain text for the rest)."""
    if emit == "cursor":
        print(json.dumps({"additional_context": text}))
    elif emit in {"gemini", "devin"}:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    elif emit == "copilot":
        print(json.dumps({"additionalContext": text}))
    elif emit == "antigravity":
        print(json.dumps({"injectSteps": [{"systemMessage": text}]}))
    elif emit == "opencode":
        # OpenCode gets Link's instructions here rather than in a file: a global
        # AGENTS.md of Link's would stop it reading ~/.claude/CLAUDE.md, the person's.
        # Link's plugin adds them only when no file it loaded already has them.
        print(json.dumps({"brief": text, "instructions": _core_instructions_template.strip() if instructions else ""}))
    else:
        print(text)


def _hook_session_start(
    target: Path, hook_event: dict[str, object], limit: int, project: str | None, emit: str
) -> int:
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        _emit_session_start(
            f"Link: wiki missing at {wiki_dir}; run {_display_command(['lnk', 'init', str(target)])} to restore it.",
            emit,
        )
        return 0
    project_name = project
    if not project_name:
        project_dir = _hook_project_dir(hook_event)
        if project_dir:
            project_name = _default_project(Path(project_dir))
    if not project_name:
        project_name = _default_project(target)
    status_payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=False)
    brief_payload = _memory_brief(
        wiki_dir, query="", limit=limit, project=project_name,
        context_path=_hook_project_dir(hook_event) or None,
    )
    brief_payload = _core_add_capture_review_to_brief(
        brief_payload,
        _capture_review_summary(target, project=project_name),
        command_target=_resolve_link_root(target),
    )
    relevant_count = int(brief_payload.get("relevant_count") or len(brief_payload.get("relevant_memories") or []))
    project_seed_recommended = bool(status_payload.get("ready")) and not relevant_count and not int(
        status_payload.get("content_page_count") or 0
    )
    # A waiting handoff outranks everything: it is the reason this session
    # exists. Pushed at the very top, never behind a tool call.
    handoff_block = _core_handoff_brief_block(
        _core_pending_handoffs(_resolve_link_root(target), project=project_name),
        clear_command=_display_command(["lnk", "handoffs", str(_resolve_link_root(target)), "--clear", "<file>"]),
    )
    _, brief_text = _core_render_brief_text(brief_payload, query="", project=project_name)
    captures_payload = brief_payload.get("captures") if isinstance(brief_payload.get("captures"), dict) else {}
    approvals = _pending_approvals(target, wiki_dir, captures_payload)
    _, text = _core_render_session_start_hook_text({
        "approvals": approvals,
        "target": str(target),
        "project": project_name,
        "status": status_payload,
        "brief_text": brief_text,
        "capture_count": int(captures_payload.get("count") or 0),
        "project_seed_recommended": project_seed_recommended,
        "backlog": brief_payload.get("backlog") or {},
    })
    if handoff_block:
        text = handoff_block + "\n\n" + text
    # Delivery tokens let session end check the brief actually arrived, and
    # the budget keeps it under the size some hosts silently drop.
    delivery_id = _core_new_delivery_id()
    text, cut = _core_wrap_for_delivery(text, delivery_id)
    _emit_session_start(text, emit, instructions=True)
    # The push path most sessions start from; it was never recorded, so the
    # receipt and "never retrieved" counts missed every hook-delivered brief.
    relevant_obj = brief_payload.get("relevant_memories")
    _core_record_retrieval(
        _resolve_link_root(target), "brief",
        [str(item.get("name") or "") for item in (relevant_obj if isinstance(relevant_obj, list) else [])
         if isinstance(item, dict)],
        project=project_name or "", surface="hook", tokens=max(1, (len(text) + 3) // 4),
        truncated=cut, session=str(hook_event.get("session_id") or hook_event.get("conversation_id") or ""),
        delivery=delivery_id,
    )
    return 0


# The user's own messages a session needs before it may propose memory,
# unless one of them states a standing rule outright.
MIN_SESSION_USER_TURNS = 3
_STANDING_RULE_RE = re.compile(
    r"\b(?:from now on|going forward|always|never|by default|as a rule|every time|"
    r"we decided|we agreed|i prefer|we prefer|remember that|don't ever|do not ever)\b",
    re.IGNORECASE,
)


def _session_end_hook_state_path(target: Path) -> Path:
    return _resolve_link_root(target) / ".link-cache" / "session-end-hook.hash"


def _session_notes_fingerprint(notes: str) -> str:
    normalized = " ".join(notes.split()).lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _hook_session_end(
    target: Path, hook_event: dict[str, object], limit: int, project: str | None,
    explain: bool = False,
) -> int:
    trail: list[str] = []

    def _trace(message: str) -> None:
        trail.append(message)
        if explain:
            print(f"[session-end] {message}")

    transcript_value = str(hook_event.get("transcript_path") or "").strip()
    if not transcript_value:
        _trace("no transcript_path in the hook event; nothing to capture.")
        return 0
    transcript_path = Path(transcript_value).expanduser()
    delivery = _verify_session_delivery(target, hook_event, transcript_path)
    if delivery:
        missed = sorted(key for key, state in delivery.items() if state != "delivered")
        _trace(
            f"Checked {len(delivery)} injection(s) against the transcript: "
            + ("all arrived." if not missed else f"{len(missed)} did not arrive whole (see lnk receipt).")
        )
    extraction_stats: dict[str, int] = {}
    notes = _core_extract_transcript_text(transcript_path, stats=extraction_stats)
    _trace(
        f"Read the session: kept {extraction_stats.get('kept_messages', 0)} messages, "
        f"dropped {extraction_stats.get('dropped_link_output', 0)} carrying Link's own injected output (echo guard, layer 1)"
        f" and {extraction_stats.get('dropped_harness_text', 0)} the harness wrote in your name"
        " (subagent reports, command output, compaction summaries)."
    )
    if len(notes.strip()) < 200:
        _trace("skipped: under 200 characters of conversation — nothing memory-worthy in a trivial session.")
        return 0
    # Memory proposals come from the user's own turns only. The assistant's
    # prose is help, not the user's preferences; mining it would attribute the
    # assistant's words to the user (found in dogfooding). The raw capture below
    # still keeps the full transcript for review context.
    # Mine from a head+tail window so an opening standing rule ("from now on…")
    # survives even in a long session, where a recency-only window would drop it.
    user_stats: dict[str, int] = {}
    user_notes = _core_extract_transcript_text(
        transcript_path, roles=("user",), max_chars=9000, keep_head=True, stats=user_stats,
    )
    _trace("Mined memory only from your own turns — the assistant's prose is never proposed as your preference.")
    # Evidence before proposing: a short exchange is where one-off
    # instructions dominate, so it proposes only when the user's own words
    # say they set a standing rule ("from now on", "we decided", "never").
    if (
        int(user_stats.get("kept_messages") or 0) < MIN_SESSION_USER_TURNS
        and not _STANDING_RULE_RE.search(user_notes)
    ):
        _trace(
            f"skipped: fewer than {MIN_SESSION_USER_TURNS} of your own messages and no standing rule "
            "stated — too little to propose from."
        )
        return 0
    untrusted = _core_transcript_untrusted_inputs(transcript_path)
    if untrusted:
        _trace(
            "This session read outside content (" + ", ".join(untrusted) + "); its proposals are marked so "
            "you can check each one came from you, not from a page or tool output."
        )
    # Skip duplicate firings for the same conversation content (e.g. /clear
    # immediately followed by exit, or repeated end events).
    state_path = _session_end_hook_state_path(target)
    fingerprint = _session_notes_fingerprint(notes)
    try:
        if state_path.exists() and state_path.read_text(encoding="utf-8").strip() == fingerprint:
            _trace("skipped: identical conversation content was already captured (duplicate end event).")
            return 0
    except OSError:
        pass
    project_name = project
    project_dir = _hook_project_dir(hook_event)
    if not project_name and project_dir:
        project_name = _default_project(Path(project_dir))
    # What the session's claims were true at; read now, while HEAD is still
    # the commit the session worked on.
    session_commit = _core_commit_pin(_core_detect_repo_root(Path(project_dir))) if project_dir else ""
    # Only store a capture when the user's turns produced memory-worthy
    # candidates; otherwise every session would add review-inbox noise.
    wiki_dir = _resolve_wiki_dir(target)
    root = _resolve_link_root(target)
    proposal_limit = max(1, min(limit, 10))
    preview = _propose_memories_from_text(
        wiki_dir,
        user_notes,
        source="agent-session-hook",
        limit=proposal_limit,
        project=project_name,
        command_target=root,
    )
    proposals = preview.get("proposals") if isinstance(preview.get("proposals"), list) else []
    _trace(f"extraction found {len(proposals)} memory proposal(s).")
    # Echo guard, second layer: a proposal that merely restates an existing
    # active memory — a strong duplicate, or a framing-diluted restatement
    # caught by containment — is Link hearing itself through the agent.
    # Automatic capture keeps only fresh or conflicting proposals; deliberate
    # refinements still flow through manual `lnk session-end`.
    records = _memory_records(wiki_dir)
    # A conversation is its transcript: the same chat continued across hours
    # keeps one identity, so its capture refreshes instead of stacking. Hashed
    # so capture files carry no machine-specific paths.
    conversation_id = hashlib.sha256(str(transcript_path).encode("utf-8")).hexdigest()[:16]
    dismissed = set(_core_load_dismissed_fingerprints(root))
    pending = _core_pending_proposal_fingerprints(root, exclude_conversation=conversation_id)
    fresh = []
    for proposal in proposals:
        if not isinstance(proposal, dict):
            continue
        title = str(proposal.get("title") or "")[:60]
        if proposal.get("duplicate_candidates"):
            _trace(f"dropped '{title}': strong duplicate of an existing memory.")
            continue
        if _core_is_existing_memory_echo(records, str(proposal.get("memory") or "")):
            _trace(f"dropped '{title}': restates an existing memory (echo guard, layer 2).")
            continue
        # Its own name: reusing `fingerprint` overwrote the session's, so the
        # duplicate-end-event check stored the last proposal's instead.
        proposal_fingerprint = _core_proposal_fingerprint(str(proposal.get("memory") or ""))
        if proposal_fingerprint in dismissed:
            _trace(f"dropped '{title}': you already dismissed this proposal.")
            continue
        if proposal_fingerprint in pending:
            _trace(f"dropped '{title}': already waiting for review in {pending[proposal_fingerprint]}.")
            continue
        injection_labels = _core_injected_instruction_warnings(str(proposal.get("memory") or ""))
        if injection_labels:
            # Kept, never censored — but the trail says what shape it has so
            # the reviewer knows to check whether they actually said it.
            _trace(
                f"flagged '{title}': {injection_labels[0]} — looks like an injected "
                "instruction; verify you actually said this before accepting."
            )
        fresh.append(proposal)
    if not fresh:
        _trace("no fresh proposals left; no capture stored.")
        return 0
    if _core_find_conversation_capture(root, conversation_id) is not None:
        _trace("Refreshed this conversation's existing capture in place — one conversation, one review item.")
    _trace(f"Stored a proposal-only capture with {len(fresh)} fresh proposal(s) for your review.")
    code = session_end(
        target,
        notes,
        title="Agent session notes" + (f" — {project_name}" if project_name else ""),
        limit=proposal_limit,
        project=project_name,
        proposal_text=user_notes,
        decision_trail=trail,
        conversation_id=conversation_id,
        exclude_fingerprints=dismissed | set(pending),
        untrusted_inputs=untrusted,
        commit=session_commit,
    )
    if code == 0:
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(fingerprint, encoding="utf-8")
        except OSError:
            pass
    return code



def _hook_prompt_check(target: Path, hook_event: dict[str, object], project: str | None) -> int:
    """Per-prompt guard: speak only when a saved constraint strongly
    overlaps the request. Silence is the normal, correct output."""
    prompt = str(hook_event.get("prompt") or hook_event.get("user_prompt") or "")
    if not prompt.strip():
        return 0
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return 0
    project_name = project or _default_project(target)
    reminder = _core_guard_reminder(
        _memory_records(wiki_dir), prompt, project=project_name,
    )
    if reminder is not None:
        root = _resolve_link_root(target)
        # Cooldown: the same constraint never repeats within a stretch of
        # work - one reminder is a guard, ten is a nag.
        if _core_recently_guarded(root, str(reminder.get("name") or "")):
            return 0
        _core_note_guarded(root, str(reminder.get("name") or ""))
        delivery_id = _core_new_delivery_id()
        _core_record_retrieval(
            root, "guard", [str(reminder.get("name") or "")],
            project=project_name or "", surface="hook",
            session=str(hook_event.get("session_id") or ""), delivery=delivery_id,
        )
        print(_core_wrap_for_delivery(_core_render_guard_text(reminder), delivery_id)[0])
        return 0
    # No constraint in play - but a stop/switch announcement is the moment
    # the handoff should suggest itself.
    if _core_switch_intent(prompt):
        print(_core_render_switch_nudge())
        return 0
    # A correction: the agent in the session can tell a standing rule from a
    # request for today, so remind it, once per stretch of work, that it can ask.
    if _core_sounds_like_correction(prompt):
        root = _resolve_link_root(target)
        key = f"suggest:{hook_event.get('session_id') or ''}"
        if not _core_recently_guarded(root, key):
            _core_note_guarded(root, key)
            print(_core_render_suggest_nudge(_display_command(["lnk", "suggest"]), shlex.quote(str(root))))
    return 0


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _pending_approvals(target: Path, wiki_dir: Path, captures: Mapping[str, object]) -> list[dict[str, object]]:
    """What is waiting for the person's OK, with the exact command for each.

    Proposals from session captures (newest first) and enforce rules that do
    nothing until their memory is reviewed. The agent shows them at a pause
    and runs a command only when the person says yes in chat.
    """
    root = _resolve_link_root(target)
    approvals: list[dict[str, object]] = []
    records = _memory_records(wiki_dir)
    items = captures.get("items") if isinstance(captures.get("items"), list) else []
    for capture in items or []:
        if not isinstance(capture, dict):
            continue
        for index, proposal in enumerate(capture.get("proposals") or [], start=1):
            if not isinstance(proposal, dict) or len(approvals) >= 3:
                continue
            # Already accepted (or already remembered another way): not waiting.
            if _core_is_existing_memory_echo(records, str(proposal.get("memory") or "")):
                continue
            approvals.append({
                "kind": "proposal",
                "text": _clip(str(proposal.get("memory") or proposal.get("title") or ""), 200),
                "untrusted": list(capture.get("untrusted_inputs") or []),
                "quote": _clip(str(proposal.get("quote") or ""), 200),
                "quote_found": bool(proposal.get("quote_found")),
                "command": _display_command(
                    ["lnk", "accept-capture", str(capture.get("path")), str(root), "--index", str(index)]
                ),
            })
    for record in records:
        if len(approvals) >= 5:
            break
        rules = record.get("enforce") or []
        if rules and str(record.get("review_status") or "") != "reviewed" and _core_is_active_memory(record):
            approvals.append({
                "kind": "rule",
                "text": f"{record.get('title')}: " + "; ".join(str(rule) for rule in rules),
                "untrusted": [],
                "command": _display_command(["lnk", "review-memory", str(record.get("name")), str(root)]),
            })
    return approvals


def _hook_project(target: Path, hook_event: dict[str, object], project: str | None) -> str:
    return _core_hook_project(hook_event, project)


def _hook_pre_tool(target: Path, hook_event: dict[str, object], project: str | None, emit: str) -> int:
    """Reviewed rules ask before (or block) the tool calls they name."""
    return _core_emit_reply(_core_pre_tool_reply(target, hook_event, project=project, emit=emit))


def _hook_post_tool(target: Path, hook_event: dict[str, object], project: str | None) -> int:
    """After a file is read or edited, the reviewed memories anchored to it."""
    output = _core_post_tool_output(target, hook_event, project=project)
    if output:
        print(output)
    return 0


def _verify_session_delivery(target: Path, hook_event: dict[str, object], transcript_path: Path) -> dict[str, str]:
    """Did this session's hook injections reach the agent? Checked in its transcript."""
    session = str(hook_event.get("session_id") or hook_event.get("conversation_id") or "")
    if not session:
        return {}
    root = _resolve_link_root(target)
    tokens = [
        str(event.get("delivery")) for event in _core_load_usage(root)
        if str(event.get("session") or "") == session and event.get("delivery")
    ]
    if not tokens:
        return {}
    try:
        transcript = transcript_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    results = _core_verify_deliveries(transcript, tokens)
    if all(state == "missing" for state in results.values()) and '"hookEvent"' not in transcript:
        # This agent's transcript does not record hook output at all, so
        # absence proves nothing: say so instead of reporting a loss.
        results = {token: "unverified" for token in results}
    _core_record_delivery(root, session, results)
    return results


def run_agent_hook(
    target: Path, event: str, limit: int = 5, project: str | None = None, emit: str = "text",
    explain: bool = False,
) -> int:
    """Run an installed agent session hook; never fail the agent session."""
    from link_core.tool_hooks import use_utf8_streams

    target = target.expanduser().resolve()
    use_utf8_streams()
    hook_event = _read_hook_stdin()
    try:
        if event in {"session-start", "session-end", "prompt-check", "post-tool"}:
            # A folder the person marked untrusted gets no memory and gives
            # none. pre-tool is left alone: rules are protection, not context.
            marked = _core_untrusted_parent(_resolve_link_root(target), _hook_project_dir(hook_event))
            if marked:
                if event == "session-start":
                    _emit_session_start(_core_untrusted_notice(marked), emit)
                elif event == "session-end" and explain:
                    print(f"[session-end] skipped: {marked} is marked untrusted, so nothing is captured from it.")
                return 0
        if event == "session-start":
            return _hook_session_start(target, hook_event, limit, project, emit)
        if event == "session-end":
            return _hook_session_end(target, hook_event, limit, project, explain=explain)
        if event == "prompt-check":
            return _hook_prompt_check(target, hook_event, project)
        if event == "pre-tool":
            return _hook_pre_tool(target, hook_event, project, emit)
        if event == "post-tool":
            return _hook_post_tool(target, hook_event, project)
        print(f"Unknown hook event: {event}", file=sys.stderr)
    except Exception as exc:
        print(f"Link {event} hook failed: {exc}", file=sys.stderr)
        if event == "pre-tool":
            # Cursor blocks a permission hook that prints nothing; answer
            # "allow" the way each agent reads it, as the fast path does.
            allow = _core_render_reply(None, emit, hook_event).stdout
            if allow:
                print(allow)
    return 0


def profile(target: Path, limit: int = 10, project: str | None = None, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    project_name = project or _default_project(target)
    profile_data = _memory_profile(wiki_dir, limit=limit, project=project_name)

    if json_output:
        print(json.dumps(profile_data, indent=2))
        return 0

    code, text = _core_render_profile_text(profile_data, target=target, project=project_name)
    _print_text(text)
    return code


def _memory_audit_payload(target: Path, wiki_dir: Path, limit: int = 10, project: str | None = None) -> dict[str, object]:
    project_name = project or _default_project(target)
    profile_data = _memory_profile(wiki_dir, limit=limit, project=project_name)
    inbox = _memory_inbox(wiki_dir, limit=limit, include_archived=True, project=project_name)
    captures = _capture_review_summary(target, project=project_name, limit=min(limit, 10))
    payload = _core_memory_audit_report(profile_data, inbox, captures, [], project=project_name)
    payload["next_actions"] = _core_memory_audit_next_actions(
        mode="cli",
        inbox=inbox,
        captures=captures,
        risk_factors=payload["risk_factors"],
        project=str(payload["project"]),
        root=_resolve_link_root(target),
    )
    return payload


def memory_audit(target: Path, limit: int = 10, project: str | None = None, json_output: bool = False) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    payload = _memory_audit_payload(target, wiki_dir, limit=limit, project=project)

    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    code, text = _core_render_memory_audit_text(payload, target=target)
    _print_text(text)
    return code


def _display_command(parts: list[str]) -> str:
    return _core_display_command(parts)


def _lnk_on_path_runs_this_runtime() -> bool:
    """True when a `lnk` on PATH is a shim for this very runtime.

    Homebrew installs the runtime under .../Cellar/link/<ver>/libexec and a
    `lnk` shim in bin — users should see `lnk` in every generated command,
    never the interpreter + Cellar path leaking into the product's own
    suggested next steps.
    """
    if "/Cellar/link/" in str(ROOT):
        return True
    lnk = shutil.which("lnk")
    if not lnk:
        return False
    try:
        shim = Path(lnk).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if str(ROOT / "link.py") in shim:
        return True
    # pip's console script imports link_cli and sits in the same bin
    # directory as the interpreter running us (a venv or --user install).
    first_line = shim.splitlines()[0] if shim else ""
    return "link_cli" in shim and (
        first_line.lstrip("#!").strip() == sys.executable
        or Path(lnk).parent.resolve() == Path(sys.executable).parent.resolve()
    )


def _cli_program_name() -> str:
    """"lnk" when that is how the user runs Link, else "link.py".

    Every help screen used to say `usage: link.py`, which is not a command
    that exists on a Homebrew or pip install.
    """
    if Path(sys.argv[0]).name in {"lnk", "lnk.exe"} or _lnk_on_path_runs_this_runtime():
        return "lnk"
    return "link.py"


def _configure_link_command_display() -> None:
    if os.environ.get("LINK_CLI_COMMAND"):
        _core_set_link_command_override(None)
    elif _lnk_on_path_runs_this_runtime():
        _core_set_link_command_override(None)
    else:
        # The file actually running: link.py in a checkout, link_cli.py in a
        # pip install (which ships no link.py, so naming it gave dead hints).
        _core_set_link_command_override([sys.executable, str(Path(__file__).resolve())])


def verify_mcp(
    target: Path,
    json_output: bool = False,
    python_cmd: str | None = None,
    import_check: Callable[[str], dict[str, object]] = _core_check_link_mcp_import,
    agent: str | None = None,
) -> int:
    agent_note: str | None = None
    if agent:
        # Verify what the agent is actually configured to run, not a guess.
        if str(target) == ".":
            target = _default_workspace()
        server = _core_read_agent_link_server(agent)
        if not server.get("configured"):
            message = (
                f"{server.get('display_name')} has no Link MCP server configured "
                f"({server.get('config_path')}).\n"
                "Write one with: "
                + _display_command(["lnk", "connect", str(server.get("agent")), str(target), "--write"])
            )
            if json_output:
                print(json.dumps({"ready": False, "agent": server}, indent=2))
            else:
                _print_text(message)
            return 1
        python_cmd = str(server.get("python"))
        configured_wiki = server.get("wiki")
        if configured_wiki:
            wiki_path = Path(str(configured_wiki)).expanduser()
            target = wiki_path.parent if wiki_path.name == "wiki" else wiki_path
        agent_note = (
            f"Verifying the Link server {server.get('display_name')} is configured to run "
            f"({server.get('config_path')})."
        )
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    status = _core_build_mcp_verify_status(
        target=target,
        wiki_dir=wiki_dir,
        init_command=[sys.executable, str(Path(__file__).resolve()), "init", str(target)],
        expected_version=LINK_VERSION,
        python_cmd=python_cmd,
        default_python=sys.executable,
        import_check=import_check,
    )

    if json_output:
        print(json.dumps(status, indent=2))
        return 0 if status["ready"] else 1

    code, text = _core_render_mcp_verify_text(status)
    if agent_note:
        _print_text(agent_note + "\n")
    _print_text(text)
    return code


def disconnect_agent(
    agent: str,
    *,
    write: bool = False,
    config_path: str | None = None,
    hooks_settings: str | None = None,
    hooks: bool = True,
    json_output: bool = False,
) -> int:
    """Remove Link from one agent: its MCP entry and its session hooks."""
    from link_core.mcp_connect import build_disconnect_payload

    try:
        payload = build_disconnect_payload(agent, config_path=config_path, hooks_settings=hooks_settings,
                                           hooks=hooks, write=write)
    except (ValueError, OSError) as exc:
        print(f"Disconnect failed: {exc}", file=sys.stderr)
        return 1
    if write and hooks and not config_path:
        # `lnk setup` leaves this agent alone until `lnk connect` brings it back.
        _core_mark_disconnected(_resolve_link_root(_default_workspace()), str(payload["agent"]), True)
    code = 0 if payload.get("ok", True) else 1
    if json_output:
        print(json.dumps(payload, indent=2))
        return code
    mcp = payload["mcp"] if isinstance(payload["mcp"], dict) else {}
    hooks = payload["hooks"] if isinstance(payload["hooks"], dict) else {}
    verb = "Removed" if write else "Would remove"
    lines = [f"Link in {payload['display_name']}:"]
    if mcp.get("error"):
        lines.append(f"  Not touched: {mcp['error']}")
    elif mcp.get("found"):
        lines.append(f"  {verb} the MCP server entry from {mcp.get('path')}")
    else:
        lines.append(f"  No Link MCP entry in {mcp.get('path')}")
    found_hooks = hooks.get("found") if isinstance(hooks.get("found"), list) else []
    if found_hooks:
        lines.append(f"  {verb} session hooks ({', '.join(str(e) for e in found_hooks)}) from {hooks.get('path')}")
    elif hooks.get("supported"):
        lines.append(f"  No Link hooks in {hooks.get('path')}")
    if hooks.get("error"):
        lines.append(f"  Not touched: {hooks['error']}")
    if not payload["found"]:
        lines.append("Nothing to remove." if code == 0 else "Nothing removed.")
    elif write:
        lines.append(str(payload["restart_hint"]))
        lines.append("Other servers, other hooks and comments in those files were left as they were.")
    else:
        lines.append("Preview only. Run again with --write to remove.")
    _print_text("\n".join(lines))
    return code


def connect_mcp(
    target: Path,
    agent: str,
    *,
    write: bool = False,
    config_path: str | None = None,
    python_cmd: str | None = None,
    hooks: bool = False,
    hooks_only: bool = False,
    hooks_settings: str | None = None,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    wiki_dir = _resolve_wiki_dir(target)
    hooks = hooks or hooks_only
    if hooks and not _core_supports_agent_hooks(agent):
        supported = ", ".join(_core_hook_supported_agents())
        print(f"--hooks is not supported for {agent}. Session hooks are available for: {supported}", file=sys.stderr)
        return 1
    if write and hooks:
        # Every hooks file is checked before anything is written: a refusal
        # leaves the MCP config and the other hook files as they were.
        problems = _core_hooks_write_problems(agent, hooks_settings)
        if problems:
            print("Nothing written; Link cannot add its hooks:", file=sys.stderr)
            for problem in problems:
                print(f"  {problem}", file=sys.stderr)
            return 1
    if write and not config_path:
        try:  # connecting again undoes `lnk disconnect` for `lnk setup` too
            _core_mark_disconnected(_resolve_link_root(_default_workspace()), agent, False)
        except ValueError:
            pass
    payload: dict[str, object] = {}
    if not hooks_only:
        payload = _core_build_mcp_connect_payload(
            target=target,
            wiki_dir=wiki_dir,
            agent=agent,
            expected_version=LINK_VERSION,
            init_command=[sys.executable, str(Path(__file__).resolve()), "init", str(target)],
            python_cmd=python_cmd,
            default_python=sys.executable,
            config_path=config_path,
            write=write,
        )
    hooks_payload: dict[str, object] | None = None
    if hooks:
        hooks_payload = _connect_hooks(target, agent, write=write, hooks_settings=hooks_settings)
        if hooks_only:
            payload = hooks_payload
        else:
            payload["session_hooks"] = hooks_payload

    if json_output:
        print(json.dumps(payload, indent=2))
        ok = True
        if write and not hooks_only:
            write_status = payload.get("write") if isinstance(payload.get("write"), dict) else {}
            ok = bool(write_status.get("ok"))
        if write and hooks_payload is not None:
            companions = hooks_payload.get("companions")
            for part in [hooks_payload, *(companions if isinstance(companions, list) else [])]:
                hooks_write = part.get("write") if isinstance(part, dict) and isinstance(part.get("write"), dict) else {}
                ok = ok and bool(hooks_write.get("ok"))
        return 0 if ok else 1

    code = 0
    if not hooks_only:
        code, text = _core_render_mcp_connect_text(payload)
        _print_text(text)
    if hooks_payload is not None:
        hooks_code, hooks_text = _core_render_agent_hooks_text(hooks_payload)
        if not hooks_only:
            print()
        _print_text(hooks_text)
        code = code or hooks_code
    return code


def _connect_hooks(target: Path, agent: str, *, write: bool, hooks_settings: str | None) -> dict[str, object]:
    """Install (or preview) one agent's session hooks, refreshing a workspace runtime that predates them."""
    runtime_script = target / "link.py"
    runtime_note = ""
    if runtime_script.exists():
        # A workspace runtime copied before session hooks existed would
        # make every installed hook fail with an argparse error, and an
        # older runtime silently runs old capture behavior after upgrades.
        stale_version = _core_workspace_runtime_is_older(target, LINK_VERSION)
        # A runtime missing the hook entry point or the agent adapters
        # would make every installed tool hook exit 2 (argparse or "can't
        # open file"), which Codex, Copilot, Windsurf and Gemini treat as
        # a block on every call.
        missing_hook_files = not all(
            (target / name).exists()
            for name in ("link_hook.py", "link_core/agent_hooks.py", "link_core/tool_events.py")
        )
        if missing_hook_files:
            if write:
                _copy_runtime_files(target)
                runtime_note = f"Refreshed the Link runtime at {target}: it predated session hooks."
            else:
                runtime_note = (
                    f"The Link runtime at {target} predates session hooks; "
                    "--write will refresh it automatically (or run "
                    f"{_display_command(['lnk', 'init', str(target)])} first)."
                )
        elif stale_version:
            if write:
                _copy_runtime_files(target)
                runtime_note = (
                    f"Refreshed the Link runtime at {target}: "
                    f"{stale_version} → {LINK_VERSION} (hooks run the workspace copy)."
                )
            else:
                runtime_note = (
                    f"The Link runtime at {target} is {stale_version} but installed Link is "
                    f"{LINK_VERSION}; --write will refresh it (or run "
                    f"{_display_command(['lnk', 'init', str(target)])})."
                )
    else:
        runtime_script = ROOT / "link.py"
    hooks_payload = _core_build_agent_hooks_payload(
        target=target,
        agent=agent,
        runtime_script=runtime_script,
        python_cmd=sys.executable,
        settings_path=hooks_settings,
        write=write,
    )
    if runtime_note:
        hooks_payload["runtime_note"] = runtime_note
    return hooks_payload


def _copy_runtime_files(target: Path) -> None:
    _core_copy_runtime_files(ROOT, target)


def init_wiki(target: Path) -> int:
    target = target.expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    _copy_runtime_files(target)
    fixes = _apply_doctor_fixes(target)

    code, text = _core_render_init_text(target=target, fixes=fixes)
    _print_text(text)
    return code


def _onboard_agent_names(agents: list[str] | None, all_agents: bool) -> list[str]:
    requested: list[str] = list(_core_supported_agents()) if all_agents else []
    requested.extend(agents or [])
    return list(dict.fromkeys(agent.strip() for agent in requested if agent and agent.strip()))


def _import_unit_proposals(
    unit: Mapping[str, object],
    *,
    source: str,
    records: list[dict[str, object]],
    exclude: set[str],
    project: str | None,
    root: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]] | None]:
    """What importing one unit would propose, and the whole records to keep.

    Another agent's own store arrives as whole records, one proposal each,
    and the capture keeps only those Link does not already hold. Any other
    surface is text, mined line by line in curated mode.
    """
    imported = unit.get("records")
    if isinstance(imported, list):
        preview = _core_imported_memory_proposals(
            imported, records, source=f"import:{source}",
            agent=str(unit.get("label") or "").split(" \u00b7 ", 1)[0],
            exclude_fingerprints=exclude, command_target=root,
        )
    else:
        preview = _core_propose_memories_from_text(
            str(unit.get("text") or ""), records, source=f"import:{source}", limit=50,
            project=project, command_target=root,
            exclude_fingerprints=exclude, curated=True,
        )
    found = preview.get("proposals")
    proposals = [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []
    if not isinstance(imported, list):
        # A line that is already a memory, word for word, is not new: without
        # this a file accepted in full was proposed again on every import.
        saved = {
            _core_proposal_fingerprint(str(record.get("tldr") or ""))
            for record in records if _core_is_active_memory(record) and str(record.get("tldr") or "").strip()
        }
        return [item for item in proposals
                if _core_proposal_fingerprint(str(item.get("memory") or "")) not in saved], None
    fresh = {str(item.get("memory")) for item in proposals}
    return proposals, [item for item in imported if isinstance(item, dict) and str(item.get("memory")) in fresh]


# The memory agents keep for themselves, as opposed to instructions a person
# wrote for them: setup points at these when Link has not reviewed them yet.
AGENT_OWN_MEMORY = (
    ("kiro", "Kiro", lambda label: True),
    ("claude-mem", "claude-mem", lambda label: True),
    ("claude-code", "Claude Code", lambda label: "auto-memory" in label),
    ("codex", "Codex", lambda label: label.endswith("MEMORY.md")),
)


def _unreviewed_agent_memory(root: Path, wiki_dir: Path) -> list[tuple[str, str, int]]:
    """(source, agent, count) for agents' own memories Link has not seen.

    Already saved, waiting in the inbox, or dismissed all count as seen, so
    this goes quiet once the person has been through an import.
    """
    records = _memory_records(wiki_dir)
    exclude = set(_core_load_dismissed_fingerprints(root)) | set(_core_pending_proposal_fingerprints(root))
    waiting: list[tuple[str, str, int]] = []
    for source, agent, own in AGENT_OWN_MEMORY:
        try:
            units = [unit for unit in _core_collect_import_units(source) if own(str(unit.get("label") or ""))]
        except (ValueError, OSError):
            continue
        count = sum(len(_import_unit_proposals(
            unit, source=source, records=records, exclude=exclude, project=None, root=root,
        )[0]) for unit in units)
        if count:
            waiting.append((source, agent, count))
    return waiting


def import_memory(
    target: Path,
    *,
    source: str,
    file_path: str | None = None,
    project: str | None = None,
    json_output: bool = False,
) -> int:
    """Bring memory home from another tool, as reviewable proposals."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        units = _core_collect_import_units(
            source, file_path=Path(file_path) if file_path else None,
        )
    except ValueError as exc:
        print(f"Could not import: {exc}", file=sys.stderr)
        return 1
    if not units:
        _print_text(
            f"Nothing to import from {source}: no memory surface found for it on this machine."
        )
        return 0

    records = _memory_records(wiki_dir)
    dismissed = set(_core_load_dismissed_fingerprints(root))
    exclude = dismissed | set(_core_pending_proposal_fingerprints(root))
    results: list[dict[str, object]] = []
    total_proposals = 0
    for unit in units:
        label, origin, text = str(unit["label"]), str(unit["origin"]), str(unit["text"])
        agent = label.split(" \u00b7 ", 1)[0]
        proposals, imported = _import_unit_proposals(
            unit, source=source, records=records, exclude=exclude, project=project, root=root,
        )
        # What an earlier import left in the inbox is not "already in Link":
        # count it, so the report never says memory covers what is unsaved.
        unsaved, _ = _import_unit_proposals(
            unit, source=source, records=records, exclude=dismissed, project=project, root=root,
        )
        waiting = max(0, len(unsaved) - len(proposals))
        if not proposals:
            results.append({"label": label, "origin": origin, "proposals": 0, "capture": "", "waiting": waiting})
            continue
        capture = _core_write_session_capture(
            root,
            text=text if imported is None else "\n\n".join(
                f"{item.get('title') or 'Memory'}: {item.get('memory')}" for item in imported),
            source=f"import:{source} \u00b7 {origin}",
            title=label,
            project=project,
            source_type="import",
            imported_memories=imported,
            imported_from=agent,
        )
        total_proposals += len(proposals)
        results.append({
            "waiting": waiting,
            "label": label, "origin": origin,
            "proposals": len(proposals), "capture": str(capture.get("path") or ""),
            "secret_warnings": capture.get("secret_warnings") or [],
        })

    if json_output:
        print(json.dumps({
            "source": source, "units": results, "total_proposals": total_proposals,
        }, indent=2))
        return 0

    _print_text(f"Import from {source}: {len(units)} surface(s) scanned\n")
    for item in results:
        count = int(str(item["proposals"]))
        if count:
            _print_text(f"  + {item['label']}: {count} candidate memory(ies) -> {item['capture']}")
        elif item.get("waiting"):
            _print_text(f"  \u00b7 {item['label']}: nothing new ({item['waiting']} from an earlier import "
                        "still waiting in the inbox)")
        else:
            _print_text(f"  \u00b7 {item['label']}: nothing new (already saved or dismissed)")
    still_waiting = sum(int(str(item.get("waiting") or 0)) for item in results)
    if total_proposals:
        _print_text(
            f"\n{total_proposals} candidate(s) are waiting as proposals - nothing is saved yet."
            f"\nReview them: {_display_command(['lnk', 'capture-inbox', str(root)])}"
        )
    elif still_waiting:
        _print_text(
            f"\nNothing new, but {still_waiting} proposal(s) from an earlier import are not saved yet."
            f"\nReview them: {_display_command(['lnk', 'capture-inbox', str(root)])}"
        )
    else:
        _print_text("\nNothing new to review - everything here is already saved or dismissed.")
    return 0


def handoff(
    target: Path,
    *,
    note: str,
    task: str | None = None,
    next_steps: list[str] | None = None,
    project: str | None = None,
    source: str = "cli",
    json_output: bool = False,
) -> int:
    """Write a session handoff packet for the next session, any agent."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        record = _core_write_handoff(
            root, note, task=task, next_steps=next_steps,
            source=source, project=project or _default_project(target),
        )
    except ValueError as exc:
        print(f"Could not write handoff: {exc}", file=sys.stderr)
        return 1
    if json_output:
        print(json.dumps(record, indent=2))
        return 0
    _print_text(
        f"Handoff written: {record['path']}\n"
        f"Expires: {record['expires_at']}\n\n"
        "The next session on ANY connected agent opens with it - session-start\n"
        "hooks and the MCP first response both carry it. Nothing to remember."
    )
    return 0


def handoffs(target: Path, *, clear: str | None = None, json_output: bool = False) -> int:
    """List pending handoffs, or clear one after resuming it."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    if clear:
        try:
            result = _core_clear_handoff(root, clear)
        except ValueError as exc:
            print(f"Could not clear: {exc}", file=sys.stderr)
            return 1
        _print_text(f"Handoff cleared: {result['path']}")
        return 0
    pending = _core_pending_handoffs(root)
    if json_output:
        print(json.dumps({"count": len(pending), "handoffs": pending}, indent=2))
        return 0
    if not pending:
        _print_text("No pending handoffs. Write one before switching agents: "
                    + _display_command(["lnk", "handoff", "where I left off", str(root)]))
        return 0
    _print_text(f"Pending handoffs ({len(pending)}):\n")
    for item in pending:
        _print_text(f"  {item['path']}\n    {item['title']} \u00b7 from {item['source']} \u00b7 {item['created_at']}")
    _print_text("\nClear after resuming: " + _display_command(["lnk", "handoffs", str(root), "--clear", "<file>"]))
    return 0


def digest(target: Path, days: int = 7, json_output: bool = False) -> int:
    """Weekly reflection: what changed, what is aging, what is drifting."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    records = _memory_records(wiki_dir)
    captures = _core_capture_inbox(root, limit=50)
    inbox = _memory_inbox(wiki_dir, limit=50)
    inbox_items = inbox.get("items") if isinstance(inbox.get("items"), list) else []
    payload = _core_build_digest(
        records=records,
        merge_candidates=_core_memory_merge_candidates(records),
        capture_count=int(captures.get("count") or 0),
        review_items=[item for item in inbox_items if isinstance(item, dict)],
        usage=_core_usage_summary(
            root, days=max(1, min(days, 365)),
            records=[r for r in records if str(r.get("status") or "active") == "active"],
        ),
        days=max(1, min(days, 365)),
        command_target=root,
    )
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    _print_text(_core_render_digest_text(payload))
    return 0


def sync(
    target: Path,
    *,
    init: bool = False,
    remote: str | None = None,
    status: bool = False,
    json_output: bool = False,
) -> int:
    """Sync memory between machines through the user's own git remote."""
    target = target.expanduser().resolve()
    root = _resolve_link_root(target)
    wiki_dir = _resolve_wiki_dir(target)
    if not wiki_dir.exists():
        return _missing_wiki_error(wiki_dir)
    try:
        if init:
            payload: dict[str, object] = _core_sync_init(root, remote=remote)
            if json_output:
                print(json.dumps(payload, indent=2))
                return 0
            lines = ["Sync repo ready" if payload.get("remote") else "Sync repo created (no remote yet)"]
            lines.append(f"Branch: {payload.get('branch')}")
            if payload.get("remote"):
                lines.append(f"Remote: {payload.get('remote')}")
            else:
                lines.append("Add your private remote: " + _shell_words_for_target("sync", target, "--init", "--remote", "<git-url>"))
            lines.append("raw/ captures and the runtime never sync; reviewed memory does.")
            init_findings_obj = payload.get("secret_findings")
            init_findings: list[object] = init_findings_obj if isinstance(init_findings_obj, list) else []
            if init_findings:
                lines.append("Nothing committed yet — these files contain secret-looking values:")
                for finding in init_findings:
                    if isinstance(finding, dict):
                        lines.append(f"  {finding.get('path')}: {finding.get('label')}")
                lines.append("Redact them, then run the daily sync.")
            init_warnings_obj = payload.get("warnings")
            for warning in init_warnings_obj if isinstance(init_warnings_obj, list) else []:
                lines.append(f"Warning: {warning}")
            lines.append(f"Daily: {_shell_words_for_target('sync', target)}")
            _print_text("\n".join(lines))
            return 0
        if status:
            payload = _core_sync_status(root)
            if json_output:
                print(json.dumps(payload, indent=2))
                return 0
            if not payload.get("ready"):
                _print_text(f"Sync not ready: {payload.get('reason')}")
                return 1
            _print_text(
                f"Branch {payload.get('branch')} -> {payload.get('remote')}\n"
                f"Local changes: {'yes' if payload.get('dirty') else 'no'} · "
                f"ahead {payload.get('ahead')} · behind {payload.get('behind')}"
            )
            return 0
        payload = _core_sync_workspace(
            root, wiki_dir,
            regenerate=lambda: (_core_rebuild_index(wiki_dir), _rebuild_backlinks_quiet(wiki_dir)),
        )
        if json_output:
            print(json.dumps(payload, indent=2))
            return 0 if payload.get("synced") else 1
        if not payload.get("synced"):
            findings_obj = payload.get("secret_findings")
            findings: list[object] = findings_obj if isinstance(findings_obj, list) else []
            lines = ["Sync stopped before push — secrets never leave this machine."]
            for finding in findings:
                if isinstance(finding, dict):
                    commits_obj = finding.get("commits")
                    commits = [str(c) for c in commits_obj] if isinstance(commits_obj, list) else []
                    where = f" (in unpushed commit {', '.join(commits[:3])})" if commits else ""
                    lines.append(f"  {finding.get('path')}: {finding.get('label')}{where}")
            lines.append(str(payload.get("message") or ""))
            _print_text("\n".join(lines))
            return 1
        parts = []
        if payload.get("committed"):
            parts.append("committed local changes")
        pulled = int(str(payload.get("pulled") or 0))
        if pulled:
            parts.append(f"pulled {pulled} commit(s)")
        if payload.get("pushed"):
            parts.append("pushed")
        lines = ["Synced: " + (", ".join(parts) if parts else "already up to date")]
        restored_obj = payload.get("restored_private")
        restored: list[object] = restored_obj if isinstance(restored_obj, list) else []
        if restored:
            lines.append(f"Kept {len(restored)} private file(s) on this machine that the pulled changes "
                         "stopped tracking (they stay local and never sync).")
        warnings_obj = payload.get("warnings")
        for warning in warnings_obj if isinstance(warnings_obj, list) else []:
            lines.append(f"Warning: {warning}")
        both_obj = payload.get("both_versions")
        both: list[object] = both_obj if isinstance(both_obj, list) else []
        if both:
            lines.append(f"{len(both)} memory conflict(s) kept as both versions — review and merge:")
            for item in both:
                if isinstance(item, dict):
                    lines.append(f"  {item.get('path')}  +  {item.get('local_copy')}")
            lines.append(f"  {_shell_words_for_target('consolidate', target)}")
        _print_text("\n".join(lines))
        return 0
    except _core_sync_error as exc:
        print(f"Sync failed: {exc}", file=sys.stderr)
        return 1


def _rebuild_backlinks_quiet(wiki_dir: Path) -> None:
    try:
        _core_atomic_write_json(wiki_dir / "_backlinks.json", _build_backlinks(wiki_dir))
    except OSError:
        pass


def _codex_instructions_note(moved: Mapping[str, object]) -> str:
    """How setup reports giving Codex Link's section: moved, or copied when ~/AGENTS.md keeps it for Claude Code."""
    if moved.get("kept_for_claude_code"):
        return f"{moved['to']} (copied from {moved['from']}, which Codex never reads; kept there for Claude Code)"
    return f"{moved['to']} (moved from {moved['from']}, which Codex never reads)"


def setup(
    target: Path,
    *,
    preview: bool = False,
    no_semantic: bool = False,
    json_output: bool = False,
) -> int:
    """One command for install day and every upgrade after it.

    Detects every agent installed on this machine, then runs the same
    onboard machinery for all of them at once: workspace create/repair,
    runtime refresh, MCP provisioning, session hooks. Idempotent — after
    `brew upgrade`, re-running it refreshes everything in one step.
    """
    # An agent the person took Link out of with `lnk disconnect` stays out
    # until they run `lnk connect` for it again.
    disconnected = set(_core_disconnected_agents(_resolve_link_root(_default_workspace())))
    found = _core_detect_installed_agents()
    skipped = [name for name in found + _core_detect_hook_only_agents() if name in disconnected]
    detected = [name for name in found if name not in disconnected]
    hookable = [name for name in detected if _core_supports_agent_hooks(name)]
    # Copilot: global hooks, per-project MCP config - setup wires the hooks only.
    hooks_only = [name for name in _core_detect_hook_only_agents() if name not in found and name not in disconnected]
    if not json_output:
        for name in dict.fromkeys(skipped):
            _print_text(f"Skipped {name}: you disconnected it (lnk connect {name} --write brings it back).")
        if detected or hooks_only:
            display = ", ".join(detected + [f"{name} (session hooks)" for name in hooks_only])
            _print_text(f"Detected agents: {display}")
            if not preview and detected:
                _print_text("Wiring MCP" + (" + session hooks" if hookable else "") + " for all of them.\n")
        elif not skipped:
            _print_text(
                "No agent configs detected (looked for Claude Code, Codex, Cursor, "
                "Windsurf, Zed, Kiro, Gemini CLI, OpenCode). Setting up the workspace; connect "
                "an agent later with: lnk onboard --agent <name> --write --hooks\n"
            )
    code = onboard(
        target,
        agents=detected or None,
        write=bool(detected) and not preview,
        hooks=bool(hookable) and not preview,
        json_output=json_output,
    )
    if code == 0 and hooks_only:
        resolved = target.expanduser().resolve()
        runtime_script = (resolved / "link.py") if (resolved / "link.py").exists() else ROOT / "link.py"
        for name in hooks_only:
            payload = _core_build_agent_hooks_payload(target=resolved, agent=name, runtime_script=runtime_script,
                                                      python_cmd=sys.executable, write=not preview)
            if not json_output:
                status = payload["write"] if isinstance(payload["write"], dict) else {}
                if preview:
                    _print_text(f"Would install {payload['display_name']} session hooks in {payload['settings_path']}")
                elif status.get("ok"):
                    _print_text(f"{payload['display_name']} session hooks: {payload['settings_path']}")
                else:
                    _print_text(f"{payload['display_name']} session hooks not written: {status.get('message')}")
    # Instruction files rot the same way MCP configs do — a steering file
    # from an older Link can name tools the configured server no longer
    # exposes, sending the agent back to grep. Same idempotent treatment:
    # refresh any Link-owned section that no longer matches the template.
    # Refresh-only: files Link never wrote are never created here.
    refreshed_instructions: list[str] = []
    stale_instructions: list[str] = []
    if code == 0 and "codex" in detected:
        moved = _core_migrate_codex_instructions(write=not preview)
        if moved.get("moved"):
            refreshed_instructions.append(_codex_instructions_note(moved))
        elif moved.get("needed"):
            stale_instructions.append(f"{moved['from']} -> {moved['to']} (Codex never reads ~/AGENTS.md)")
    if code == 0:
        for agent in detected:
            status = _core_instruction_file_status(agent)
            if not status.get("present") or not status.get("stale"):
                continue
            if preview:
                stale_instructions.append(str(status.get("path")))
                continue
            result = _core_refresh_instruction_file(agent)
            if result.get("refreshed"):
                refreshed_instructions.append(str(result.get("path")))
            elif result.get("error"):
                stale_instructions.append(f"{result.get('path')} (not refreshed: {result['error']})")
    if not json_output:
        for path in stale_instructions:
            _print_text(f"Instruction file is stale (would refresh): {path}")
        for path in refreshed_instructions:
            _print_text(f"Refreshed Link instructions: {path}")
    if code == 0 and not preview:
        # Windsurf and Zed have no session-start hook, and the Kiro IDE reads
        # hooks per workspace only: their global instruction file is how
        # personal memory reaches them unasked. Setup only refreshes files the person
        # already chose with `lnk compile --global`; it never creates one.
        from link_core.global_compile import (
            detected_global_targets,
            kiro_start_hook,
            owned_global_targets,
            refresh_global_files,
        )

        personal_wiki = _resolve_wiki_dir(_default_workspace())
        if personal_wiki.exists():
            no_room: list[dict[str, str]] = []
            for written in refresh_global_files(_core_memory_records(personal_wiki), warnings=no_room):
                if not json_output:
                    _print_text(f"Refreshed reviewed personal memory in {written}")
            for item in no_room:
                if not json_output:
                    _print_text(f"No room for your memory in ~/{item['path']}: {item['reason']}")
        from link_core.global_compile import GLOBAL_TARGETS

        owned = owned_global_targets(Path.home())
        unwritten = [t.agent for t in GLOBAL_TARGETS
                     if t.key in detected_global_targets(Path.home()) and t.key not in owned]
        kiro_hooked = bool(kiro_start_hook(Path.home()))
        if unwritten and not json_output:
            names = " and ".join(unwritten) if len(unwritten) < 3 else ", ".join(unwritten[:-1]) + " and " + unwritten[-1]
            where = " (Kiro CLI gets it from Link's hooks; the Kiro IDE does not)" if kiro_hooked and "Kiro" in unwritten else ""
            _print_text(f"{names} cannot load your memory at every session start{where}. `lnk compile --global` "
                        "writes your reviewed personal memory into their global rules (preview it with --dry-run).")
    if code == 0 and not preview and not no_semantic:
        # Meaning-based recall by default: the measured gap between the
        # lexical default (hit@1 0.589) and the fast tier (0.703) is the
        # single biggest quality difference a new install feels, and the
        # cost is one ~30 MB local model fetched during this explicit
        # command - recall itself never touches the network. Opt out with
        # --no-semantic. Only the managed-venv path auto-installs; a
        # user-managed python keeps the hint (we never pip-install into
        # an environment we do not own).
        try:
            from link_core.semantic import model_available, provider_installed
            if not (provider_installed() and model_available()):
                venv_python = Path.home() / ".link-mcp-venv" / "bin" / "python"
                if provider_installed() or venv_python.exists() or _core_python_is_externally_managed():
                    if not json_output:
                        _print_text(
                            "\nSetting up meaning-based recall (fast tier, one-time ~30 MB "
                            "local model download; recall never uses the network; skip with "
                            "--no-semantic)..."
                        )
                    if provider_installed():
                        semantic(target, setup=True, json_output=json_output)
                    else:
                        # Fast tier ONLY for the default path: the quality and
                        # rerank tiers (~200 MB more) stay explicit opt-ins via
                        # lnk semantic --setup.
                        outcome = _core_provision_link_extras(
                            sys.executable, LINK_VERSION, extras=("semantic",),
                        )
                        for note in outcome.get("notes", []):
                            if not json_output:
                                _print_text(f"  {note}")
                        if outcome.get("ready"):
                            subprocess.run(
                                [*_cli_invocation(str(outcome["python"])),
                                 "semantic", str(_resolve_link_root(target)), "--setup"],
                                check=False, stdin=subprocess.DEVNULL,
                            )
        except Exception as exc:
            if not json_output:
                _print_text(f"  (meaning-based recall setup skipped: {exc})")
    if code == 0 and not json_output:
        try:
            link_root = _resolve_link_root(target)
            waiting = _unreviewed_agent_memory(link_root, _resolve_wiki_dir(target))
        except Exception:
            waiting = []
        if waiting:
            # Agents now keep memory of their own, each where no other agent
            # reads it. Link is where it gets reviewed once and reaches all.
            names = ", ".join(f"{agent} {count}" for _, agent, count in waiting)
            _print_text(f"\nYour agents keep memory of their own that Link has not reviewed ({names}).")
            _print_text("Bring it in as proposals; nothing is saved until you accept it:")
            for source, _, _ in waiting:
                _print_text(f"  lnk import {source}")
        extras: list[str] = []
        try:
            from link_core.semantic import model_available, provider_installed
            if not (provider_installed() and model_available()):
                extras.append("Meaning-based recall (one-time local model download):  lnk semantic --setup")
        except Exception:
            pass
        if sys.platform == "darwin" and not Path("/Applications/LinkBar.app").exists():
            extras.append("Menu-bar review gate:  brew install --cask gowtham0992/link/linkbar")
        if extras:
            _print_text("\nOptional, when you want them:")
            for extra in extras:
                _print_text(f"  {extra}")
        _print_text("\nUpgrades stay this easy: brew upgrade, then lnk setup again.")
    return code


def onboard(
    target: Path,
    *,
    agents: list[str] | None = None,
    all_agents: bool = False,
    write: bool = False,
    hooks: bool = False,
    first_memory: str | None = None,
    seed_project: str | None = None,
    project: str | None = None,
    port: int = 3000,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    if port < 1 or port > 65535:
        print("--port must be between 1 and 65535")
        return 1

    created = not (target / "wiki").exists()
    target.mkdir(parents=True, exist_ok=True)
    _copy_runtime_files(target)
    fixes = _apply_doctor_fixes(target)
    wiki_dir = _resolve_wiki_dir(target)

    memory_result: dict[str, object] | None = None
    if first_memory and first_memory.strip():
        try:
            memory_result = _write_memory_page(
                target,
                first_memory,
                memory_type="preference",
                scope="project" if project else "user",
                tags="onboarding",
                source="onboard",
                project=project,
            )
        except (FileNotFoundError, ValueError) as exc:
            memory_result = {
                "created": False,
                "message": str(exc),
            }

    seed_result: dict[str, object] | None = None
    if seed_project is not None:
        try:
            seed_result = _core_seed_project_context(
                target,
                Path(seed_project),
                project_name=project,
                overwrite=False,
                dry_run=False,
                include_git_log=True,
            )
            seed_project_root = Path(seed_project).expanduser().resolve()
            status_value = str(seed_result.get("status") or "")
            if status_value == "already_seeded":
                seed_result["next_commands"] = [
                    _display_command(["link", "seed", str(seed_project_root), str(target), "--overwrite"]),
                    _display_command(["link", "query", "what is this project about?", str(target), "--budget", "small"]),
                    _display_command(["link", "health", str(target)]),
                ]
            elif status_value == "needs_attention":
                seed_result["next_commands"] = [
                    "redact blocked project files, then rerun: "
                    + _display_command(["link", "seed", str(seed_project_root), str(target)])
                ]
            elif status_value == "empty":
                seed_result["next_commands"] = [
                    "add README.md, AGENTS.md, CLAUDE.md, .cursorrules, or agent rule files, then rerun seed"
                ]
            else:
                seed_result["next_commands"] = [
                    _display_command(["link", "query", "what is this project about?", str(target), "--budget", "small"]),
                    _display_command(["link", "brief", f"working on {seed_result.get('project_title') or 'this project'}", str(target)]),
                    _display_command(["link", "health", str(target)]),
                ]
        except (OSError, ValueError) as exc:
            seed_result = {
                "status": "needs_attention",
                "project_root": str(Path(seed_project).expanduser()),
                "target": str(target),
                "message": str(exc),
                "wrote": False,
                "included_count": 0,
                "blocked_secret_count": 0,
                "read_error_count": 1,
                "next_commands": [_display_command(["link", "seed", seed_project, str(target)])],
            }

    connections: list[dict[str, object]] = []
    for agent in _onboard_agent_names(agents, all_agents):
        try:
            connection = _core_build_mcp_connect_payload(
                target=target,
                wiki_dir=wiki_dir,
                agent=agent,
                expected_version=LINK_VERSION,
                init_command=[sys.executable, str(Path(__file__).resolve()), "init", str(target)],
                default_python=sys.executable,
                write=write,
            )
            if hooks and _core_supports_agent_hooks(agent):
                connection["session_hooks"] = _core_build_agent_hooks_payload(
                    target=target,
                    agent=agent,
                    runtime_script=(target / "link.py") if (target / "link.py").exists() else ROOT / "link.py",
                    python_cmd=sys.executable,
                    write=write,
                )
            elif hooks:
                connection["session_hooks"] = {
                    "agent": agent,
                    "write": {"requested": False, "ok": False,
                              "message": "session hooks are not available for this agent yet"},
                }
            connections.append(connection)
        except ValueError as exc:
            connections.append({
                "agent": agent,
                "display_name": agent,
                "config_path": "",
                "write": {"requested": write, "ok": False, "message": str(exc)},
                "next_actions": [],
            })

    status_payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=True)
    starter_payload = _core_starter_prompt_payload(target, project=project)
    prompts = starter_payload.get("prompts", [])
    if first_memory and isinstance(prompts, list):
        prompts = [
            {
                **item,
                "prompt": f"remember that {first_memory.strip()}",
            }
            if isinstance(item, dict) and item.get("label") == "Save explicit memory"
            else item
            for item in prompts
        ]
    commands = {
        "health": _display_command(["link", "health", str(target)]),
        "serve": _display_command(["link", "serve", str(target), "--port", str(port)]),
        "seed_project": _display_command(["link", "seed", ".", str(target)]),
        "memory_inbox": _display_command(["link", "memory-inbox", str(target)]),
        "ingest_status": _display_command(["link", "ingest-status", str(target)]),
        "brief": _display_command(["link", "brief", "working with Link", str(target)]),
    }
    payload: dict[str, object] = {
        "target": str(target),
        "created": created,
        "fixes": fixes,
        "status": status_payload,
        "first_memory": memory_result,
        "project_seed": seed_result,
        "connections": connections,
        "write_requested": write,
        "prompts": prompts,
        "commands": commands,
        "agent_examples": [
            _display_command(["link", "onboard", str(target), "--agent", agent])
            for agent in ("codex", "claude-code", "cursor")
        ],
        "url": f"http://127.0.0.1:{port}",
    }

    if json_output:
        print(json.dumps(payload, indent=2, default=str))
        failed = any(
            isinstance(connection.get("write"), dict)
            and connection["write"].get("requested")
            and not connection["write"].get("ok")
            for connection in connections
        )
        return 0 if status_payload.get("ready") and not failed else 1

    code, text = _core_render_onboard_text(payload)
    _print_text(text)
    return code


def seed_project(
    target: Path,
    project_root: Path,
    *,
    project_name: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    limit: int = 12,
    include_git_log: bool = True,
    git_log_limit: int = 20,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    project_root = project_root.expanduser().resolve()
    if limit < 0:
        print("--limit must be 0 or greater")
        return 1
    if git_log_limit < 0:
        print("--git-log-limit must be 0 or greater")
        return 1

    target.mkdir(parents=True, exist_ok=True)
    _copy_runtime_files(target)
    _apply_doctor_fixes(target)
    payload = _core_seed_project_context(
        target,
        project_root,
        project_name=project_name,
        overwrite=overwrite,
        dry_run=dry_run,
        limit=limit,
        include_git_log=include_git_log,
        git_log_limit=git_log_limit,
    )
    status_value = str(payload.get("status") or "")
    if status_value == "already_seeded":
        payload["next_commands"] = [
            _display_command(["link", "seed", str(project_root), str(target), "--overwrite"]),
            _display_command(["link", "query", "what is this project about?", str(target), "--budget", "small"]),
            _display_command(["link", "health", str(target)]),
        ]
    elif status_value == "needs_attention":
        payload["next_commands"] = [
            "redact blocked project files, then rerun: "
            + _display_command(["link", "seed", str(project_root), str(target)])
        ]
    elif status_value == "empty":
        payload["next_commands"] = [
            "add README.md, AGENTS.md, CLAUDE.md, .cursorrules, or agent rule files, then rerun seed"
        ]
    else:
        payload["next_commands"] = [
            _display_command(["link", "query", "what is this project about?", str(target), "--budget", "small"]),
            _display_command(["link", "brief", f"working on {payload.get('project_title') or 'this project'}", str(target)]),
            _display_command(["link", "health", str(target)]),
        ]
    if json_output:
        print(json.dumps(payload, indent=2, default=str))
        return 0 if payload.get("status") in {"ok", "partial", "already_seeded"} else 1

    code, text = _core_render_seed_project_text(payload)
    _print_text(text)
    return code


def starter_prompts(target: Path, project: str | None = None, json_output: bool = False) -> int:
    payload = _core_starter_prompt_payload(target, project=project)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    code, text = _core_render_starter_prompts_text(payload)
    _print_text(text)
    return code


def welcome(target: Path, project: str | None = None, json_output: bool = False) -> int:
    payload = _core_welcome_payload(target, project=project)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    code, text = _core_render_welcome_text(payload)
    _print_text(text)
    return code


def serve_wiki(target: Path, port: int = 3000) -> int:
    target = target.expanduser().resolve()
    if port < 1 or port > 65535:
        print("--port must be between 1 and 65535")
        return 1
    serve_path = ROOT / "serve.py"
    if not serve_path.exists():
        serve_path = target / "serve.py"
    if not serve_path.exists():
        print(f"Link viewer missing: {serve_path}")
        print("")
        print("Next:")
        print(f"  {_display_command(['link', 'init', str(target)])}")
        return 1
    if not (target / "wiki").exists():
        print(f"Link wiki missing: {target / 'wiki'}")
        print("")
        print("Next:")
        print(f"  {_display_command(['link', 'init', str(target)])}")
        return 1
    try:
        return subprocess.run(
            [sys.executable, str(serve_path), "--root", str(target), "--port", str(port)],
            stdin=subprocess.DEVNULL,
        ).returncode
    except KeyboardInterrupt:
        return 130


def create_demo(target: Path, force: bool = False) -> int:
    target = target.expanduser().resolve()
    try:
        _core_create_demo_workspace(target, source_root=ROOT, force=force)
    except _CoreDemoError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    code, text = _core_render_demo_text(
        target=target,
        guide_path=target / "START_HERE.md",
        serve_command=_display_command(["python3", str(target / "link.py"), "serve", str(target)]),
        next_command=_display_command(["python3", str(target / "link.py"), "next", str(target)]),
        start_command=_display_command([
            "python3",
            str(target / "link.py"),
            "start",
            str(target),
            "--task",
            "working on agent memory",
        ]),
        query_command=_display_command([
            "python3",
            str(target / "link.py"),
            "query",
            "why does Link help agents?",
            str(target),
            "--budget",
            "small",
        ]),
        brief_command=_display_command([
            "python3",
            str(target / "link.py"),
            "brief",
            "working on agent memory",
            str(target),
        ]),
        audit_command=_display_command(["python3", str(target / "link.py"), "memory-audit", str(target)]),
    )
    _print_text(text)
    return code


def _try_summary_from_query(payload: dict[str, object]) -> str:
    wiki = payload.get("wiki") if isinstance(payload.get("wiki"), dict) else {}
    memory = payload.get("memory") if isinstance(payload.get("memory"), dict) else {}
    primary = wiki.get("primary") or "no primary page"
    memory_items = memory.get("items") if isinstance(memory.get("items"), list) else []
    page_count = len(payload.get("context_packet") or []) if isinstance(payload.get("context_packet"), list) else 0
    memory_count = len(memory_items)
    memory_label = "memory" if memory_count == 1 else "memories"
    context_label = "item" if page_count == 1 else "items"
    return f"{primary} · {memory_count} {memory_label} · {page_count} context {context_label}"


def _try_summary_from_brief(payload: dict[str, object]) -> str:
    memories = payload.get("relevant_memories") if isinstance(payload.get("relevant_memories"), list) else []
    review = payload.get("review") if isinstance(payload.get("review"), dict) else {}
    review_count = review.get("count", 0)
    memory_count = len(memories)
    memory_label = "memory" if memory_count == 1 else "memories"
    review_label = "item" if review_count == 1 else "items"
    return f"{memory_count} relevant {memory_label} · {review_count} review {review_label}"


def _proof_recall_found(payload: dict[str, object], title: str) -> bool:
    title_lc = title.lower()
    memory = payload.get("memory") if isinstance(payload.get("memory"), dict) else {}
    items = memory.get("items") if isinstance(memory.get("items"), list) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        haystack = " ".join(
            str(item.get(key) or "")
            for key in ("title", "name", "summary", "why_selected", "text")
        ).lower()
        if title_lc in haystack or "cross-agent" in haystack:
            return True
    return title_lc in json.dumps(payload, ensure_ascii=False).lower()


def proof(
    target: Path,
    *,
    force: bool = False,
    serve: bool = False,
    port: int = 3000,
    json_output: bool = False,
) -> int:
    """Create a concrete cross-agent continuity proof workspace."""
    target = target.expanduser().resolve()
    created = not (target / "wiki").exists()
    if target.exists() and any(target.iterdir()) and (force or created):
        marker = target / PROOF_MARKER
        if not marker.exists():
            print(f"{target} does not look like a Link proof directory; refusing to overwrite it.", file=sys.stderr)
            return 1
        if force:
            shutil.rmtree(target)
            created = True
    target.mkdir(parents=True, exist_ok=True)
    _core_atomic_write_text(target / PROOF_MARKER, "Link proof directory\n")
    _copy_runtime_files(target)
    _apply_doctor_fixes(target)

    wiki_dir = _resolve_wiki_dir(target)
    try:
        memory_result = _write_memory_page(
            target,
            PROOF_MEMORY_TEXT,
            title=PROOF_MEMORY_TITLE,
            memory_type="note",
            scope="user",
            tags="proof,cross-agent",
            source="lnk proof",
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Could not create proof memory: {exc}", file=sys.stderr)
        return 1

    reviewed = False
    if memory_result.get("created") and memory_result.get("name"):
        try:
            review_result = _mark_memory_reviewed(
                target,
                str(memory_result["name"]),
                note="Reviewed automatically because the user explicitly ran lnk proof.",
            )
            reviewed = str(review_result.get("review_status") or "").lower() == "reviewed"
        except (FileNotFoundError, ValueError):
            reviewed = False
    memory_result = {**memory_result, "reviewed": reviewed}
    _core_rebuild_index(wiki_dir)
    backlinks = _build_backlinks(wiki_dir)
    _core_atomic_write_json(wiki_dir / "_backlinks.json", backlinks)

    query_text = "cross-agent proof local memory"
    recall_payload = _query_link(wiki_dir, query_text, budget="micro")
    status_payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=True)
    recall_found = _proof_recall_found(recall_payload, PROOF_MEMORY_TITLE)
    ready = bool(status_payload.get("ready")) and recall_found
    command_target = str(target)
    payload = {
        "target": command_target,
        "created": created,
        "ready": ready,
        "status": status_payload,
        "memory": memory_result,
        "recall": {
            "query": query_text,
            "found": recall_found,
            "budget": "micro",
            "estimated_tokens": recall_payload.get("estimated_tokens"),
            "recall_capsule": recall_payload.get("recall_capsule"),
        },
        "prompts": {
            "agent_a": "remember that I want Link memory shared across my local agents",
            "agent_b": "start with Link before we continue, then tell me what Link remembers about cross-agent proof",
        },
        "commands": {
            "start": _display_command(["link", "start", command_target, "--task", "cross-agent proof"]),
            "recall": _display_command(["link", "query", query_text, command_target, "--budget", "micro"]),
            "mcp": _display_command(["link", "connect", "codex", command_target]),
            "serve": _display_command(["link", "serve", command_target, "--port", str(port)]),
        },
        "url": f"http://127.0.0.1:{port}",
    }
    if json_output:
        print(json.dumps(payload, indent=2))
        if serve:
            return serve_wiki(target, port=port)
        return 0 if ready else 1

    code, text = _core_render_proof_text(payload)
    _print_text(text)
    if serve:
        return serve_wiki(target, port=port)
    return code


def try_link(
    target: Path,
    *,
    force: bool = False,
    serve: bool = False,
    port: int = 3000,
    json_output: bool = False,
) -> int:
    target = target.expanduser().resolve()
    created = False
    if force or not (target / "wiki").exists():
        try:
            _core_create_demo_workspace(target, source_root=ROOT, force=force)
        except _CoreDemoError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        created = True

    wiki_dir = _resolve_wiki_dir(target)
    status_payload = _core_link_status(wiki_dir, version=LINK_VERSION, include_validation=True)
    query_payload = _query_link(wiki_dir, "why does Link help agents?", budget="small")
    brief_payload = _memory_brief(wiki_dir, "working on agent memory", limit=6)
    payload = {
        "target": str(target),
        "created": created,
        "ready": bool(status_payload.get("ready")),
        "status": status_payload,
        "query": query_payload,
        "brief": brief_payload,
        "commands": {
            "serve": _display_command(["link", "serve", str(target), "--port", str(port)]),
            "next": _display_command(["link", "next", str(target)]),
            "health": _display_command(["link", "health", str(target)]),
            "query": _display_command(["link", "query", "why does Link help agents?", str(target), "--budget", "small"]),
            "brief": _display_command(["link", "brief", "working on agent memory", str(target)]),
            "benchmark": _display_command(["link", "benchmark", "agent memory", str(target)]),
        },
        "url": f"http://127.0.0.1:{port}",
    }
    if json_output:
        print(json.dumps(payload, indent=2))
        if serve:
            return serve_wiki(target, port=port)
        return 0 if payload["ready"] else 1

    code, text = _core_render_try_text(
        target=target,
        ready=payload["ready"],
        page_count=status_payload.get("page_count", 0),
        memory_count=status_payload.get("memory_count", 0),
        search_backend=status_payload.get("search_backend", "unknown"),
        query_summary=_try_summary_from_query(query_payload),
        brief_summary=_try_summary_from_brief(brief_payload),
        serve_command=payload["commands"]["serve"],
        next_command=payload["commands"]["next"],
        health_command=payload["commands"]["health"],
        query_command=payload["commands"]["query"],
        brief_command=payload["commands"]["brief"],
        benchmark_command=payload["commands"]["benchmark"],
        url=payload["url"],
    )
    _print_text(text)
    if serve:
        return serve_wiki(target, port=port)
    return code


# Commands that CONSUME an existing workspace. When one of these is run with
# the default target (.) in a directory that has no Link wiki, fall back to
# the default workspace (LINK_WORKSPACE or ~/link) instead of dead-ending —
# `lnk onboard` creates ~/link and the very next thing every new user types
# is `lnk remember "..."` with no path. Creator commands (init, demo, try,
# proof, onboard) are excluded on purpose: they must act where they are told.
_WORKSPACE_COMMANDS = {
    "remember", "recall", "recipes", "query", "query-link", "brief", "start",
    "session-end", "end", "suggest", "propose-memories", "capture-session",
    "capture-inbox", "accept-capture", "redact-capture", "delete-capture",
    "dedup-captures", "update-memory", "set-memory-visibility", "enforce", "approve",
    "memory-inbox", "memory-log",
    "review-memory", "explain-memory", "memory-audit", "archive-memory",
    "restore-memory", "forget-memory", "consolidate", "profile", "wins",
    "semantic", "status", "sync", "digest", "import", "handoff", "handoffs", "health", "doctor", "validate", "operations",
    "backup", "restore-backup", "ingest-status", "serve", "share",
    "snapshot", "graph-summary", "benchmark", "team-sync",
    "compliance-export", "migrate", "rebuild-index", "rebuild-backlinks", "stale", "receipt",
    "verify-mcp", "connect", "compile", "folder",
}


def _is_link_workspace(folder: Path) -> bool:
    """A folder with Link's wiki in it, not just any repository with a wiki/ of its own."""
    wiki = folder / "wiki"
    return any((wiki / name).exists() for name in ("memories", "_link_schema.json", "_backlinks.json"))


def _default_workspace() -> Path:
    return Path(os.environ.get("LINK_WORKSPACE") or (Path.home() / "link")).expanduser()


def _normalize_review_all_args(args) -> None:
    """With --all there is no identifier: a lone positional is the target.

    `lnk review-memory --all ~/link` parsed the workspace as an identifier
    and the command silently reviewed the default workspace instead (found
    in dogfooding). Must run before the default-workspace fallback rewrites
    the target.
    """
    if (
        getattr(args, "command", "") == "review-memory"
        and getattr(args, "review_all", False)
        and getattr(args, "identifier", None)
        and getattr(args, "target", ".") == "."
    ):
        args.target = args.identifier
        args.identifier = None
    # `lnk approve ~/link` lists what is waiting in that workspace: a lone
    # positional that names a directory is the target, not a request id.
    if (
        getattr(args, "command", "") == "approve"
        and getattr(args, "request", None)
        and getattr(args, "target", ".") == "."
        and Path(str(args.request)).expanduser().is_dir()
    ):
        args.target = args.request
        args.request = None


def _apply_default_workspace(args) -> None:
    if getattr(args, "command", "") not in _WORKSPACE_COMMANDS:
        return
    if getattr(args, "target", None) != ".":
        return
    if _is_link_workspace(Path.cwd()):
        return
    workspace = _default_workspace()
    if (workspace / "wiki").exists():
        args.target = str(workspace)
        print(
            f"Workspace: {workspace} (no Link wiki in the current directory; "
            "pass a path or set LINK_WORKSPACE to change)",
            file=sys.stderr,
        )


def main(argv: list[str] | None = None) -> int:
    # Short-lived CLI: prefer the instant-load semantic tier so interactive
    # commands never pay a multi-second model load. Explicit provider wins;
    # the MCP server (its own entry point) still prefers the quality tier.
    os.environ.setdefault("LINK_SEMANTIC_SURFACE", "cli")
    # A bare `lnk` is most people's first keystroke — greet, don't error.
    effective_argv = sys.argv[1:] if argv is None else argv
    _core_printable_streams()
    if not effective_argv:
        _print_text("\n".join([
            "Link — local, source-backed memory for AI agents.",
            "",
            "  lnk proof     see cross-agent memory work (~1 second, throwaway)",
            "  lnk try       build a full demo wiki you can explore",
            "  lnk setup     make it yours: wire every agent it finds, one command",
            "  lnk status    is my workspace healthy?",
            "  lnk --help    everything else, grouped by task",
            "",
            "Docs: https://gowtham0992.github.io/link/",
        ]))
        return 0
    parser = _core_build_cli_parser(
        default_demo_dir=DEFAULT_DEMO_DIR, default_proof_dir=DEFAULT_PROOF_DIR, prog=_cli_program_name(),
    )
    args = parser.parse_args(argv)
    _normalize_review_all_args(args)
    _apply_default_workspace(args)
    _configure_link_command_display()
    try:
        code = _core_dispatch_cli_command(args, {
            "init": init_wiki,
            "serve": serve_wiki,
            "demo": create_demo,
            "try": try_link,
            "proof": proof,
            "onboard": onboard,
            "setup": setup,
            "sync": sync,
            "digest": digest,
            "handoff": handoff,
            "handoffs": handoffs,
            "import": import_memory,
            "seed": seed_project,
            "welcome": welcome,
            "prompts": starter_prompts,
            "status": status,
            "health": health,
            "operations": operations,
            "backup": backup,
            "restore-backup": restore_backup,
            "compliance-export": compliance_export,
            "team-sync": team_sync,
            "share": share,
            "snapshot": snapshot,
            "doctor": doctor,
            "migrate": migrate,
            "validate": validate,
            "ingest": structured_ingest,
            "ingest-status": ingest_status,
            "import-obsidian": import_obsidian,
            "remember": remember,
            "propose-memories": propose_memories,
            "suggest": suggest,
            "capture-session": capture_session,
            "session-end": session_end,
            "capture-inbox": capture_inbox,
            "accept-capture": accept_capture,
            "redact-capture": redact_capture,
            "delete-capture": delete_capture,
            "dedup-captures": dedup_captures,
            "update-memory": update_memory,
            "set-memory-visibility": set_memory_visibility,
            "enforce": enforce_memory,
            "approve": approve_held_call,
            "recall": recall,
            "query": query,
            "graph-summary": graph_summary,
            "benchmark": benchmark,
            "brief": brief,
            "start": start,
            "hook": run_agent_hook,
            "consolidate": consolidate,
            "recipes": recipes,
            "semantic": semantic,
            "profile": profile,
            "wins": memory_wins,
            "memory-audit": memory_audit,
            "archive-memory": archive_memory,
            "restore-memory": restore_memory,
            "forget-memory": forget_memory,
            "memory-inbox": memory_inbox,
            "memory-log": memory_log,
            "review-memory": review_memory,
            "explain-memory": explain_memory,
            "rebuild-index": rebuild_index,
            "rebuild-backlinks": rebuild_backlinks,
            "stale": stale,
            "checkup": checkup,
            "folder": folder,
            "compile": compile_memories,
            "receipt": receipt,
            "verify-mcp": verify_mcp,
            "connect": connect_mcp,
            "disconnect": disconnect_agent,
            "version": lambda: print(f"Link {LINK_VERSION}") or 0,
        })
        if code == 0 and getattr(args, "command", "") in _MEMORY_CHANGING_COMMANDS:
            _refresh_global_files(Path(str(getattr(args, "target", "."))))
        return code
    except ValueError as exc:
        parser.error(str(exc))
        return 2
    except BrokenPipeError:  # `lnk ... | head`: the reader has what it wanted
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except OSError as exc:  # a read-only folder, a full disk: say which, not a traceback
        print(f"Link could not finish: {exc.strerror or exc}{f': {exc.filename}' if exc.filename else ''}", file=sys.stderr)
        return 1
    finally:
        _core_set_link_command_override(None)


if __name__ == "__main__":
    raise SystemExit(main())
