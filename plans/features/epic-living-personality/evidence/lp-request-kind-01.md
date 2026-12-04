# LP-REQUEST-KIND-01 — free ordinary work vs paid managed service

Base: `9c4caa67e` (2.58.308). Branch: `feat/lp-request-kind-01`.

## Actual routing path (found, not assumed)

`services/direct_chat_service.DirectChatService.handle` runs the shop hook
`natural_purchase` **before** the L1 plan, so the L1 planner/validator is *not*
in the shop-routing path (L1 has no shop capability). The real decision point
is the model's structured detection object in
`services/shop_natural_purchase.detect_purchase`, consumed by
`handlers/shop_panel.try_natural_purchase`. Prices/grants/orders stay in the
existing shop service/catalog; nothing was moved.

## Change

* `services/shop_natural_purchase.py`: the existing structured detection object
  gains `request_kind` (closed enum `ordinary_task | deferred_self |
  managed_service`). `parse_detection` treats only `managed_service` (plus the
  existing `purchase=true`, `explicit=true`, `confidence=high` gates) as a
  purchase. `ordinary_task` / `deferred_self` / missing / unknown →
  `None` (fail-closed, no payment).
* `handlers/shop_panel.try_natural_purchase`: re-checks
  `request_kind == managed_service` at the execution layer.
* Prompt text updated; factory label/seal bumped
  (`shop-natural-purchase-intent-02`, seal `735d50f99ecc`); set pin
  `2ab692443855` → `9cd2d709523d` (only this canon changed).

No dictionaries/regexes/phrase lists: the category is the model's semantic
decision; code only validates the closed set and routes.

## RED on base (source unchanged, new tests)

`pytest tests/test_shop_natural_purchase.py -k "request_kind or ordinary_reminder or unknown_category or managed_service_without or managed_service_still"`
→ **6 failed, 2 passed, 5.55 s**. Base ignored `request_kind`: an ordinary
reminder (`deferred_self`) and an unknown category both produced a paid
checkout (`assert True is False`).

## GREEN after change

* Same selection → all pass.
* `tests/test_shop_natural_purchase.py` → **26 passed, 7.01 s**.
* `test_shop_natural_purchase + test_shop_release_258298 + test_p0_prompts_core
  + test_expression_isolation_followup + test_evol018_prompt_audit +
  test_soul1_core_registry_api` → **68 passed, 9.27 s**.

## Honest gaps / pre-existing

* `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  fails on base too: `internal.lore.init` points at `lore_worker.py:709`, which
  already contains `auto_lore = ...` at HEAD; unrelated to this task and not
  touched here.
* Live Telegram E2E was not run for this unit; the contract is covered by the
  controllable semantic model + real shop service/DB. The model's semantic
  classification quality is only as good as the prompt; code does not
  second-guess it with word lists.
