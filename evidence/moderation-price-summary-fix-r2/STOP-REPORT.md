# MODERATION-PRICING-01 rev52 / COMPOSITION-F1-r2 — STOP: tariff selection needs a backend contract

Status: **STOP on a genuine cross-scope dependency**. No product code was
changed. The original author is reporting the exact scope conflict instead of
inventing client price/selection authority, semantic text rewriting, no-op
buttons or hide-the-choice workarounds.

Frozen product/base: `8277c3b58aeae9f6d447b7fe5d391b8e7ea2442f`
(tree `5143f669b4962ac29e1cd5eb696fd6bc65254040`), which contains product
commit `587b7e68f050062918441a9040e2d7bde59c3132`
(tree `9785832d020a58f45d104b85cf1f782f633e48d8`) and its evidence.
`web/app.js` sha256 `433a8ea01137b17d9bddd4fb09047f6159344f1b85ccea181e5182cf6776949b`,
`web/index.html` sha256 `301cb9a7593c6a7700ce4f53353c366675e5ac7a90e29dd41e50f880759ca8a3`.
No backend/catalog/service/intake/transaction/financial/Gateway/Harness source
was written.

## Why F2 is blocked

The Reviewer is right: the current preview tariff buttons are a clickable
no-op (`web/app.js:38538-38546`, `tier.fromPreview` returns immediately). A
working selection must ask the canonical server for the selected duration and
receive a new preview/fingerprint. The frontend cannot do that with the
current web contract:

| surface | actual contract | can select duration/tier? |
|---|---|---|
| `POST /api/shop/describe` (`web/api/shop_votes.py:103`) | `DescribeBody{product_key, text, session_id}` (`:41-45`) | **no** — no duration/tier field; `text` is natural language |
| `POST /api/shop/confirm` (`:122`) | `ConfirmBody{session_id, fingerprint}` (`:51`) | **no** — confirms the existing preview only |
| `POST /api/shop/cancel` (`:160`) | `SessionBody{session_id}` | no |
| `GET /api/shop/session/{id}` (`:176`) | read-only session view | no |
| `POST /api/shop/checkout` (`web/api/shop.py:1913`) | has `duration_seconds`/`tier_id` (`:172-175`) but target-scoped products return `semantic_intake_required` before any draft (`:1932-1940`) | **no** for moderation/personality-vote |
| `ShopModerationIntake.edit_field` (`services/shop_moderation_intake.py:2722`) | supports `field=EDIT_FIELD_DURATION`, explicit `duration_seconds`, `tier_id`, and re-finalizes a new preview/fingerprint | **yes, but no web route calls it** |
| Telegram panel (`handlers/shop_votes.py:314-320`) | `begin_edit` re-enters the free-text flow | not a web API |

So the formal selection primitive exists in the service, but the Mini App has
no route to it. Implementing a working selection therefore requires one of:

1. a new web route (smallest): `POST /api/shop/duration` or `/select` that
   calls `intake.edit_field(field=EDIT_FIELD_DURATION, session_id=...,
   duration_seconds=..., tier_id=...)` and returns the standard `_payload`
   preview with a new fingerprint; or
2. optional `duration_seconds`/`tier_id` on `/describe` that, when a session
   exists, delegates to the same `edit_field` branch.

Both are writes in `web/api/shop_votes.py` (and possibly a new body model).
They are outside the authorized frontend-only scope and must be owned by the
sole backend writer coordinated by the parent. Client-side price
computation, rewriting the user's text with a synthetic duration phrase, or
calling the Telegram panel callbacks would each invent authority or semantic
regex; not done.

**Required server semantics for the extension** (already enforced by
`edit_field`): session ownership `(telegram user, chat)`; state
`PREVIEW`/`COLLECTING`; exact `duration_seconds`/`tier_id` from the current
scoped catalog; new `preview.fingerprint`; no order/invoice until the normal
explicit `confirm`; a stale/unbound confirm still returns the refreshed
preview with zero side effects. The frontend must never send a price.

## Frontend integration plan (after the route exists)

The r2 correction should be one coherent current-offer state contract, not
text patches:

1. **Generation identity**: add `shopOfferEpoch`; increment on
   close/reset/chat/product/edit/selection/cancel and on each applied server
   response. Every `describe`/`confirm`/`select` captures the epoch before the
   await and applies only if it is still current. This rejects A→B→A even when
   the chat id string returns to A (the F5 bug: the current guard compares
   `activeChatId` strings, so A→B→A lets a late A response through).
2. **Selection handler**: `shopSelectOffer(tier)` calls the new server route
   with `session_id`, `tier_id`, `duration_seconds` (and the shown
   fingerprint), sets busy, applies the returned preview only if the epoch is
   current, and requires a fresh confirm. On error, keep the current card and
   show the honest server message. No client price/authority.
3. **Preview-derived duration (F3)**: `shopIntakeTierViewsOf` and
   `shopCheckoutSummaryTierOf` must compute `durationLabel` from the preview
   option's `seconds` (and `indefinite`) even when the snapshot `tier_id`
   matches. Do not reuse `match.durationLabel`; match the snapshot only for a
   cosmetic name when its `duration_seconds` also matches, otherwise use the
   preview `label`/formatted duration.
4. **Preview-derived free copy (F4)**: when a preview exists,
   `shopCheckoutSummaryLabel` / `shopCheckoutFooterNote` / any "После
   оплаты|запуска" and Stars copy must use `preview.free` exclusively. The
   bug is the `shopIsFree(p) || preview.free` OR: a stale catalog-free
   snapshot makes a now-paid 75 preview render "После запуска"/free copy next
   to the Stars CTA.
5. **No dead affordance**: until the route exists, the grid must not pretend
   to select. The selection UI is delivered only together with the server
   route; the reviewer's "no no-op buttons / no hide all choice" condition is
   then satisfied by a real server round-trip, not by a frontend copy.

## Frontend-local faults F3/F4/F5

These are real and independent of the route, but they live in the same
functions as the selection integration. They were **not patched in this
STOP**, because a partial candidate cannot be accepted while F2 remains a
clickable no-op, and patching the same functions twice would create
conflicting writers. Exact planned changes and tests are above; they are
ready to apply immediately after the route lands.

## Tests that the integrated correction must add

- JS view-model: select a different tariff → exactly one server selection
  request; returned preview's price/duration/free drives all fields; renewed
  fingerprint; old confirm does not charge.
- JS view-model: same `tier_id` but changed server `duration_seconds` →
  grid and summary show the new duration, not the old catalog label.
- JS view-model: catalog-free snapshot + paid 75 preview → all fields,
  CTA, "После оплаты", Stars copy; no "Бесплатно"/"После запуска".
- JS view-model: A→B→A with delayed `describe` and delayed `confirm` → neither
  old response restores the card or creates an order; a normal fresh
  selection still works.
- Retain F1 50→75/free and zero order/invoice before the explicit click.
- Real rendered app (Playwright desktop/mobile + SQLite) and BrowserUse when
  available; independent reviewer/executor later.

## Immutability / freeze

- `8277` and the old RED evidence are untouched.
- New evidence path: `evidence/moderation-price-summary-fix-r2/`.
- No scratch/server processes were left running for this STOP; no cleanup
  apply, no recursive deletion, no worktree removal, no main/queue/remote/
  deploy/version change.
- This is a blocked-engineering report, not approval and not full DONE.
