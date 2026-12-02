# SHOP-DYNAMIC-PANEL-01 (Wave 3) — implementation evidence

Status: **candidate frozen for independent review.** No push, no deploy, no
production/SSH access, no real Stars.

## Candidate

- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-DYNAMIC-PANEL-01-e82f6f03cf64-ee830631`
- Branch: `shop-dynamic-panel-01`
- Base: `fd0e8465a` (2.58.299 candidate: task delivery, panel drafts v58, adaptive votes, admin control, natural purchase, v59 claims/auction, panel cancel)
- Product commit: `4c065dcbfa3227eea0d455d9e7d418df053f6ec7`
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
- Web/Mini App live surfaces (§22) are outside this Wave 3 panel slice.
