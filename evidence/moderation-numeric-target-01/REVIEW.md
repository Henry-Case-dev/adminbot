# Independent review — MODERATION-NUMERIC-TARGET-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89d48f2dffelI3yZDFzr9Qtwl` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval.

## Verdict: APPROVED / READY_TO_SHIP

**Product candidate commit:** `47c75fefd3979109681add4194b9a27bd63971f2`
(identity.json recorded short `47c75fefd`; full SHA resolved by Git).
**Evidence HEAD:** `3a50734f5d882f67f3d28c6798104b2220b3369c`.
**Base:** `817b4d8bf0932ca35bd087b48c96e3e7f83b4564` (product 2.58.348).
**Recommended review_ref:** `evidence/moderation-numeric-target-01/REVIEW.md`.

## Verified in code

- Formal parser ID: `services/shop_moderation_intake.py:692-710`
  (`numeric_user_id_token`): single ASCII-digit sequence, positive ID,
  platform bound `<= 2**52`; no phrase tables/new product limits.
- Pre-L1 capture only by state: `handlers/shop_panel.py:2034-2078`;
  numeric branch requires `awaiting_description` + `ProductKey.MODERATION` +
  durable `intake_session_id` + `_session_expects_target(session)` + formal
  numeric token. Owner/chat/thread scope checked via
  `_active_session_for_message` (`:2014-2031`), `_session_thread_scope_ok`
  (`:2048`) and `session_view` with `user_id`/`chat_id`/`session_id`
  (`:1961-1968`).
- Both entrypoints use one predicate: Direct hook `try_pending_session`
  (`handlers/shop_panel.py:2284-2318`, call `:2310`), panel handler
  `_shop_panel_pending_input` (`:1837`), filter `_has_pending_session`
  (`:1022`). No broad text capture.
- Post-L1/raw user words: `services/shop_moderation_intake.py:1773`
  (`current_text` fallback `body`) and `:1884` — parse_intent gets raw current
  turn text while waiting target; numeric branch (`:1846-1880`) still resolves
  ID through canonical `resolve_explicit_identity`, not trusting number.
- Reply path, source_unavailable/ambiguous, price/vote/order/effect unchanged;
  server directory check and preview/confirm preserved.

## Tests and evidence

- `tests/test_moderation_numeric_target_plain_2026_12_14.py`: 8 tests on real
  Dispatcher/Update/Message, pending/panel/intake; fixture only at L1 boundary.
- Base `raw/base_new_tests.log.txt`: 4 failed, 4 passed; candidate
  `raw/candidate_new_tests.log.txt`: 8 passed.
- Targeted: base 6 failed/261 passed (4 new + 2 base-identical), candidate
  2 failed/265 passed; same 2 failures reproduce on base:
  `test_bot_mention_with_reply_target_uses_named_participant`,
  `test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer` — baseline
  debt, not regression.
- `test_shop_panel.py`: 53 passed; `secret-scan.txt` clean; SHA256SUMS,
  identity.json, checks.json present. Scope: only handlers/shop_panel.py,
  services/shop_moderation_intake.py, new test file; existing tests not
  weakened.

## Blocking findings

None.

## Non-blocking / honest gaps

- Real product LLM run remains UNVERIFIED: isolated `has_product_llm=False`
  (`raw/llm_env_check.txt`), honestly reflected in RESULT.md/checks.json.
  Deterministic numeric path does not call model and is covered through real
  Dispatcher; gap only natural-language semantics.
- identity.json stores short SHA `47c75fefd`; prefer full
  `47c75fefd3979109681add4194b9a27bd63971f2` for reproducibility
  (non-blocking).
- Optional hardening: numeric predicate reads `message.text` without
  forwarded/quote origin check; may give non-obvious panel path for forwarded
  number but stays within buyer's own session and requires preview/confirm.
  Non-blocking for this scope.

## UI/Visual

User texts/layout/cards unchanged; visual scope not required;
Playwright/Browser Use not applicable.

## Russian outcome

Исправление корректное и готово к поставке: обычный numeric Telegram ID от
того же покупателя в той же теме детерминированно продолжает открытое
оформление модерации до preview без reply/mention и без зависимости от
L1-перефраза; чужие пользователи, другие темы/сессии, наборы цифр и новые
запросы не перехватываются. Тесты/логи подтверждают RED→GREEN и отсутствие
регрессий; единственный честный пробел — непроверенный живой вызов реальной
LLM-модели из-за отсутствия ключа в изолированном окружении.
