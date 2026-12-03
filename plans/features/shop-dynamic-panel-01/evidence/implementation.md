# SHOP-DYNAMIC-PANEL-01 (Wave 3) — implementation evidence

Status: **candidate frozen for independent review.** No push, no deploy, no
production/SSH access, no real Stars.

## Candidate

- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-DYNAMIC-PANEL-01-e82f6f03cf64-ee830631`
- Branch: `shop-dynamic-panel-01`
- Base: `fd0e8465a` (2.58.299 candidate: task delivery, panel drafts v58, adaptive votes, admin control, natural purchase, v59 claims/auction, panel cancel)
- Product commit: `c9c3d4d551db5e857b7edb9674471e2515dacdec` (tree `e8a95731d171a5990e652368f21d213d101df8db`; corrective r3 below supersedes the R2-reviewed product `10c615de5b1c872f739f92029c33facabf305969`, which superseded the R1-reviewed `4c065dcbfa3227eea0d455d9e7d418df053f6ec7`)
- Evidence commit: the commit that adds this file (see branch tip; product code is unchanged by it)
- Owner source: `plans/owner_inputs/2026-12-04-dynamic-shop-lifecycle-auction.md` §2–§7, §21
- Design: `plans/features/epic-living-personality/design-auction-conflict-calendar.md` (`097ca8bb3`), read-only from the owner checkout (not copied into the candidate)

## Delivered behaviour

`/shop` and `sp:home` now render the durable live state, not a static catalog:

- **Main panel**: `⚡ Сейчас активно` (product, short public effect detail,
  initiator, chat/global scope, end time and compact remaining time),
  `⏳ В процессе` (running vote with quorum/remaining, executing/paid/queued
  order, own awaiting payment), and `<b>Недавно завершено</b>` (compact
  terminal sample). With no active/in-process state it is exactly one line
  `Сейчас нет активных услуг.`; no empty sections are rendered.
- Active holders for slot products come from the server `Offer.conflict`
  claim view (personality/avatar/conflict), so a displaced or stopped effect
  stops being shown as active; natural claim expiry drops it automatically.
- **Keyboard**: existing product/catalog navigation preserved; added
  `История` (`sp:hist`) and `Обновить` (`sp:home`) alongside `Мои покупки`,
  `Активные действия`, `Закрыть`. No technical id is rendered in text.
- **Product card**: live state line before the catalog tariffs: active
  (initiator/scope/remaining), in-process status, or recently completed.
  An overridable holder still uses the existing `ConflictView` block with the
  server-computed replacement price; a protected/pending holder is shown as
  vote-in-progress/protected and is never offered a replacement price.
- **History**: `📜 История` is a full terminal list (completed, cancelled,
  replaced, refunded, failed) with initiator, status and relative time, and
  prev/next page navigation. Public-safe: no prices, no balances, no task
  text/prompts, no image-generation pack purchases. History lives in durable
  orders, so closing UI never deletes it.
- **Stop/cancel**: unchanged single effect seam (`sp:oc` →
  `PersonalityEffect.cancel`/`TaskEffect.cancel` → `cancel_active_session`).
  No second cancellation path. The canonical session close now releases the
  order's live claim(s), so a stopped service immediately returns to free and
  cannot be displaced later by a paid bid. Claim release is CAS, retried on an
  idempotent repeat close, and fail-open to the existing claim-until-expiry
  behaviour.
- Existing panel copy/name behaviour is preserved: `🛒 Магазин Adminbot`,
  product descriptions, free/0-Stars semantics, tariff rendering and
  checkout/edit-in-place flow are unchanged.

## View contract (pure layer)

`services/shop_panel.py` exposes typed read models and pure renderers:

- `ServiceEntry`, `ProcessEntry`, `CompletionEntry`, `PanelLive`
- `live_state(orders, *, live_order_ids, votes, names, viewer_user_id,
  slot_holders, now, limit, recent_limit)` — classification only; no money,
  availability or cancellation decisions
- `history_entries(orders, *, live_order_ids, names, viewer_user_id, now)`
- `history_page(entries, page, *, page_size)`
- `home_view(views, *, showcase_url, live, now)`
- `product_view(view, *, live, viewer_user_id, now)`
- `history_view(items, *, page, pages, names, viewer_user_id, now)`

The handler (`handlers/shop_panel.py`) only reads durable stores
(`SQLiteShopStore.list_by_chat`, vote store `open_for_scope`, effect
`session_live`) and renders these views. All user-visible initiator labels are
human names/`Вы`/`участник беседы`; a failed lookup never leaks a numeric id.

## Files changed

- `services/shop_panel.py` — live read model, renderers, history, compact
  durations, no-id holder wording
- `handlers/shop_panel.py` — live assembly, `sp:hist`, clock seam, vote/order
  reads, name resolution
- `services/shop_store.py` — read-only `list_by_chat`
- `services/shop_orders.py` — release live claims on canonical active-session close
- `services/shop_claims.py` — pending protected claim reports `vote_in_progress`
- `tests/test_shop_dynamic_panel.py` (new) — 7 handler+SQLite contract tests
- `tests/test_shop_panel.py` — updated two obsolete static-catalog assertions;
  added optional `store`/`claim_port`/`now_fn` to the shared test stack
- `tests/test_shop_auction.py` — holder assertion updated to the no-id contract
- `tests/test_shop_ui_backend.py` — `/shop` routing assertion updated to live-empty state + keyboard

No migration, no settings/prompt/media/key change, no web route change, no JS
change, no version bump.

## Test matrix (run in the candidate worktree)

- New: `tests/test_shop_dynamic_panel.py` — **7 passed**
  - main panel with one active personality + running vote + executing order +
    recent completion; names, quorum, remaining, no ids
  - empty state exactly one compact line
  - per-product overridable price (100 → 200 at factor 2.0), protected/pending
    vote, no numeric holder id
  - natural claim expiry returns the card to free
  - buyer stop releases the claim and the card returns to free (single effect
    seam)
  - history includes a completed expired service
  - history pagination and no technical ids
- Broad shop set (26 files: core, durable, enablement, image, moderation,
  personality/task effects, union grants, vote store/effects/lifecycle,
  web, avatar, panel, lifecycle 58, release 258297/258298, auction, claims,
  adaptive votes, vote handlers, natural purchase, task delivery, UI backend,
  new dynamic panel): **613 passed, 4 failed**.
- The 4 failures are **base-identical** on detached `fd0e8465a` (verified in a
  temporary worktree, then removed):
  - `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
  - `tests/test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
  - `tests/test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
  - `tests/test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`
  (all fail with `grant_unavailable` before any panel change).
- `py -3 -m compileall -q services handlers web bot.py` — OK
- `git diff --check` — OK
- Routes/JS not touched; `node --check` and routes contract not applicable.

## Known non-blocking items

- No live Telegram E2E in this slice (task explicitly forbids production/SSH;
  the test chat is not required to prove the pure/handler contract). Reviewer
  may run the agent-owned Telegram harness if desired.
- Main-panel recent list is a 24h compact sample; the full terminal set is in
  «История». This is presentation only and does not limit execution.
- Initiator names are resolved with best-effort `get_chat_member`; if Telegram
  refuses the lookup, the label is `участник беседы` (no numeric id).
- Public history intentionally omits `image_generation` purchases (personal
  financial data); they remain in «Мои покупки».
- **R1-N2 (deliberately left, non-blocking):** a global avatar bought in
  another chat is absent from this chat's main «Сейчас активно»/history because
  `_chat_orders` is this-chat only. Its product card still shows the global
  `Offer.conflict` holder and the global-scope warning. Backlog, not part of
  R1-F1.
- Web/Mini App live surfaces (§22) are outside this Wave 3 panel slice.

## Corrective r2 — R1-F1 history/terminal classification (+ two small defects)

Product commit: `10c615de5b1c872f739f92029c33facabf305969`
(tree `7487ef837fd2472a741288bf9920cce7cb02ce35`).
Scope: `services/shop_panel.py`, `handlers/shop_panel.py`,
`services/shop_store.py`, `tests/test_shop_dynamic_panel.py`. Claim release,
auction/conflict semantics, migration/settings/prompts/media/keys/web routes/JS
and unrelated copy are untouched.

**R1-F1 root cause.** `history_entries` classified every delivered order with
`_terminal_status`, which trusted the original quote term and received no
confirmed live-effect/claim-holder/replacement input. A replacement releases
the old claim and inserts a `shop_replacements` row, but does not change the
old order's status or `failure_reason`; therefore the old order was absent
from `sp:hist` while its term ran and later appeared as «Выполнено».

**Before (real store, reviewer repro):**

- Replaced delivered personality: main panel `Заменена новой услугой`, but
  `sp:hist` `Завершённых действий пока нет.`; after `+31 days` history showed
  the same order as `Выполнено`.
- Delivered personality/task with no confirmed live effect and a running
  quote term: shown in «Недавно завершено» as `Действует до …` and absent from
  history.

**After:**

- The handler reads `store.replacements_for_replaced(...)` for the chat orders
  and passes `old order id → displacement moment` into
  `panel.live_state`/`panel.history_entries` for replacement states
  `swapped`/`applied` (`restored`/`failed` are not displacement).
- A replaced order is terminal immediately in both surfaces with the distinct
  `Заменена новой услугой`, timestamped at replacement time; it is independent
  of the old quote term and of whether the new claim is still alive, and it is
  never rendered as «Выполнено».
- `_terminal_status` treats a delivered personality/task with no confirmed live
  effect as terminal at once; `_completion_status` renders `Выполнено` (or
  `Отменено` for a buyer-stopped session) instead of `Действует до …`.
- Free/active/vote/executing/overridable/protected states and the exact
  one-line empty state are unchanged.

**Small fixes in the same area:**

- `SQLiteShopStore.list_by_chat(statuses=...)`: `WHERE (chat_id=? OR
  origin_chat_id=?)`, so the status filter applies to both branches (before,
  SQL precedence applied it only to the origin branch). Added regression test.
- R1-N1: a product card calls `_load_live(..., full=True)`, so its state line
  is computed from the full chat order set, not the 8-active/5-recent
  main-panel sample. Regression test: eight live tasks + one live personality
  (`total_active=9`) truncate the main panel, while the personality card still
  renders `Сейчас: активно`.

**Tests and counts.**

- `tests/test_shop_dynamic_panel.py`: **12 passed** (was 7). New coverage:
  replaced service in history immediately and after `+31 days`, never
  «Выполнено»; delivered effect without a live effect terminal before the
  term; stopped effect stays «Отменено»; `list_by_chat` status filter on both
  branches; product card not limited by the main-panel sample.
- RED/GREEN: product files reverted with `git stash` → the replacement,
  no-live-effect, `list_by_chat` and card tests fail (4 failed, 8 passed);
  with the fix all 12 pass. The stopped-effect test guards the new helper and
  also passed before the fix because the old path already mapped cancellation
  to «Отменено».
- Full shop set (26 files): **618 passed, 4 failed**. The four are the same
  pre-existing `grant_unavailable` failures, re-verified base-identical on a
  detached `fd0e8465a` temporary worktree (removed afterwards):
  `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
  `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`.
- `py -3 -m compileall -q services handlers` — OK.
- `git diff --check` — OK.

## Corrective r3 — R2-F1 refund label regression

Product commit: `c9c3d4d551db5e857b7edb9674471e2515dacdec`
(tree `e8a95731d171a5990e652368f21d213d101df8db`).
Delta vs the R2-reviewed candidate `ffa7bfa5` is exactly two files:
`services/shop_panel.py` and `tests/test_shop_dynamic_panel.py`. Everything
from r1/r2 otherwise stands.

**R2-F1 root cause.** `_completion_status` checked the delivered-effect
shortcut (`DELIVERED` personality/task with no confirmed live effect →
`Выполнено`) before asking `status_text`. `record_refund_pending` explicitly
allows `OrderStatus.DELIVERED` and the admin `request_refund` path keeps the
order `DELIVERED` with `financial_state=REFUND_PENDING` until the worker
confirms, so the panel replaced a valid `Возвращаю звёзды` with `Выполнено` in
both `/shop` «Недавно завершено» and `sp:hist`.

**Before:** delivered personality, `REFUND_PENDING` → `/shop` and `sp:hist`
both `Выполнено`; `status_text(order)` was already `Возвращаю звёзды`.

**After:** `_completion_status` keeps `status_text` financial/refund priority
before the effect shortcut:

- `REFUND_ATTENTION`/`REFUND_PENDING` → `status_text` →
  `Возвращаю звёзды` (or `Проверяю состояние платежа` for attention);
- `REFUNDED` (status or financial state) → `Звёзды возвращены`;
- buyer-stopped delivered effect → `Отменено`;
- genuinely completed delivered effect with no live effect → `Выполнено`;
- replaced orders still take `REPLACED_STATUS` earlier and never
  `Выполнено`.

No claim-release, auction/conflict, migration, settings, prompt/media/key,
web-route, JS or unrelated copy change. R1-N2 (global avatar bought in another
chat absent from this chat's main list/history) remains recorded backlog, not
claimed fixed.

**RED/GREEN and counts.**

- New real-store test `test_refund_pending_delivered_effect_keeps_refund_label`:
  paid personality, real payment/execution/delivery, `record_refund_pending` →
  both surfaces `Возвращаю звёзды`, never `Выполнено`; after `mark_refunded` →
  `Звёзды возвращены`, never `Выполнено`.
- RED without the fix (product helper reverted via `git stash`): the new test
  fails (1 failed). GREEN with it: `tests/test_shop_dynamic_panel.py` **13
  passed** (12 prior + 1 new).
- Full shop set (26 files): **619 passed, 4 failed**. The four are the same
  pre-existing `grant_unavailable` failures, re-verified base-identical on a
  detached `fd0e8465a` temporary worktree (removed afterwards):
  `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
  `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`.
- `py -3 -m compileall -q services handlers` — OK; `git diff --check` — OK.
