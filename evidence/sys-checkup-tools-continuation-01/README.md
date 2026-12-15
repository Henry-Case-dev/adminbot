# SYS-CHECKUP-TOOLS-CONTINUATION-01 — checkup diagnostic tool alignment and budgeted continuation

## Identity

- Task: `SYS-CHECKUP-TOOLS-CONTINUATION-01`, owner directive §6 (`plans/owner_inputs/2026-12-15-systemic-checkup-fixes.md`).
- Branch: `fix/sys-checkup-tools-2026-12-15`.
- Base: `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48` (includes approved self-code read fix and residual limits prompt revision).
- Candidate code/tests commit: `b48bd8e596d4d5d354fc31b06888fad432a52cc2` (previous candidate `3387682fe...`; follow-up fixes included).
- Evidence HEAD: commit adding/updating this evidence directory on the same branch.
- Python: 3.12.16 (`/scratch/oc-abvenv312/bin/python`); isolated worktree; no deploy/version/workflow/AGENTS edits; no prompt edits.

## Changes

- `services/runtime_probes.py`: `REQUEST_SCOPES` now matches the closed read-scope set (adds `repo`); `allowed_request_scopes(spec)` is the single source for probe scope policy; catalog publishes `scope_values` and per-probe `request_scopes`.
- `services/diagnostic_collector.py`: collector validates scopes through `allowed_request_scopes` (chat probes still only `current_chat`); page rendering accounts for the exact continuation cursor size so the complete page fits `max_output_chars`.
- `services/tool_schemas.py`: `inspect_runtime` area/scope and flattened probe arguments are derived from the same probe registry (no separate stale copy); `read_source_code` self-research fields preserved.
- `services/tool_router.py`: catalog is paged with existing signed `d3.*` cursors instead of tail-popping; probe page overflow compacts optional bulk while preserving source metadata/page/cursors; truncated/cursor pages signal `partial`; no empty skeleton on output overflow.
- `services/evidence_bundle.py`: renderer drops oversized navigation bookkeeping before trimming real sources, retains a compact usable source and `page.next_offset`, bounds coverage metadata, and never returns an empty page when a partial source/continuation is available.
- `services/tool_loop.py`: research continuation follows top-level `next_cursor`/`probe_next_cursor`, preserves full opaque cursor tokens (no 64-char truncation), uses continuation reason in gap codes, and includes cursor token in progress signature so successive pages continue without looping.
- `tests/test_sys_checkup_tools_continuation_01.py`: 16 deterministic tests (scope/schema/catalog/ACL alignment, prompt unchanged, chat-scope denial preserved, overflow paging with cursor roundtrip, catalog pagination incl. tight 800 budget and complete final page, catalog fit fallback, CheckupService catalog consumption complete without partial gap, large bundle paging, custom oversized collector compaction, investigation continuation to completion); `tests/test_diagnostic_probes.py` scope enum expectation updated to the shared registry.

## Checks (actual results)

- New deterministic tests: **14 passed, 1 warning** (`checks/pytest-new.log`).
- Targeted related suite: **556 passed, 2 warnings** (`checks/pytest-targeted.log`), command in `commands.txt`.
- Compileall: **rc=0** (`checks/compileall.log`, `checks/compileall.exit`).
- Remaining `tests/test_tool_loop.py` + `tests/test_selfdiag_corrective_research.py` nodes on candidate: **46 passed, 4 deselected** (`checks/pytest-loop-selfdiag-remaining.log`); full files show the same 4 nodes fail (`checks/pytest-loop-selfdiag-full.log`), and those 4 fail identically on unmodified base archive (`checks/pytest-base-unrelated-failures.log`); no new failures.
- Follow-up blocking fix: complete catalog page (`next_offset == total_probes`, no `next_cursor`) now has `truncated: false`, final signal `partial: false`, no incomplete research gap, and CheckupService research completes; earlier pages retain `next_cursor`/`truncated: true`. Edge env minimum `SELF_DIAG_PROBE_MAX_OUTPUT_CHARS=800` returns bounded pages via `_fit_catalog_page` with probes + cursor, no empty skeleton.
- Prompt pins unchanged: `CHECKUP_SYSTEM_PROMPT` sha256 `3140bb364044...`, `CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM` sha256 `ca242c5e4...`; `services/checkup_prompts.py` and `services/chat_prompts.py` untouched.

## Gaps

- Production journal/SQLite was not read: SSH auth from this isolated container failed (`Permission denied (publickey,password)`), no secrets printed and no retry loop. Root causes are confirmed from active code + deterministic reproduction tests; no production mutation/deploy.
- No live Telegram/model call is required for this internal diagnostic tool contract; full route is exercised with real `ToolRouter`, `DiagnosticCollector`, `tool_loop` and schema/catalog objects. No deployment performed.
- Production log/SQLite was not read (SSH auth unavailable in isolated container); root causes confirmed from active code and deterministic tests. No workflow task marked.
