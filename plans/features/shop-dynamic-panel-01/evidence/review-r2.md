# SHOP-DYNAMIC-PANEL-01 (Wave 3) — independent review r2 (corrective)

Status: **NEEDS_FIXES** — the R1-F1 history/terminal fix is correct in its main
cases, but the new terminal-label helper regresses a valid refund state.
Read-only product review; only this evidence file was added. No product edit,
push, deploy, SSH, or real Stars.

## Exact candidate

- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-DYNAMIC-PANEL-01-e82f6f03cf64-ee830631`
- Branch tip before this evidence commit: `ffa7bfa533527f86caa32aaf8660065e28abcc0f`
- Tip tree: `d4fe2372a106d4b11a62dad03b6ae01a2228cc68`
- Product commit: `10c615de5b1c872f739f92029c33facabf305969`
- Product tree: `7487ef837fd2472a741288bf9920cce7cb02ce35`
- Base: `fd0e8465a9ef738fee97a909a9187e3b9797e593` (2.58.299; verified ancestor)
- Previous candidate reviewed in r1: `c84d1de79` (tree `33ddf9c9`)

Product delta `c84d1de7..HEAD` is exactly the four files the Builder claims:

```
M handlers/shop_panel.py
M services/shop_panel.py
M services/shop_store.py
M tests/test_shop_dynamic_panel.py
```

plus the expected evidence docs (`implementation.md` modified, `review-r1.md`
added). `git diff --name-status fd0e8465a..10c615de` contains only shop code,
shop tests and feature evidence: no migration, settings key, prompt, media file,
key, web route, JS bundle or version change.

## R1-F1 RED/GREEN (real SQLite + real handler, not fakes)

Reverting only the three product source files to `c84d1de7` (tests kept at
HEAD) gives **4 failed, 8 passed**; restoring HEAD gives **12 passed**. The four
RED failures are the fix targets:

- `test_replaced_service_in_history_immediately_and_after_term`
- `test_delivered_effect_without_live_effect_is_terminal_before_term`
- `test_list_by_chat_status_filter_applies_to_both_branches`
- `test_product_card_state_is_not_limited_by_main_panel_sample`

The replacement test uses a real file-backed `SQLiteShopStore` with the real
claim/replacement schema, releases the old claim, inserts the new holder claim
and the durable `shop_replacements` row, and drives the real panel handler. It
asserts (a) the replaced order is in `/shop` and `sp:hist` immediately as
`Заменена новой услугой`; (b) after `+31 days` it is still replaced and never
`Выполнено`; (c) the no-live-effect delivered personality is terminal and in
history while its 1-hour quote term is still running. All pass at HEAD.

## Reverse-case checks (independent probe)

A temporary standalone probe (real store/handler, removed after use) confirmed:

- replacement state `restored` → not replaced; history honestly `Выполнено`;
- replacement state `failed` → not replaced; history honestly `Выполнено`;
- replacement states `swapped` and `applied` → both surfaces `Заменена новой
  услугой`, never `Выполнено`;
- a replacement row whose `replaced_order_id` is an unrelated order does not
  leak onto another order (it stays `Выполнено`);
- a genuinely active personality/task is still active (`Сейчас: активно`), and
  the existing completed-expired test still renders `Выполнено`.

## Claim release and read-only replacement path

- `git diff c84d1de7..HEAD -- services/shop_orders.py services/shop_claims.py`
  is empty: the claim-release-on-close logic of `cancel_active_session` /
  `_release_claims_for_order` is untouched by this delta.
- `replacements_for_replaced` → `_replacement_rows` is a `SELECT` under the
  store lock; `_replaced_orders` in the handler only calls that reader (wrapped
  so history stays readable). The handler has no `insert_replacement`,
  `INSERT`/`UPDATE`, or write helper. Reading `shop_replacements` adds no write
  path.

## `list_by_chat(statuses=...)`

`WHERE (chat_id=? OR origin_chat_id=?) AND status IN (...)` — the status filter
now applies to both branches. The new test creates a chat-scope personality and
a global-scope avatar (`chat_id=None`, `origin_chat_id=CHAT`) both
`AWAITING_PAYMENT` and proves `statuses=[DELIVERED]` returns `[]`, so the
non-matching chat-scoped order no longer leaks through the unparenthesised OR.
The independent probe also proved the origin branch matches a delivered order
with `chat_id=OTHER`/`origin_chat_id=CHAT` while excluding an awaiting one, and
excludes a `chat_id=CHAT` order with a non-matching status.

## Product card full state and R1-N2

Both card paths (`_handle_product`, `_handle_back`) call
`_load_live(..., full=True)`; `live_state` receives `limit=len(orders)` and
`recent_limit=len(orders)` so the card is not limited by the 8-active/5-recent
main-panel sample. `test_product_card_state_is_not_limited_by_main_panel_sample`
(8 live tasks + 1 live personality, `total_active=9`) passes at HEAD and is RED
without the fix. R1-N2 (global avatar bought in another chat absent from the
main list/history) is explicitly recorded in `implementation.md` as
deliberately left backlog, not claimed fixed.

## Tests and counts

- `tests/test_shop_dynamic_panel.py`: **12 passed** (5 added by this corrective,
  7 pre-existing).
- Full shop set (26 `tests/test_shop_*.py` files): **618 passed, 4 failed**.
- The 4 failures are the pre-existing `grant_unavailable` set, reproduced
  base-identical on a temporary detached `fd0e8465a` worktree (removed
  afterwards): `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
  `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`.
  No new failure.
- `py -3 -m compileall -q services handlers web bot.py` — OK.
- `git diff --check c84d1de7..HEAD` and `fd0e8465a..HEAD` — OK.

## Blocking finding

### R2-F1 — Delivered effect session with a pending refund is shown as «Выполнено»

Expected: the panel's financial-state contract (`shop_panel.status_text`) takes
precedence: a delivered order with `financial_state=REFUND_PENDING` shows
`Возвращаю звёзды` (and `Звёзды возвращены` once `status=REFUNDED`). The r1
expected history explicitly includes "refunded".

Actual: the new `_completion_status(order, is_live=False)` short-circuits any
`DELIVERED` personality/task that has no confirmed live effect to `Выполнено`
before consulting `status_text`. `record_refund_pending` explicitly allows
`OrderStatus.DELIVERED` (`services/shop_orders.py` line 1048-1049) and the
admin refund path (`request_refund` → `record_refund_pending`) keeps the order
`DELIVERED` with `financial_state=REFUND_PENDING` until the worker confirms it,
so this is a reachable state.

Independent probe (real store + real handler), delivered personality with
`financial_state=REFUND_PENDING`:

- `status_text(order)` = `Возвращаю звёзды`;
- `/shop` «Недавно завершено» = `Выполнено`;
- `sp:hist` = `Выполнено`;
- `Возвращаю звёзды` absent from both surfaces.

This is a regression introduced by this delta: before the fix both surfaces
used `status_text` for the terminal branch and rendered `Возвращаю звёзды`.
Impact: during the refund-pending window the panel tells the user the service
completed instead of that a refund is in progress; the new tests do not cover
this reverse case, so a wrong helper passes them all.

Required correction: in `_completion_status`, return `status_text(order,
now=now)` when the order carries a refund financial state
(`REFUND_ATTENTION`/`REFUND_PENDING`, and `REFUNDED` already falls through via
status), or otherwise preserve `status_text`'s financial-state priority before
the delivered-effect shortcut. Add a real-store regression test for a delivered
personality with `REFUND_PENDING` (`Возвращаю звёзды`, never `Выполнено`).

## Non-blocking notes / evidence gap

- The replacement read is an N+1 `SELECT` per chat order (`replacements_for_replaced`
  in a loop). Correct, and the owner's 1–2 chats are small; a batched read
  would be an optional cleanup, not a blocker.
- Native Telegram text/inline-keyboard surfaces changed; no web route, JS or
  CSS. Playwright/Browser Use cannot render these; a live Telegram rendering
  check would require deploying this candidate (forbidden here). The text and
  keyboard contracts are exercised through the real handler with real stores.
  This is the honest remaining evidence gap, not a claim the live client was
  observed.

## Verdict

**NEEDS_FIXES** — R1-F1 itself is fixed and independently reproduced (RED/GREEN,
reverse cases, claim release untouched, `list_by_chat` both branches, full card
state, R1-N2 backlog honest). R2-F1 is an in-scope label regression in the new
`_completion_status`: a delivered effect session with a pending refund is
rendered `Выполнено` instead of `Возвращаю звёзды` in both `/shop` and `sp:hist`.