# MODERATION-PRICING-01 / COMPOSITION-F1-r3 — formal server-side tier selection + F3/F4/F5

Builder engineering evidence (not independent approval, not full pricing DONE,
not a deploy). Revision 55, token `6ce773c5-4a2d-4309-bc0a-b03dd5ab8927`.

## Candidate binding

| field | value |
|---|---|
| BASE product/evidence tip | `8277c3b58aeae9f6d447b7fe5d391b8e7ea2442f` (tree `5143f669…`) |
| BASE product commit | `587b7e68f050062918441a9040e2d7bde59c3132` (tree `9785832d…`) |
| BASE app.js sha256 | `433a8ea01137b17d9bddd4fb09047f6159344f1b85ccea181e5182cf6776949b` |
| r3 product commit / tree | recorded in `candidate.json` |
| scope | `web/app.js`, `web/index.html`, `web/api/shop_votes.py`, minimal `services/shop_moderation_intake.py` (`edit_field` FP guard + canonical duration), affected tests, this evidence |

No catalog/planner/calendar/financial/claims/store/Gateway/Harness changes,
no main/queue/remotes/deploy/version pin. The independent 8277 executor
evidence (`evidence/commercial-consent-ui-independent/composition-8277c3b/`,
134/134 + separate BrowserUse) remains untouched and is **not** rebound to
this code.

## Authoritative contract

### Backend route `POST /api/shop/duration`

`DurationBody{session_id, fingerprint, tier_id, duration_seconds, indefinite}`
(`fingerprint` mandatory). The route calls the existing
`ShopModerationIntake.edit_field(field=EDIT_FIELD_DURATION, ...)`.

- The opaque fingerprint is compared on the **same loaded session row** that
  the edit uses, before any async planner/roster/offer work. A mismatch or
  missing card returns the current honest preview (`refreshed=true`) with no
  order/invoice/effect; it never applies the requested term.
- The selected `tier_id` is canonical. A contradictory client
  `duration_seconds` is replaced by the live catalog tier duration; the
  preview text, stored intent, top-level duration and fingerprint all use the
  server term. `indefinite=true` stays a real boolean with `duration=None`,
  never 0 or a huge finite number.
- Existing `expected_revision` CAS in `_preview` is the final guard: if
  another writer wins during the async edit, the route returns that writer's
  current card (`session_view`) and does not mutate it again.
- The route never creates an order/invoice. A corrected term still requires
  the normal explicit `/api/shop/confirm` with the new fingerprint.
- Foreign sessions fail closed (`not_owner`/`not_found`). Unknown/unsupported
  options return the current card (`offer_changed`), not a fake selection.
- Existing `/describe`, `/confirm`, `/cancel`, `/session` and legacy
  `edit_field` callers without a fingerprint keep their old behavior/own CAS.

### Frontend (F2–F5)

- **F2**: a preview tariff row click calls `/api/shop/duration` with only the
  formal `tier_id`/`duration_seconds`/`indefinite` and the shown fingerprint.
  The returned preview drives every field; no client price computation, no
  no-op button, no hidden tariff choice. Unsupported rows are server-refused
  honestly.
- **F3**: duration is always computed from the current preview's
  `seconds`/`indefinite`; a matched `tier_id` no longer reuses the old
  catalog `durationLabel`. The server also canonicalizes the stored intent and
  preview text to the live tier duration.
- **F4**: when a preview exists, “После оплаты/запуска”, the Stars/free note,
  the summary and the CTA derive free/paid from `preview.free` only. A stale
  catalog-free snapshot cannot make a now-paid 75 card say “После запуска”.
- **F5**: `shopOfferEpoch` is a monotonic generation. Close/reset/chat/
  product/request edit/selection claim a new generation; every async
  describe/confirm/selection applies only to the generation it claimed. This
  rejects A→B→A (the old chat-id string guard did not). Normal fresh edits
  and responses still apply.

## Verification (actual)

### API / real intake (SQLite + TestClient)

`tests/test_shop_duration_selection_01.py` — 6 passed:
- other-tier selection returns its own server price/duration/new fingerprint;
  0 orders/invoices until explicit confirm; fresh confirm creates exactly one
  order (90 ⭐ / 2 days) and one invoice.
- contradictory client duration with a valid tier id is canonicalized to the
  server tier duration.
- stale/missing/foreign/unsupported selections: no order/invoice, current
  honest card unchanged.
- indefinite tier selection keeps `intent.indefinite=true` and
  `duration_seconds=None` (not 0/huge); fresh confirm creates one order.
- `expected_fingerprint` guard + final revision CAS race: the requested term
  is not applied, the current card is returned, no order.
- legacy `edit_field` without `expected_fingerprint` still works.

Existing affected suites: 392 passed
(`test_shop_moderation_intake`, `commercial_confirm_law13_01`,
`moderation_duration_handoff_01`, `shop_editable_preview`, `commercial_path_parity`,
`shop_moderation_intent`, `shop_vote_composition_corrective`, `shop_panel`,
`moderation_interaction_live_01`, `shop_web`,
`moderation_natural_target_resolution`). The known assembly-baseline failure
`test_own_bot_identity_and_natural_offer.py::test_changing_human_target_to_bot_is_refused_not_restored`
is unchanged (listed in the accepted assembly baseline; not caused here).

### JS view-model

`tests/js/shop_duration_selection_test.js` — `SHOP-DURATION-SELECTION-OK`:
formal round-trip body, server preview application, indefinite signal, stale/
unsupported honest cards, F3 same-id duration, F4 preview-free copy,
A→B→A delayed describe and confirm rejection, fresh flow after invalidation.
Existing `SHOP-UI-OK`, `SHOP-CHAT-CONFIG-WEB-OK`,
`SHOP-CHECKOUT-OFFER-SUMMARY-OK`, `METHODS-DUP-KEYS-OK` remain green.

### Real rendered app (Playwright desktop/mobile + real DB)

`probes/probe_r3.py` on the real FastAPI app + real PostgreSQL/SQLite/intake/
payment. **134/134 passed** (`artifacts/ui_summary.json`), 18 preview responses
in `artifacts/wire_extract.json`:

1. **F2 other tier**: buyer opens 1 day/50; clicks 2 days → server preview
   90 ⭐/2 days/new fp; all fields current; 0 orders/invoices; fresh confirm →
   1 order `actual_price_xtr=90`, `duration_seconds=172800`, 1 invoice.
2. **F3 same tier id**: buyer opens d1 1 day/50; admin changes d1 to 3 days/
   120; the click returns d1 3 days/120; grid/summary show “3 дн.”, no old
   “1 дн.”/50; 0 orders; fresh confirm → 1 order 120/259200.
3. **F4 free→paid**: buyer snapshot free 0; admin makes it 75; the click
   returns 75; all fields/CTA say paid, “После оплаты”, Stars note; no
   “Бесплатно”/“После запуска”; 0 orders; fresh confirm → 1 order 75.
4. **F1 stale controls retained**: 50→75 and 50→0 stale confirm yield 0
   orders/invoices, refreshed current card, then one appropriate order.
5. **Mobile 390×844**: select 2 days/90, no overflow, 0 orders, fresh confirm
   one order.
6. **Identity/stale API**: foreign session `not_owner`; stale fingerprint
   returns current preview, 0 orders/invoices.

Screens: `screens/desktop-buyer-tiers-50.png`,
`desktop-buyer-selected-90.png`, `desktop-buyer-same-id-120.png`,
`desktop-buyer-free-to-paid-75.png`, `desktop-buyer-stale-75.png`,
`desktop-buyer-stale-free.png`, `desktop-buyer-purchased-90.png`,
`mobile-buyer-selected-90.png`.

## Unknowns / limits

- This is Builder evidence, not independent approval. The independent
  executor/Reviewer must rerun the frozen r3 candidate (formal route, CAS,
  consent, structured terms, F2–F5).
- Backend contracts are intentionally small and reuse the accepted intake
  state/CAS/fingerprint machinery; no new catalog/planner/calendar/financial
  logic.
- No version bump, release, deploy, push, queue mutation or full pricing DONE.
  The known assembly baseline is preserved.

## Retained / cleanup

- New evidence: `evidence/moderation-price-summary-fix-r3/` (`probes/`,
  `artifacts/{ui_results.jsonl,ui_summary.json,wire_extract.json,test-logs/}`,
  `screens/`, this report, `candidate.json`, `diff-files.txt`).
- Managed scratch retained: `/scratch/runs/b09e23f3a1543f6e/MODERATION-PRICING-01-bc1824de100d/probe-146f826380/`
  (50 MB: frozen candidate server state, isolated PG/SQLite, full wire,
  logs and screenshots; owner Builder; purpose: r3 reproducibility until
  independent acceptance).
- App/PostgreSQL/browser processes are stopped after the checks; no recursive
  cleanup, no housekeeping apply, no worktree removal.
