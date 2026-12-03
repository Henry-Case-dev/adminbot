# SHOP-DYNAMIC-PANEL-01 (Wave 3) — independent review r1

Status: **NEEDS_FIXES** — one blocking history/terminal-state contract defect.
Read-only product review; only this evidence file was added. No product edit,
push, deploy, SSH, or real Stars.

## Exact candidate

- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-DYNAMIC-PANEL-01-e82f6f03cf64-ee830631`
- Branch tip / evidence commit: `c84d1de7979674e49d26423e5d7adfda2fc251e5`
- Tip tree: `33ddf9c98888a40a03aea061c08f01ebc3170845`
- Product commit reviewed: `4c065dcbfa3227eea0d455d9e7d418df053f6ec7`
- Product tree: `fb7e3d25f556083e3cc192cae17b4431fc08e404`
- Base: `fd0e8465a9ef738fee97a909a9187e3b9797e593` (2.58.299)
- `git diff --stat 4c065dcbf..HEAD` = only
  `plans/features/shop-dynamic-panel-01/evidence/implementation.md` (130 lines).
  The product tree is therefore exactly `fb7e3d25f` in the reviewed tip.
- Owner source read from the owner checkout:
  `C:\Code\Python\adminbot\plans\owner_inputs\2026-12-04-dynamic-shop-lifecycle-auction.md`
  §2–§7, §21, and
  `plans/features/epic-living-personality/design-auction-conflict-calendar.md`.
  (Those files are not copied into the candidate; the candidate has no owner
  source copy by design.)

## Diff scope verified

`git diff --name-status fd0e8465a..4c065dcbf`:

```
M handlers/shop_panel.py
M services/shop_claims.py
M services/shop_orders.py
M services/shop_panel.py
M services/shop_store.py
M tests/test_shop_auction.py
A tests/test_shop_dynamic_panel.py
M tests/test_shop_panel.py
M tests/test_shop_ui_backend.py
```

No migration step, settings key, prompt, media file, key, web route, JS bundle
or version bump is in the diff. `APP_VERSION`/version pins are untouched.
`git diff --check` = 0; `py -3 -m compileall -q services handlers web bot.py` = 0.

## Reproduced tests

- New `tests/test_shop_dynamic_panel.py`: **7 passed**.
- Full shop set (26 `tests/test_shop_*.py` files): **613 passed, 4 failed**.
- The 4 failures are exactly the builder's list and are **base-identical** on a
  detached `fd0e8465a` worktree (temporary worktree removed cleanly after the
  run):
  - `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
  - `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
  - `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
  - `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`
  All four fail with `grant_unavailable` on the base too; no new failure exists.

## Claim-release safety (CRITICAL change in services/shop_orders.py)

Runtime path verified:

`sp:oc:<order>` → `_handle_stop_active_session` → `_effect_cancel(order)` →
only if that returns true → `orders.cancel_active_session(...)` → order CAS
commit → `_release_claims_for_order(...)` releasing `held`/`pending` rows by
holder order id with a revision/state CAS.

Independent real-store reproduction (SQLite shop/claim schema, real
`OrderService`, real partial unique index, real handler, stub effect failure):

- While the old claim is `held`, a second exclusive claim for the same
  resource raises `ExclusiveClaimHeld`; a second holder cannot exist before
  release.
- With effect cancel returning false, the handler reports
  `"Не удалось остановить действие…"` and the claim stays `held` revision 1.
  Release is therefore gated behind confirmed effect cancellation.
- With effect cancel returning true, the claim becomes `released` revision 2,
  reason `buyer_cancelled_active_session`; a new exclusive holder can then be
  inserted; a repeat stop is a no-op and does not touch the new holder
  (old row stays released revision 2).
- Unrelated protected `pending` vote claim on another resource stays
  `pending/protected`.
- Ledger entry count for the stopped order and its `financial_state` are
  unchanged (free personality: `zero_price`); no refund/payment side effect.
- Actual `PersonalityEffect.cancel` returns true only with the overlay cleared
  and directive terminal; `TaskEffect.cancel` returns true only with the
  directive cancelled/terminal or the grant revoked. The single effect seam is
  unchanged; the claim release is after that confirmation.
- Residual note: `_release_claims_for_order` would release a `pending` claim
  owned by the same order. It is currently unreachable for vote/moderation
  orders: `cancel_active_session` is called only for delivered
  personality/task effects, and vote/moderation products are not in
  `EFFECT_SESSION_PRODUCTS`. The vote lifecycle owns pending rows. This must
  remain true if a future caller invokes `cancel_active_session` on a vote
  order.

Conclusion on the critical change: the claim release does not break the
auction/conflict invariants checked here, is CAS/idempotent, stays on the safe
claim-until-expiry path on failure, and creates no financial side effect.

## Blocking finding

### R1-F1 — History omits replaced services and misclassifies terminal effect sessions

Expected (owner §6; builder evidence "history includes completed, cancelled,
replaced, refunded, failed"):

- A replaced service appears in `sp:hist` immediately as
  `Заменена новой услугой`, distinct from `Выполнено`/`Отменено`.
- A delivered personality/task whose confirmed live effect is gone is terminal
  in history even if the original quote term has not elapsed.
- `Выполнено` is never shown for a service that was actually replaced.

Actual:

- `services/shop_panel.history_entries` classifies a delivered order with
  `_terminal_status`. For a delivered order not in `live_order_ids` and not
  `active_session_cancelled`, it returns `not is_active(order)`, i.e. it trusts
  the original quote term, and it receives no claim/holder/replacement input.
  A replacement releases the old claim but does not change the old order's
  status or `failure_reason`.
- Real-store repro (30-day free personality replaced by a new holder):
  - Main panel `Недавно завершено`: `↺ 🧠 Личность — Вы · Заменена новой услугой`.
  - `sp:hist` at the same moment: `Завершённых действий пока нет.`
  - After `+31 days`: history shows the old order as `Выполнено`, not
    `Заменена новой услугой`.
- Related same-root repro: a delivered personality with no confirmed live
  effect and a still-running quote term appears in `Недавно завершено` with
  status `Действует до …` and is absent from history.

Impact: the required public history is incomplete and, after the term, false.
`Выполнено` is exactly the status owner §6 forbids for a service that was
replaced. Tests cover only a completed-expired order and cancelled orders;
there is no replaced-order or early-terminal test.

Required correction: history must receive the confirmed live-effect/claim
holder state (or an equivalent terminal/replacement signal), treat a displaced
slot order as terminal at replacement time, and render a distinct
replacement/cancel/fail/completion status. Add a real-store regression test for
a replaced old order (term still running, and after term).

## Non-blocking findings (backlog; not part of this veto alone)

- **R1-N1 — product cards reuse the truncated main-panel sample.**
  `_load_live` calls `live_state` with default `limit=8` / `recent_limit=5`;
  `_product_state_lines` searches only those truncated tuples. With 8 active
  tasks plus one active personality, `live.total_active=9`, `live.active` omits
  the personality and its card state line is empty. Normal single-service and
  conflict-covered slot paths are correct; fix the per-product read model so
  card state is not limited by the main-panel sample.
- **R1-N2 — global avatar bought in another chat is absent from the main
  active list/history.** `_chat_orders` filters by this chat only, while the
  avatar product card correctly shows the global `Offer.conflict` holder. A
  chat B main panel says `Сейчас нет активных услуг` while a global avatar is
  active. Card surface still exposes it and warns about global scope.
- **R1-N3 — latent `list_by_chat(statuses=...)` precedence bug.**
  `WHERE chat_id=? OR origin_chat_id=? AND status IN (...)` applies the status
  filter only to the origin branch. No caller currently passes `statuses`
  (`_chat_orders` passes none), so runtime is unaffected today.
- **R1-N4 — free state is implicit.** A free product card shows tariffs/buy
  buttons but no explicit `Свободно` line; the owner §4 state list names it.
  The tested "back to free" behavior is otherwise correct.

## Live/UI evidence gap

The changed surfaces are native Telegram text/inline keyboard; no web route, JS
or CSS changed. Playwright/Browser Use rendered inspection of a browser page is
therefore not applicable. A live Telegram rendering check would require
deploying this candidate, which this review scope forbids; the text/HTML and
keyboard contracts are exercised through the real handler with real stores.
This is the honest remaining evidence gap, not a claim that the live client was
observed.

## Verdict

**NEEDS_FIXES** — R1-F1 is an in-scope §6 contract defect: replaced/early
terminal services are missing from history and can later be shown as
`Выполнено`. Claim release, price/conflict rendering and the new panel states
otherwise reproduce correctly.
