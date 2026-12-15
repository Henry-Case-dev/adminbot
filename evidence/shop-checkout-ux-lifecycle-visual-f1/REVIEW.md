# Independent review — SHOP-CHECKOUT-UX-LIFECYCLE-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84999b26ffeukXKf5nceJjZfX` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-shop-ux` at visual/evidence HEAD
> `99b5cbf66e0e70e26d00832fe1e9565b9ec15cac`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact product candidate:** `03a96c7668faac93c9f19e7712f8e3fdf9e83ad5`
(tree `69e0e0ccde165f225ffebafa24241d4a2dfa1117`, base
`a763df868eec9debe2c34aefe7c921d3be7d0616`)
**Reviewed evidence package:** `evidence/shop-checkout-ux-lifecycle-visual-f1/`
(commit `99b5cbf6`; internal worktree_head `67d517df`; product files
byte-identical to candidate)
**Recommended `review_ref`:** `evidence/shop-checkout-ux-lifecycle-visual-f1/REVIEW.md`

## Blocking findings

None.

## Verified independently (read-only code + evidence)

- **Lifecycle §4.1–4.3:** `services/shop_panel_store.py` — unified TTL 180s
  from `shop.votes.session_ttl_seconds` (`resolve_panel_session_ttl`,
  525–540), effective legacy deadline `min(expires_at, updated_at + ttl)`,
  activity extension only `touch_activity`/`touch_activity=True`, terminal
  `stage=expired`, save/activation/resume forbidden, `expire_due_drafts` skips
  `submitting/tier_resolving/checkout_choice_applying`, process-local lease
  (`begin_checkout_processing`, 900s), released in `finally`.
  `services/shop_votes.py:2384` `expire_sessions` closes only
  `collecting/preview`, not `purchasing`. `handlers/shop_panel.py:7542+` sweep
  terminates drafts, detaches windows, cancels linked intake except
  `purchasing/purchased`; stale callbacks/expired do not resurrect orders.
  Chats/topics/buyers/replies/cards isolated. Confirmed by
  `checks/new-lifecycle.txt` 23 passed, `targeted-lifecycle.txt` 287 passed
  (1 known base-identical), `shop-broad.txt` 2301 passed,
  `telegram-panel-checks.json` 17/17 and real stand.
- **Late results and in-flight:** `handlers/shop_panel.py:3010-3018` verifies
  `(token, revision)` binding and silently ignores results after
  cancel/expire/new checkout; tests
  `test_late_result_after_cancel_or_new_checkout_is_ignored_silently`,
  `test_inflight_model_call_is_protected_from_timeout_and_expires_after`,
  `test_cancel_during_model_call_ignores_late_result`;
  `direct_chat_service.py` releases lease in `finally`/unused binding.
- **Semantic unusable/clarification §4.4:** model decides
  `service_action="unusable"`/`needs_clarification`
  (`services/direct_l1.py:159,165`); server does not parse phrases;
  `handlers/shop_panel.py:1228-1279` durable `clarify_guard` keyed by question/
  stage/field closes after 3 consecutive failures without debit/order; progress/
  question change resets guard (`4199-4239`, `4821-4826`); no limits on
  substantive steps/clarifications; ordinary chat not captured
  (`_shop_panel_pending_input` and `relation=new`), confirmed deterministic and
  real-model scenarios.
- **UX §5–6:** `ProductSpec.explainer/how_to/examples/requires_prompt`
  (`services/shop_catalog.py:597-612,634-773`) used Telegram/Web/Mini App
  (`services/shop_panel.py:2085-2158,2167-2214`, `web/api/shop.py:848-905`,
  `web/app.js:34815-34888,40194-40278`, `web/index.html:18483-18586`); prices/
  tariffs/moderation terms from server catalog/resolver, no hardcode.
  Generation package no prompt field; real checkout creates `awaiting_payment`
  with `target=null`. Canonical deadline/countdown, chat/scope, «мут — Лёха»,
  truthful `presentation_status`/`replacement_aware_status`/`active_view`,
  replaced excluded Telegram Active while kept purchases/history; cancel/stop
  buttons bound `order_id` and `can_cancel/cancel_label`.
- **Visual evidence:** independent package 2092/2092 PASS, 86 PNG: Playwright
  1030/1030, Browser Use 865/865, Telegram simulator 197/197. All 7 prior
  findings closed by actual behavior; no new product defects; no page errors/
  horizontal overflow/offscreen/clipped at 1440/1280/390/320 for `/web/#/shop`
  and `/web/shop`; local stand/simulated external boundaries disclosed.
- **Tests/packaging:** new 23, web 141, targeted 287 (1 known base-identical
  `test_bot_mention_with_reply_target_uses_named_participant`), prompts 171
  (1 known base-identical
  `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`),
  broad shop 2301, JS/node/compileall OK, panel 17/17, rendered 40/12 PNG.
  SHA256SUMS 40/40 OK, real-model JSON valid, identity/README bound
  `03a96c766`. No secrets/private production data; version/AGENTS/workflow/
  production unchanged, no deploy.

## Real model / evidence honesty

- `attempt9` on `03a96c766` — honest FAIL due external provider (nano-gpt HTTP
  402/403 quota/balance, apinet 403), not reported as PASS; `attempt6` — valid
  PASS 42/42 on `9e0fd9e8`.
- Lifecycle-core files (`shop_panel_store.py`, `direct_l1.py`,
  `direct_chat_service.py`, `chat_prompts.py`, `param_catalog.py`,
  `shop_votes.py`, `shop_moderation_intake.py`, `shop_orders.py`)
  byte-identical between `9e0fd9e8` and `03a96c766`; final candidate changes are
  display/UX/Web/Telegram active/replacement-filter (plus display/UX parts in
  handlers/shop_panel.py). New lifecycle tests and visual/sim checks on exact
  candidate. Sufficient for engineering approval; exact real-model run on
  `03a96c766` remains honest external unconfirmed property (retry when provider
  available, not product defect).

## Non-blocking notes / limits

- `services/direct_l1.py:159,165,1404-1405,4777-4778`: `SERVICE_ACTION_UNUSABLE`
  added to closed set/export; parallel self-code branch also edits direct_l1 —
  merge must reconcile one line set/export. In `normalize_service_request`
  `unusable` preserved for ordinary/deferred_self (`:1404`); harmless (no
  purchase/cancel; open checkout becomes managed_service), but cleaner to limit
  to active checkout.
- Edge unobserved risk: intake branch `handlers/shop_panel.py:3985`
  `touch_activity` before model call; save after call (`4240`) without
  `touch_activity=True`; if model response >180s draft may expire after lease
  before next buyer answer. Direct branch extends after call (`3040`), repo
  scenarios did not reproduce rare case.
- Web/Mini App «Покупки» rows show detail/status/term but not chat name;
  Active and Telegram purchases/history show chat scope. If scope/chat required
  on Web purchases too — separate non-blocking gap.
- `avatar` and open voting have no stop button (`can_cancel=false`), per
  contract/existing observation, not new defect.

## Independent visual_review

Candidate `03a96c7668faac93c9f19e7712f8e3fdf9e83ad5`,
`review_ref`: `evidence/shop-checkout-ux-lifecycle-visual-f1/REVIEW.md`:
1. `Telegram-магазин: главное меню, вложенные услуги, оформление/уточнения и активные услуги` — **passed**.
2. `Web и Mini App магазин: пояснения услуг, оформление и активные услуги` — **passed**.

## Russian outcome

Кандидат `03a96c76` одобрен к контролируемой доставке: lifecycle-исправления,
stale/late results, semantic unusable, независимость участников, UX и активные
услуги подтверждены тестами/стендом/независимой визуальной проверкой 2092/2092.
Неблокирующие остатки и честный внешний пробел real-model прогона зафиксированы.
