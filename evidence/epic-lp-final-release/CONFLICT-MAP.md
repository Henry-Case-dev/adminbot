# Conflict map — A + B + approved slices + web R5

Every conflict was resolved by intent, not by `checkout --theirs` on hot
files. The A-line panel continuation/target provenance/stale-callback/epoch
fencing and the B-line frontend/admin/calendar/agentic additions are both
preserved unless a later approved slice explicitly supersedes a behavior.

## 1. A (`cc03a4c77`) + B (`b4f3396a1`) — 10 conflicts

| File | Resolution |
|---|---|
| `handlers/shop_panel.py` | A: plain-pending continuation through the existing consumer, forum-topic scope, stale action-callback guard. B: material checkout-mismatch/edit-choice recovery. Both are kept; they are mutually exclusive conditions. |
| `services/direct_chat_service.py` | Both L1 DI sources are wired, but the open-checkout state is rendered once: the richer B factual summary wins, A's pending cue is the fallback. The summary is forum-topic scoped (`thread_id`). |
| `services/shop_moderation_intake.py` | `describe` accepts `thread_id` + `replace_proposal` + `expected_revision`; `latest_open_session` accepts `product_key=None` and `thread_id` and forwards both to the store. A's canonical-intent params rebuild kept. |
| `services/shop_panel.py` | `active_view` accepts both `stoppable_order_ids` and `late_refund_states`; A's «Мои активные услуги» copy kept; B's late-refund status wiring kept. |
| `services/shop_service.py` | `indefinite=bool(indefinite)` on `evaluate`, `build_quote` and `freeze_quote`; keyword order normalized. |
| `tests/js/shop_duration_selection_test.js` | Took A's superset (env override require, real `shopOpenProduct`/`shopCloseCheckout`, F5 epoch test); B had only removals/none. |
| `tests/js/shop_ui_test.js` | Took B's superset (admin/emergency/attribution tests + copy fix); later web R5 tests added on top. |
| `tests/test_shop_duration_selection_01.py` | Took A's superset (B had only removed A's durability test). |
| `web/app.js` | Footer/admin split union; A's epoch-guarded second-await finally kept; web R5 copy applied afterward. |
| `web/index.html` | B's non-admin summary price + A/B summary helper; owner second-price row removed; web R5 intake note/price row applied later. |

## 2. Personality (8 commits) — based on old `1f5e45b60`, applied onto the newer multi-holder tree

Key integration decisions (old-base files were never checked out wholesale):

- `shop_personality_session.py`: B's multi-holder `overlay_holders` /
  `compose_overlay` / `remove_overlay_holder` kept; `lineage_of`,
  `SOURCE_TEMPORARY`, `ORIGIN_SHOP_PURCHASE`, finite-positive `_finite_expiry`
  and `build_override` validation added.
- `shop_personality_effect.py`: B's per-user store key, callable CAS mutators
  and post-effect order fence kept; A/B multi-holder clear kept. r6 ownership
  was integrated as an `owned` predicate evaluated on every CAS read *and*
  multi-holder removal, so a stale order never deletes a newer holder and no
  second write is attempted. `cancel` clears the overlay before the durable
  transition; a refused clear returns `False` with the directive still ACTIVE.
  r7 compensation marker (`last_error`) and maintenance retry kept. r8 durable
  order lookup (`order_lookup`) works alongside B's `order_reader` fence. r9
  `ORDER_UNAVAILABLE` → defer, never cancel on unverifiable state.
- `bot.py`: one planner seat and `_shop_task_roster` kept; the personality
  effect receives both `order_reader` and `order_lookup`.
- Legacy A-line test `test_personality_cancel_reports_failure_while_overlay_survives`
  updated to the newer r6 contract (ACTIVE on refused clear, retry converges).

## 3. Agentic (5 product commits after `1fd2908de`)

- No conflicts; `managed_directives.__all__` union preserved
  `set_retry_marker` alongside A/B exports.
- r8 registers `shop.task_event.semantic`; registry count pin and
  `docs/prompt-versioning-contract.md` §2 updated to 122/121/109/43/79.

## 4. Calendar r7–r11

- No conflicts. `services/shop_service.py` keeps the merged `bool(indefinite)`
  calls and gains the accepted-charge/charge-fact fencing.

## 5. Media `208093cba` + `da0be8e42`

- The media slice's tokenizer (aliases + joined-chunk segmentation) is the
  single implementation; A's later duplicate `_MEDIA_FILTER_SEPARATORS`
  frozenset and `_MEDIA_KIND_MATCH_ORDER` were removed because they shadowed
  the regex and broke `.split()`.
- The exact deployed `photo_video` fixture is kept. Unknown tokens still fail
  closed.
- The media test's action-label assertion follows the merged canonical label
  (`запретить медиа`), not the pre-merge production wording.

## 6. Reservation `d377d6ee2` and timers `6cba1876b`

- No conflicts. Reservation adds the additive per-order contribution table
  (shop schema revision 55); timers add the stale-preview race guard + JS test.

## 7. Web/Mini App R5 (`1b1172846`)

- Web R5 is authoritative for free/paid intake and status copy: neutral free
  footer/error text, exact «Бесплатно» owner price, paid no-debit and paid
  execution status.
- A's epoch/scope fencing and the client stale-refresh path are retained where
  web R5's older branch did not have them.
- The merged server keeps the canonical stale-confirm refresh (returns the
  current preview with a new fingerprint). Web R5 tests that expected a bare
  `unavailable` were adapted to that merged server contract while still
  asserting no order/invoice and a required explicit re-confirmation.
- `DurationBody`/`/shop/duration` and A's panel duration selection are kept;
  web R5 did not have that endpoint.
- JS test contexts were extended with the web R5 methods they call
  (`shopIsFree`, `shopIntakeIsFree`, `shopIntakeStatusMessage`).

## 8. Cross-cutting integration fixes

- One L1 open-checkout section: B's factual summary is used when present;
  it now includes the panel's current pending purpose (`Бот ждёт: …`) so edit
  stages keep the approved semantic cue, and it is `thread_id`-scoped.
- Prompt registry count pin + contract §2 updated for the agentic semantic
  block.
- No production behavior, ACL, prices, payments, refunds, ledger, votes,
  targets or idempotency were weakened.
