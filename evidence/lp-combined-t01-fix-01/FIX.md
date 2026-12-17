# T-01 (Medium) — active vote row showed order quote TTL instead of closes_at

Status: **fixed in product commit `38c24c2a34261a70b55ff36ecbf2cd6e594fa805`**
(branch `release/2.58.352-lp`, base `07235661b729fe23d00f59b62b5f6c1907ed57d8`,
base product candidate `d04d56a435767df12dfc498ef97bf93f7f748251`).

Finding evidence: `evidence/lp-combined-telegram-visual-accept-01/FINDINGS.md`
T-01; scenario `telegram-vote-active`; reproduction: free `media_restrict`
vote, order quote/role term 7 days (`frozen_at 2026-12-15 09:00 UTC` ->
`22.12 14:00` Asia/Yekaterinburg), durable `shop_votes.closes_at`
`2026-12-15 10:00 UTC` (poll 1h -> `15.12 15:00`, «1 ч»).

## Root cause

`services.shop_panel.active_view` (used by Telegram private «Мои активные
услуги» `sp:active` and `_refresh_active_surface`) only received the order list
and derived every non-delivered row's end time via `_active_until(order)` from
the frozen quote `duration_seconds`. For an order in voting state
(`EXECUTING`, `requires_vote`) its actual obligation deadline is the durable
`shop_votes.closes_at`, not the bought role term. `/shop` home
(`live_state.process_votes`) and Web (`_vote_closes_at`) already used
`closes_at`, so the private active surface was the inconsistent one.

## Fix (owning mechanism)

- **Canonical vote helpers** in `services/shop_panel.py`:
  - `vote_status_text(record)`: durable-state human status for
    publishing/finalizing/approved/executing/open (including
    owner-confirmation «ожидает подтверждения владельца») and terminal
    rejected/cancelled/failed/executed/expired; returns `""` for unknown state.
  - `vote_deadline(record)`: `closes_at` UTC datetime only for live vote phases
    (`publishing/open/finalizing/approved/executing`); `None` for
    terminal/unknown/zero closes_at. No quote-TTL fallback.
  - `_votes_by_order`: selects latest revision per order from a mapping or
    record sequence.
- **`active_view(..., votes=...)`**: for a non-delivered order with a known
  latest vote row, status and deadline come from that row; in particular open
  `media_restrict` shows «Идёт голосование», `до 15.12 15:00`, `осталось 1 ч`
  in the chat timezone using existing `_format_moment`/`_remaining_label`.
  Duplicate-button label suffix uses the same effective end time.
  - Missing vote row for `EXECUTING` + `requires_vote` order: keeps order
    status («Идёт голосование») and suppresses the role quote TTL entirely.
  - Unknown vote state / unknown or zero deadline: same honest suppression.
  - Closed/terminal vote row: canonical honest status (e.g. «Голосование
    отклонено», «Отменено»), no expired countdown, no quote TTL.
  - Delivered rows (directive/personality/vote role after delivery) still use
    the bought quote term («действует до …»); timed/indefinite non-vote rows
    keep existing behavior; cancel/stop controls remain bound to
    `sp:oc:<order_id>`, chat scope label and order ownership checked by
    `_owned_order`; no order expiry or cancellation state was changed.
- **Vote read per user's orders**:
  `ShopVoteStore.latest_for_orders(order_ids)` batched by order/revision;
  `handlers/shop_panel._votes_for_orders(active)` reads by the buyer's own
  order ids (not just the callback chat/global scope), so cross-chat personal
  obligations are covered; unreadable store returns `{}` and the surface
  stays honest. Both `_handle_active` and `_refresh_active_surface` pass votes.
- **Web canonical deadline**: `web/api/shop._vote_closes_at` now delegates to
  `vote_deadline` (keeps `list_for_order` fallback for existing fakes).
- Vote lifecycle/tie/indefinite/timed semantics, ACL, canonical order expiry,
  prices and paid state were not modified.

## Related surfaces audit (same root class)

- `/shop` home `live_state` vote path: uses vote `closes_at` (existing test
  `test_vote_active_obligation_uses_real_closes_at_not_role_ttl` still passes).
- «Мои покупки» (`purchases_text`): shows truthful «Идёт голосование»; never
  displayed a quote TTL as vote deadline.
- Status card `sp:st:<order_id>` / `sp:o:<order_id>`: status-only; truthful
  «Идёт голосование» without a deadline; no wrong TTL.
- Web API/UI active `active_until`: already used `closes_at`; now shares the
  canonical `vote_deadline` helper.
- Vote callbacks/control messages (`handlers/shop_votes.py`,
  `services/shop_vote_lifecycle.py`): no order quote TTL is rendered as poll
  deadline.

## Regression tests

`tests/test_shop_vote_active_deadline_t01_fix_01.py` (4 tests):

1. `test_active_services_and_home_show_vote_closes_at_not_order_quote_ttl`:
   real free `media_restrict` order (quote 7d, frozen `15.12 09:00 UTC`),
   durable open vote `closes_at = 15.12 10:00 UTC` (1h), viewer chat timezone
   `Asia/Yekaterinburg`. `/shop` home shows `15.12 15:00` / `осталось 1 ч`;
   `sp:active` private message shows «Идёт голосование», `до 15.12 15:00`,
   `осталось 1 ч`, `чат: Тестовая`, `Отменить: Модерация ...`, bound
   `sp:oc:<order_id>`, and NOT `22.12 14:00` / `осталось 7 дн`.
2. `test_active_refresh_keeps_vote_deadline_when_directive_stops`:
   active surface with delivered live personality directive + open vote;
   stopping the directive through `sp:oc` refreshes the private surface in
   place (no duplicate send) and the remaining vote row still shows `closes_at`
   1h, not the role TTL.
3. `test_active_view_keeps_delivered_directive_row_on_its_role_term`:
   vote row uses `15.12 15:00` / 1h, delivered directive row keeps
   `действует до 22.12 14:00` / `осталось 7 дн`; both control buttons remain
   distinct and bound to their orders.
4. `test_missing_unknown_and_closed_vote_rows_are_honest`:
   missing row (no deadline/false done, never quote TTL), zero `closes_at`,
   unknown vote state, rejected/cancelled terminal vote (honest terminal
   status, no closed countdown/TTL), owner-confirmation open vote (canonical
   status + real closes_at deadline).

Existing behavior preserved: all shop panel/dynamic/lifecycle/vote/web tests
pass (610-test broad affected suite + 60-test media-scope/handoff batch).
