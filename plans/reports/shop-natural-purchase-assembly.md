# SHOP-NATURAL-PURCHASE-01 — assembly evidence

**Status:** product implemented on branch `shop-natural-purchase`, not pushed/deployed.

- Base: `0c71bf462` (production 2.58.297, schema v57), tree `373cd1a5fa85b5ad4d107b55e1af425ac25276c9`.
- Product commit: `87eb9f477` (`feat(shop): semantic purchase initiation in ordinary dialogue`), tree `5c38823bc30725f62ac0a314ae9b30aadabd3d65`.
- Evidence commit: this docs commit (separate, per assignment).
- Worktree: isolated `WorkspaceData/worktrees/.../shop-natural-purchase-...`; no changes to other lanes.
- Deploy target untouched; no push, no restart, no real Stars.

## 1. What is delivered

An ordinary addressed message can now start the existing shop checkout when it
semantically asks for an approved managed/paid capability:

| Request type | Product | Missing-parameter behavior |
|---|---|---|
| temporary character/behavior change | `personality` | ask only for the term (catalog tariffs) and/or the desired character |
| lasting/delayed/recurring assignment | `task` | use the user's own wording; ask only if it is empty |
| moderation action against a participant | `moderation` | existing durable intake asks only for a real reply target / term |
| explicit top-up of image generations | `image_generation` | pack size/price from the catalog; no prompt required |

The offer is sent as a **reply to the source message**, shows action/target/
term/price/conditions, and allows confirm / edit / cancel. Nothing is charged or
executed before the confirm button. Confirm goes through the existing
`ShopPaymentService.start_purchase` → quote → invoice/free authorization →
existing grant/ledger/`task_jobs` execution worker. There is no second payment,
checkout, ledger or scheduler path.

Ordinary questions, search, analysis, translation, one-off image generation,
tool use, initiative and free conversation are **not** charged. The detector
requires the model to return `purchase=true`, `explicit=true` and
`confidence=high`; any parse/LLM failure is fail-open to the normal reply.

## 2. Changed seams

- `services/shop_natural_purchase.py` (new): closed-schema intent detector and
  parser. It returns only `product`, free-text `description`, `duration_seconds`
  and a diagnostic `reason`; it has no access to prices, orders, grants or
  execution. `enabled()` is an emergency env switch (`SHOP_NATURAL_PURCHASE_ENABLED`,
  default enabled); it is not a user flag and not a way to hide a ready feature.
- `handlers/shop_panel.py`:
  - `setup_shop_panel(service, *, llm=None)` now receives the existing LLM client;
    `reset_shop_panel_state()` also clears it.
  - `try_natural_purchase(bot, message, text)` reuses the existing
    `SessionStore`/`PanelSession`, `preview_view`, `prompt_view`, duration selection,
    confirm/edit/cancel callbacks, and the durable `ShopModerationIntake`.
  - pending-session follow-ups are consumed there, including replies to the bot's
    question, so a clarification does not fall into normal LLM generation.
- `services/shop_panel.py`:
  - `duration_choice_view(session, offers)` renders real catalog tariffs.
  - callback `sp:nd:<token>:<seconds>` (`PanelAction(kind="duration")`) sets the
    term on the same personal session; description is preserved.
- `services/direct_chat_service.py`:
  - optional `natural_purchase` hook (default `None`, old behavior unchanged);
  - called in `_handle_turn` after throttle/circuit-breaker, before media/normal
    generation; `True` consumes the turn, `False`/exception continues normally.
- `bot.py`: passes `try_natural_purchase` to `DirectChatService` and
  `_llm_client` to `setup_shop_panel`. The hook resolves the shop service at call
  time, so startup order is irrelevant; failed shop wiring leaves detection off.
- Prompt versioning: new code prompt block `shop.natural_purchase.intent`
  (`shop-natural-purchase-intent-01`, seal `73485d58f344`) declared through
  `declare_prompt`; `FACTORY_SET_SHA256_12` updated `627eb2221061` → `dd1012fccc71`;
  registry counts updated to 117 blocks / 116 with text+seal / 107 labels /
  40 `pg_key` / 77 code-only. Docs §2 and §5 updated in the same product commit.

## 3. Tests and results

Environment: repository `.venv` Python 3.12, real SQLite shop store/catalog/service,
fake Telegram bot/update/callback, controlled LLM payloads. No network, no Stars.

New contract tests — `tests/test_shop_natural_purchase.py`:
**18 passed**. Covered: strict parsing, ordinary/tool-use rejection, LLM failure
fail-open, offer in reply to the source message, no order before confirm, paid
order creation, repeated confirm without a second order/invoice, missing duration
tariff choice, missing personality description follow-up, edit/cancel, per-user
token binding, free NULL and explicit 0 price, admin bypass, image pack purchase,
normal image request not charged, moderation via the durable intake, direct-chat
short-circuit/fall-through.

Focused regression comparison vs the untouched base (`0c71bf462`):

| Suite | Base | Candidate |
|---|---|---|
| `test_shop_panel`, `test_shop_core`, `test_shop_moderation_intent`, `test_shop_moderation_intake` | 120 passed | 120 passed |
| `test_shop_personality_task_effects`, `test_action_runtime_contract`, `test_shop_release_258297` | 116 passed | 116 passed |
| `test_direct_chat`, `test_direct_chat_handlers` | 233 passed | 233 passed |
| `test_shop_enablement`, `test_shop_union_grants` | 12 passed | 12 passed |
| `test_evol018_prompt_audit`, `test_prompt_versioning_enforcement`, `test_expression_isolation_followup`, `test_p0_prompts_core` | 52 passed (evol018 alone verified on base; others unchanged) | 52 passed |
| `test_soul1_registry_completeness`, `test_prompt_field_audit` | 3 failed / 24 passed | 2 failed / 25 passed |

No new failures. The registry count pin was stale on base (expected 114/113/104/74,
actual 116/115/106/76 because 2.58.297 added two shop prompts without updating it);
the candidate updates it to the actual 117/116/107/77 and the test now passes.

`python -m compileall -q services handlers bot.py` → rc 0.

`python -m tests.routes_contract --check` fails identically on base and candidate
(lines 35-41: stale manifest around `init_data`/`get_tma_user`); no routes were
added or changed by this task. `python -c "import bot"` reaches the pre-existing
`TokenValidationError` at `bot.py:277` (no token in the environment), so it proves
the new top-level import has no cycle but cannot serve as a full boot smoke.

## 4. Pre-existing failures (not caused by this task)

1. `tests/test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
   — `direct.base.synthesizer` has no reachable admin surface. Reproduced on base.
2. `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
   — `internal.lore.init` points to `lore_worker.py:709`, which is not the constant
   line. Reproduced on base.
3. `tests/routes_contract.py --check` manifest drift (lines 35-41). Reproduced on base.

## 5. Not tested live / remaining work

- Real-model classification quality in Telegram (the tests use controlled LLM
  payloads; the strict schema is the contract, not an assertion that every real
  phrasing is classified perfectly). Live log marker: `[shop-natural] intent detected`.
- Real Telegram reply/callback round-trip (`reply_to_message_id`, `sp:nd`/`sp:c`
  buttons) in the test chat; all tests use local fakes. A live smoke is appropriate
  after review and before deploy, using the canonical test chat only.
- Real Stars payment is intentionally out of scope (`no real charges`); free/NULL/0
  and admin bypass are covered against the real order/quote/grant fake stack.
- In-memory panel sessions (existing behavior, TTL 15 min) are lost on restart; no
  order is created before confirm, so a lost offer cannot duplicate or charge.
  Moderation intents continue to use the durable `shop_checkout_sessions`.
- Latency/cost: an additional small LLM call per addressed message (deadline 8 s,
  one attempt, fail-open). If this proves noisy in live use, the emergency switch is
  `SHOP_NATURAL_PURCHASE_ENABLED=0`; the proper fix would be classification tuning,
  not permanent disabling.

## 6. Explicit non-changes

- No new Telegram command, route, Mini App surface or admin tab.
- No second checkout/payment/ledger/grant/execution path.
- No hardcoded example phrases or lexical trigger dictionaries.
- No change to existing prices, saved owner tariffs, or the meaning of NULL/0 price.
- No push, deploy, production DB/write or real Stars operation.
