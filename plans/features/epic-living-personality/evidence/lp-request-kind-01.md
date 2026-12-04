# LP-REQUEST-KIND-01 — plan-level request category (r2, review 518ec14e)

Base: `9c4caa67e` (2.58.308). r1 candidate: `fe32ecda` (NEEDS_FIXES).
Branch: `feat/lp-request-kind-01`.

## Contract implemented (B.5 / D: P1, P2, P6a, P6b, P6c, P6d)

* **P1** `services/direct_l1.py`: `L1Plan` gained
  `request_kind` (`ordinary | deferred_self | managed_service | admin_action |
  disallowed`), `request_kind_source` (`llm | default | degraded`),
  `service_id`, `service_params {description, duration_seconds}` and a frozen
  `ServiceParams`. `normalize_l1_plan` validates the enum and `service_id`
  against the new `services.shop_catalog.NATURAL_PRODUCTS` (single source of
  truth). Missing category → `ordinary` (backward compatible). Explicit bad
  value, unknown `service_id`, or service fields without a category → `ordinary`
  + `degraded` marker. Only description/duration are kept; price/order/grant/
  chat/user fields are dropped.
* **P2** `services/chat_prompts.py`: the L1 canon schema gained
  `request_kind`/`service_id`/`service_params` and one rules paragraph
  (category, paid vs free, no user reminder capability, `needs_clarification`
  for ambiguity). New snapshot `PREV_DIRECT_L1_PLANNER_SC14`; migration ladder
  forward/backward updated (`services/prompt_migrations.py`). No phrase lists.
* **P6a** `handlers/shop_panel.py`: `try_natural_purchase` split into
  `try_pending_session` (pre-L1, state only) and `execute_service_request(plan,
  message)` (post-L1 structural input). Behaviour preserved (same durable
  intake/session/preview/catalog).
* **P6b** `services/direct_chat_service.py`: pre-L1 calls only
  `pending_session`; after L1, `request_kind == managed_service` with
  `source in (llm, repair)` calls `service_request`, marks the turn replied and
  returns (Writer not called). Degraded category sends one deterministic honest
  clarification and returns (no Writer guess, no charge). Initiative plans with
  `managed_service` are ignored/logged `service_request_ignored_autonomous`.
* **P6c/P6d** the legacy pre-L1 semantic detector is deleted:
  `services/shop_natural_purchase.py`, its `shop.natural_purchase.intent`
  prompt block, label and seal are gone. `bot.py` DI passes the two new hooks.
  Tests rewritten to the structural plan; no coverage deleted.

## Prompt seals/pins (recomputed honestly)

* `direct.base.l1_planner`: label `l1-planner-request-kind`.
* L1 seal: `1d3fac099fb2` (`SC14`) → **`d91e0d8acb37`** (audit §3 semantic
  boundary included).
* `shop.natural_purchase.intent` block removed.
* `FACTORY_SET_SHA256_12`: `9cd2d709523d` (r1) → **`12e68f3cd6d4`**;
  `factory_set_fingerprint()` matches and `seal_integrity() == {}`.
* `test_grep_audit_counts_are_stable`: files 370 → 369 (prompt candidates
  86/84 unchanged: one detector constant removed, one L1 reassignment added).

## RED before the fix (r1 `fe32ecda`, probe)

```
B1 L1Plan.request_kind: False
B1 L1Plan.service_id: False
B1 canon_request_kind_schema: False
B2 unknown_category_detected (no clarification if False): False
```
The r1 review probe also reproduced: unknown category → 3 LLM calls, 0 shop
messages, 0 invoices, 0 orders. r1's own category tests were RED on base
(`6 failed, 2 passed`) but the category never reached the plan.

## GREEN after the fix

* `tests/test_shop_natural_purchase.py`: **23 passed** (plan normalization,
  replan stability, managed order-on-confirm, free task incl. explicit NULL
  price, admin bypass, image pack, moderation intake, edit/cancel, binding,
  Direct short-circuit both directions, degraded clarification without Writer,
  restart draft, initiative guard).
* `tests/test_shop_natural_purchase.py` + `test_shop_release_258298.py`:
  **30 passed**.
* Prompt/canon suites (p0_prompts_core, expression_isolation, evol018,
  soul1_core_registry_api, prompt_migrations, lp12b, p0_goal_media,
  post_asap5_w1/w2, speech_p0, asap_fc_voice, asap_speech_r3b,
  direct_l1_l1d, evol_evidence_routing, evol_w17, asap2 minus its pre-existing
  `test_24`): **351 passed, 1 deselected**.
* Shop/Direct suites (shop_natural_purchase, shop_release_258298,
  shop_panel, direct_chat, plan_delivery_shape, prod_exec_followup,
  shop_panel_lifecycle_58, ur_turn_engine): **307 passed**.

## Honest gaps / pre-existing (verified on `fe32ecda` with a clean stash)

* `tests/test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`
  — fails on r1/base too (fixed 140-token L1 window vs. existing prompt size).
* `tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`
  — fails on r1/base too.
* `tests/test_shop_personality_task_effects.py` — 23 failures on r1/base
  (`claim schema unavailable; legacy slot path`, grant_id None): environment/DB
  drift, not caused by this change.
* `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  — pre-existing stale `internal.lore.init` pointer (`lore_worker.py:709`).
* Live Telegram E2E was not run; the semantic choice itself remains the model's
  and is exercised by controlled plans, not by live phrasing.

## Owner audit 2026-12-05 §3/§4 — mapping to this unit

**Closed by LP-REQUEST-KIND-01:**
* §3.1 semantic boundary: the L1 category canon now states explicitly that
  deferred/periodic/duration alone is **not** a paid criterion. Ordinary/free:
  one-off reminder, one-off addressed congratulation (incl. deferred to a
  moment), search, history analysis, link collection, one-off image request
  under existing tool gates. Paid shop: prolonged behaviour control, regular
  publication to the shared chat, systematic intervention in participants'
  communication, temporary personality, admin action, image-pack purchase. The
  decision stays a model decision in `request_kind`; no keyword/list/regex and
  no separate handler was added.
* §3.2 NULL/unset price on an implemented available service = free launch:
  `shop_catalog.effective` already normalizes `PriceState.MISSING` to a
  configured `0` (SHOP-PRICE-FREE-SEMANTICS-01); the free order goes through
  the **same** durable order/queue/directive executor as a paid one with
  `zero_price` authorization. Deterministic test added for explicit
  `price_xtr = None` and empty/0 config.
* §4 duplicate classifier: the separate `shop_natural_purchase` LLM classifier
  (and its prompt block) is **removed**; `request_kind` is emitted by the one
  existing L1 planner. No second classifier is created. The old
  `deadline=8.0/max_attempts=1` budget disappears with that module.

**Handed off (not duplicated here):**
* §3.3 natural persona reaction to a paid request (own voice + shop offer +
  clear way to order, not a canned line): **LP-SHOP-REACTION-01** (on review).
  This unit keeps the existing server preview; it does not implement the
  persona line.
* §3.2 "single execution mechanism with differing authority" beyond the shop
  task path (e.g. free user reminder/timer capability) is a separate
  `request_kind` decision and product gap; here reminder requests are
  `ordinary` with an honest answer, never paid.
* §4 remaining budgets (`shop_moderation_intent` deadline/attempts,
  `shop_task_plan` vs `L1_MAX_CALLS_PER_LEG`): **LLM-BUDGET-BASIS-01**.
* §1 model aliases: **MODEL-PROBE-ALIAS-01**.
* §2 adaptive voting: **LP-VOTING-***.

