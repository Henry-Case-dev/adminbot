# Combined audit integration review — 2.58.382 R06 + combined 23.12 audit

## Verdict

**FAIL — engineering release readiness is NOT met for candidate `release/2.58.383-audit` HEAD `2ef8b3ed71fa686b8b9e128c894cc53959bba410`.**

The merge itself preserves both the production 2.58.382 R06 closure and the
combined audit, and all combined/R06/render/UI/route probes pass. One concrete
release blocker remains: adding the two combined capabilities changes the
canonical tool surface from 32 to 34 tools and inserts them before existing
tail tools, while the canonical tool-schema tests were not synchronized. An
independent targeted old-test run shows **40 failures / 820 passed in 21
files, of which 34 failures across 20 files are directly caused by the
candidate's `render_chart`/`linked_chat` tool additions**. The integration
evidence README omitted this red test class.

Reviewed state (read-only):
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-COMBINED-INTEGRATE-2-58--1ba1ec8cd8bd-555026be`, branch `release/2.58.383-audit`;
- HEAD `2ef8b3ed71fa686b8b9e128c894cc53959bba410`, tree `635cdf7a46c1e0c84d7bcd004451ac16c41c429a`;
- parents `3e84475432b4112badcddef9ee52347bc3fad49c` (production 2.58.382 evidence, containing `1602efbe8`/R06 code `ae192a8ec`) and `3994063089304c4ef3c3d8f107cc984c8ff83e34` (combined audit PASS);
- `HEAD == origin/release/2.58.383-audit`, worktree clean; `ef156bd5`, `1602efbe8`, `ae192a8ec`, `399406308` all ancestors;
- no product edits, deploy, real Telegram/Stars, paid calls or secrets by reviewer.

## Blocking finding

### Blocker — canonical tool count/order changed without synchronizing the canonical tool tests

Source: `services/capability_catalog.py` adds `render_chart` and
`linked_chat` and registers them as

```python
chart_render,
linked_chat,
shop_request,
browser_use,
```

Consequently `services/tool_schemas.TOOL_CALLING_TOOLS` is now **34** entries
(was 32 on production 2.58.382); the two new tools occupy positions 30/31
(0-based) and shift existing tail tools `shop_service_request` and `browser`.
This violates the documented append-only canon (“new tool in the tail”,
`services/tool_schemas.py` / ADR-1020-4) and leaves existing canonical tests
red.

Independent run:
`/scratch/r05-venv312/bin/python -m pytest -q` over the 21 old tool-canon /
action-runtime files → **40 failed, 820 passed** (`tool_canon_old_tests.log`).

34 candidate-caused failures across 20 files (34 tools vs expected 32, or
tail order mismatch):
- `tests/test_tool_schemas.py` — 7;
- `tests/test_asap5_image_admin.py` — 1;
- `tests/test_mca11_tool_result_round1028.py` — 1;
- `tests/test_telegram_reactions_round1026.py` — 1 (canon assertion);
- `tests/test_decision_making_round1026.py` — 1 (canon assertion);
- `tests/test_agentic_ai_round1020.py` — 2;
- `tests/test_checkup_contract.py` — 1;
- `tests/test_mca17c_invariants_round1047.py` — 1;
- `tests/test_evol_source_reader.py` — 1;
- `tests/test_media_transcribe_tool_round1024.py` — 2;
- `tests/test_tool_download_quality_round1017.py` — 1
  (`test_tool_set_names_unchanged`);
- `tests/test_recent_history_tool_round1015.py` — 1;
- `tests/test_lp12b_social_selection.py` — 1;
- `tests/test_mca15_chat_statistics_round1028.py` — 2;
- `tests/test_memory_lookup_round1026.py` — 3;
- `tests/test_mca19_block_g_round1043.py` — 2;
- `tests/test_tool_chains_round1026.py` — 3;
- `tests/test_lp11c_topic_consumers.py` — 1;
- `tests/test_image_context_memory_round1026.py` — 1 (canon assertion);
- `tests/test_action_runtime_media.py` — 1.

Representative failures:
- `test_tool_schemas.py::TestToolSchemas::test_twelve_tools_in_expected_order`
  — index 30 `'render_chart' != 'shop_service_request'`, left has 2 extra;
- `test_tool_schemas.py::TestToolSchemas::test_canon_unchanged_by_action_runtime_contract`
  — `34 == 32`;
- `test_evol_source_reader.py::TestToolCanon::test_canon_is_16_and_new_tool_is_last`
  — `34 == 32`;
- `test_action_runtime_media.py::test_edit_image_references_optional_and_canon_19`
  — `34 == 32`;
- `test_agentic_ai_round1020.py::TestToolSchemasEnCanon::test_names_order_and_required_unchanged`
  — same index 30 order mismatch.

Required correction before release acceptance: append the two new tools at the
canonical tail (preserving the existing 32-entry order) and synchronize the
canonical count/order/capability tests meaningfully (or implement the canonical
contract explicitly without leaving old tests red), then rerun the affected
tests. No fix was made by this reviewer.

## Verified PASS portions

### Merge / conflict resolutions and preservation
- `git diff HEAD^1..HEAD` has 66 files (no lost combined files); merge parents
  and ancestry verified.
- `handlers/search.py`: combined `_delegate_full_goal_to_direct` /
  `run_fast_search` and R06 `_speak_template` `ProtectedText` both present.
- `services/direct_chat_service.py`: R06 `ProtectedText` wrappers / `task_id`
  and combined search gate/fast-search call both present.
- `services/managed_directives.py`: combined event content/indefinite/thread
  fields and R06 proactive `task_id="direct.writer"` preserved.
- `handlers/shop_panel.py`: decorator is on real `shop_panel_callback`
  (`sp:` filter), `_handle_pick_session` has no decorator and is reached from
  `action.kind == "pick"`; regression tests pass.
- `tests/support/vote_simulation.py`: only simulator response gained
  `receiver_user`/`message_thread_id`; production
  `shop_window_delivery._ephemeral_response_check` remains strict.
- R06 owner-input file has identical blob `c94674227302357b774b4dc809060c3aa428b549`
  in both parents and HEAD; plans/addendum/prompt tests preserved.
- No migration files, `services/database.py`, `manage.py` or `config/settings.py`
  changed by the merge. `build id/version` remains `2.58.382`; schema constants
  are `66/56/55`.

### Own semantic/route probes
`probe_integration_seams.py` / `probe_integration_seams.log`,
`probe_r06_search_variant.py` / `.log`, `merge_boundary_probe.log`,
`payment_authorization_probe.log`:
- Search vs Direct gate: simple explicit search is fast-path; composite
  `web_search+render_chart`, `linked_chat`, clarification, service, silent and
  non-command cases stay Direct. R06 matrix S10 O/A/B all pass with
  `search_service` called and one active role. Own custom query
  `"Бот, найди курс валюты на завтра"` through real Dispatcher/Direct returned
  `"Курс валюты на завтра: 77,77 рубля."`, one `search_service` call, role A
  exactly once, one delivered message.
- Combined real path `test_real_user_path_search_fetch_chart_delivery_provenance`
  passed; actual `ToolRouter` search→fetch→render_chart→send_media provenance
  verified; second goal/changed data changed artifact and delivered bytes.
- ProtectedText/R06: plain status exact with zero model calls; mixed protected
  negation/date status exact with zero calls; legal token `45 секунд` preserved;
  malicious invented date/unmute output rejected to exact fallback.
- Ephemeral: strict production check returns `ok` only for matching
  receiver/thread; missing/wrong receiver `wrong_receiver`, wrong topic
  `wrong_topic`, ordinary message_id `public`; simulator now returns real
  receiver/thread and classifies `ok`.
- Addressee active-history gate: left candidate no obligation → ambiguous
  (complete and incomplete); left with exact active obligation → resolved;
  current member complete → resolved, incomplete with active/wrong/no
  obligation → ambiguous; expired/stopped/paused/completed/wrong cap/chat and
  conflicting historical IDs → ambiguous.
- Chat links: directional read/transfer allowed; reverse, wrong initiator,
  wrong topic, unlinked `send_message`/`send_media`/`shop_service_request`
  denied; revoke stops next send; expiry `link_expired`; unavailable bot target
  denied; API paths `/chat_links` + `/chat_links/{link_id}/revoke` mounted and
  both-admin/no-leak/UI rendered tests pass.
- Event ingress/directives: duplicate `chat_member` registration dedupes to 1;
  drain persists canonical membership row (`status=member`, `state=processed`,
  attempts 0); indefinite directive expires_at NULL; album media group dedupes
  to one event key and stores thread/time; early event ignored.
- Delete rules: indefinite delete rule expires_at 0; two rules on one message
  produce one physical delete with both seen counts incremented; 429/RetryAfter
  keeps rule active and retries after cooldown; failure classification tested.
- TypedOutputs/chart/delivery: no-selector returns `invalid_dependency`, explicit
  index/ref selectors and ordered set work; real ToolRouter `render_chart`
  (payment none, external_read) → `send_media` delivered two PNGs whose bytes
  match disk and change with data.
- Payment/auth: autonomous paid `generate_image`/`edit_image` and
  `send_media`/`linked_chat`/`shop_service_request` denied `no_user_turn`;
  `render_chart` free read allowed; explicit user turn follows user quota;
  forged `authorized_target_chat_id` argument did not grant foreign link.
- Directives/tasks smoke: `test_managed_directives.py`,
  `test_shop_task_event_context_01.py`,
  `test_shop_task_plan_contract_2026_12_12.py` — **66 passed**.

### Independent test execution (raw logs in this directory)
- Combined audit new/old/UI suites (10 files): **358 passed** (`combined_suite.log`).
- R06 focused closure suite (15 files incl. E1–E3 / all-replies): **614 passed**
  (`r06_focused.log`).
- R06 matrix: **73 IDs / 231 variant runs, 231 passed, 0 failed**
  (`r06_matrix.log`, `r06-scenarios/scenario-results.*`).
- R06 baseline comparison: **7/7 baseline probes fixed, 0 candidate failures**
  (`baseline_compare.log`).
- E1–E3 isolated: **5 passed** (`e1_e2_e3.log`).
- JS: `node --check web/app.js` and 4 JS tests OK (`js_compile_checks.log`);
  `py_compile` all 56 changed Python files OK; `git diff --check` clean.
- Probes: `probe_integration_seams.log`, `probe_r06_search_variant.log`,
  `payment_authorization_probe.log`, `merge_boundary_probe.log`.

### Reported baseline failures and attribution
- Reported in integration README and independently reproduced/verified as
  base/unrelated: `test_selfdiag_corrective_research.py` 3 failures (unchanged
  test doubles missing `preserve`), `test_vmq_mem_slice_b.py` 1 baseline VMQ
  failure, `test_cfg03_param_audit.py` 4 baseline param-audit failures,
  Playwright scroll tests 2 errors from missing
  `chromium_headless_shell-1260` (`playwright_scroll_env.log`; local Chromium UI
  path passed). These are not merge regressions.
- In the expanded old-test run, 6 additional failures are outside the candidate
  tool-canon contract (3 `Settings` field-count assertions, unchanged
  `test_action_runtime_authorization.py::test_only_known_tools_declare_chat_scope_claims`
  on pre-existing `read_source_code`, and 2 unchanged `test_tool_download_quality_round1017.py`
  download-gate callback assertions). They are not counted in the 34
  candidate-induced blocker above.

## Residual / evidence notes

- Live real Telegram/Stars/paid generation/real product LLM and live TMA client
  were not run (not available/authorized for this review); R06 behavioral
  72-sample remains `blocked_no_product_llm`. Deterministic simulator/local
  Chromium/route proofs are complete for the reviewed seams.
- Schema version constants remain `66/56/55` with no migration diff, but note
  that combined code creates `chat_context_links` and `telegram_event_ingress`
  via runtime `ensure_schema` outside the migration counter; this is existing
  combined-audit design, not introduced by the merge.
- No owner Personality Core/Style/Expression, owner prompts, settings or PERMsoc
  files changed relative production base. The combined audit intentionally
  updated the technical `shop.task_plan`/`shop.moderation.intent` prompt
  labels/seals and `FACTORY_SET_SHA256_12` to `7a703acc0b6b`; prompt
  versioning/seal tests pass.

## Raw files

- `REVIEW.md` — this review.
- `combined_suite.log`, `r06_focused.log`, `e1_e2_e3.log`,
  `r06_matrix.log`, `r06-scenarios/`, `baseline_compare.log`,
  `directives_tasks_smoke.log`, `smoke.log`.
- `tool_canon_old_tests.log` — 40 failed / 820 passed in expanded old canon run.
- `js_compile_checks.log`, `branch_version_checks.log`,
  `playwright_scroll_env.log`.
- `probe_integration_seams.py` + `.log`, `probe_r06_search_variant.py` + `.log`,
  `payment_authorization_probe.log`, `merge_boundary_probe.log`.
