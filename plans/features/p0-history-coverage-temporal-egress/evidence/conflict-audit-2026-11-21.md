# Conflict audit — P0-CORRECTIVE history coverage / temporal evidence / Telegram rendering

- Date: 2026-11-21 (local +12:00), Orchestrator read-only audit.
- Task: `p0-history-coverage-temporal-egress-01` (queue position 46, P0 owner-directed next corrective).
- Source: `plans/owner_inputs/2026-11-21-p0-history-coverage-temporal-egress.md` (exact current_task.md 14705-14800, section sha256 `a08181c2…`).

## Active writer at audit time

`mod-acl-ux-01` M4B B2:

- Branch `release/mod-acl-m4b2-2.58.225`, tip `09ef444d8`, product `db92c73ce`, base `275a1b7c`/2.58.224.
- Product/test write scope from `git diff --name-status 275a1b7c..09ef444d8`:
  - `web/app.js`, `web/index.html`, `web/static/app.css`
  - `web/api/analytics.py`, `web/api/memory_overview.py`
  - `tests/js/asap8_v63_w3_status_logs_test.js`, `tests/js/evol_glass_seam_test.js`, `tests/js/m4b_lastcall_test.js`, `tests/js/m4b_observer_test.js`, `tests/js/round1025_f6_analytics_memory_test.js`, `tests/js/soul1_w5_initiative_panel_test.js`
  - `tests/test_webapp_evol_w15_composition.py`, `tests/test_webapp_m4b_b2_api.py`
  - `tools/ui_asap8_v63_w3_status_e2e.py`
  - `plans/features/mod-acl-ux-01/evidence/m4b/b2/**`
- No uncommitted tracked product changes observed in the B2 worktree at audit time.

## Candidate write scope of the new corrective

`services/direct_chat_service.py`, `services/direct_l1.py`, `services/tool_router.py`, `services/tool_schemas.py`, `services/canonical_context.py`, `services/chat_prompts.py`, `services/telegram_send.py`, `services/mca_retrieval_context.py`, `services/database.py` (only with proven minimal read-only temporal field; no DDL without justification), history/direct/telegram tests, `tests/test_history_pages.py`, `tests/test_history_segments.py`, `tests/test_p0_history_depth_round1029.py`, and `plans/features/p0-history-coverage-temporal-egress/**`.

## Intersection

**No file overlap with the active B2 product/test scope.**

- B2 web/API files are not in the new corrective scope.
- B2 JS/webapp tests are not in the new history/direct/telegram test scope.
- `services/*` in the new scope are untouched by B2.
- The feature evidence directories are separate.

## Decision

The owner explicitly requires registration now but **code changes only after the active `mod-acl-m4b2-2.58.225` is safely completed and the production/release SHA is fixed**. This audit confirms there is no file-level conflict, but the sequencing gate remains the owner instruction, not the file audit. C (Telegram egress) may be an independent review lane after B2, provided its exact write scope remains disjoint; A/B remain the primary corrective. No code, branch, merge, cherry-pick or review of B2 was touched.
