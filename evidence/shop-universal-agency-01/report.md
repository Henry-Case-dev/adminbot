# SHOP-UNIVERSAL-AGENCY-01 — Builder F1 follow-up handoff

- Base: `8f7427c3800de72deb5bdffb41bd34d82ac287a3` (`2.58.349`)
- Branch: `feat/shop-universal-agency-2026-12-15`
- Product code / candidate commit: `e50a6cd2dff18fc6e1d1a51c9ff3a619cca85cf5`
  (tree `ce1555368f3298c51f126d4d759fad42ef986eec`)
- Scope: independent Reviewer blocker **F1** only — tool-path shop cancel must
  use the canonical stop seam, not the start/preview checkout entrypoint. No
  version, workflow DB, deployment or production changes.

## F1 fix

- `services/universal_capabilities.py::shop_service_request` now selects
  `handlers.shop_service_cancel.execute_service_request` when
  `service_action="cancel"` (same validated `L1Plan` and trusted adapter), while
  `start` keeps the existing `handlers.shop_panel.execute_service_request`
  checkout path.
- Cancel actions no longer require `service_params`/query text (so a cancel of
  any canonical product proceeds to the honest stop seam); cancel emits no
  checkout summary and never opens a draft.
- Canonical `handlers.shop_service_cancel.cancel_active_service` therefore owns
  ownership/activity checks and the existing effect stop contract for
  personality/task/moderation; inactive or non-session avatar,
  personality_vote and image_generation requests return the honest
  «Сейчас нечего останавливать…» reply with no draft, order, invoice, vote or
  effect.
- Preserved start/preview/confirm behavior and direct-L1 cancel binding path
  untouched.

## Tests added (router and adaptive tool route)

In `tests/test_shop_universal_agency_01_followup.py`:
- `test_f1_tool_cancel_non_session_products_never_start_checkout` —
  `router.dispatch("shop_service_request", {"service_id": ..., "service_action": "cancel"})`
  for `avatar`, `personality_vote`, `image_generation`: handled honest refusal,
  no panel draft, order, invoice, queue job or effect.
- `test_f1_tool_cancel_active_service_uses_canonical_effect` — actual router
  dispatch cancel for active delivered `personality`, `task`, `moderation`:
  canonical fake effect receives ownership/action args, order becomes
  cancelled/active false, no new order/invoice/job/draft.
- `test_f1_tool_cancel_respects_ownership` — another buyer's active service is
  untouched and gets honest «нет» response.
- `test_f1_adaptive_tool_route_cancel_uses_canonical_seam` — real
  `run_tool_phase` (adaptive orchestrator → ToolRouter) route: inactive avatar
  cancel yields honest refusal/no checkout; active personality cancel stops via
  canonical effect with no new checkout.
- Existing cancel/start tests remain green and were not weakened.

## Verification (exact results)

- Updated targeted suite (13 files: universal/shop/cancel/panel/intake/avatar/
  prompt/source-reader): **543 passed** (`b6-pytest-targeted.txt`).
- Broad related sweep (30 files across shop/avatar/moderation/media/direct/
  prompt/simulator contracts): **1084 passed** (`broad-related-pytest.txt`).
- Base-identical retest (6 related files): **269 passed, 7 failed**, exactly the
  previously recorded pre-existing failures (3 checkup telemetry fake signature,
  2 `no_progress` call-count pins, 2 catalog count pins) — raw log
  `base-identical-retest.txt`; no candidate-only failures.
- Real-model B6 simulator rerun on F1 candidate: **17/17 PASS**
  (`b6-model-run.json`, `b6-identity.json`, `product_code_version=2.58.349`).
  The first batch had one stochastic `parameters_write` failure (model emitted
  `request_kind="admin_action"` and the moderation parser asked a clarification
  instead of calling `set_parameter`); raw failed batch is retained as
  `b6-model-run-attempt2-failed-a.json`, and the same case was retried
  unchanged and passed (`out-pw` recorded in command/identity). The second
  batch was re-run after stopping an orphaned process from an interrupted
  shell and passed 8/8; no failure is hidden.
- Previous follow-up evidence (`b6-model-run-attempt1.json`, prior candidate
  runs) remains in Git history.

## Evidence / honest gaps

- All evidence paths under `evidence/shop-universal-agency-01/` are tracked
  non-ignored files; raw results, identity/SHA, commands, pytest logs and failed
  batch are retained.
- No rendered browser/UI surface changed; existing canonical Telegram views and
  texts were reused (only backend routing/schema/tests changed), so no
  screenshot acceptance applies.
- No live Telegram E2E, real Stars payment or production deployment was run by
  Builder; B6 uses the real product handlers/router/stores/LLM with virtual
  Telegram/Stars/HTTP media boundaries. Independent Reviewer live acceptance
  remains separate.
