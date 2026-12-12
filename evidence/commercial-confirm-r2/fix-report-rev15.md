# COMMERCIAL-PATH-LAW13-01 rev15 — Mini App consent surface

Reservation: rev15, token `eef40372-3fc3-43c4-8061-f95ec1d4ee6c`
Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/commercial-confirm`
Parent correction: `c63e8d8302cb6f9ecd199f1efd228192d4c78b47` + evidence `b181ae154`
**Fix commit: `b78c6ce7ca7834f3118d594366b0b30243d3f2ca`**
Author candidate: `84143df38c6ba4c96a03ee0d7e868f97c6f11b91`
Baseline head: `07dab454415ac1def02e54127433e21a58375dbe`

The only handoff finding was the remaining same-contract Mini App consent
surface: `web/api/shop_votes.py::shop_confirm` called `intake.confirm` without
a card fingerprint, so an authenticated same-session Mini App confirm could
approve a changed target/term that was never shown.

## Authoritative rule now enforced

An order, invoice or effect is created only for material terms that were
actually shown and explicitly consented to. The material fingerprint is the
same canonical `preview_fingerprint` used by the native and panel cards; it
covers addressee/action/term/tier, actual and effective price, authorization
basis, conflict holder, policy and restriction state (not ticking seconds).
Auth + same session alone never bypasses a changed target/price/tier/rights/
conflict.

## Mini App flow (actual)

1. `web/app.js::shopStartIntake` → `POST /api/shop/describe`; the response
   `preview.fingerprint` (opaque 12-hex) is stored in `this.shopIntake`.
   Editing via the same flow posts `session_id` + new text; the server updates
   the session and returns the new fingerprint.
2. `shopConfirmIntake` now posts
   `{session_id, fingerprint: preview.fingerprint || ''}` through the new
   `shopIntakeConfirmBody()` helper.
3. `web/api/shop_votes.py::shop_confirm` accepts `ConfirmBody` and passes
   `expected_fingerprint=str(body.fingerprint or "")` to the canonical
   `ShopModerationIntake.confirm`.
4. On `unavailable` + `price_changed/offer_changed/preview_changed`, the API
   calls `refresh_preview` and returns the **current** preview with its new
   fingerprint, `refreshed=true`, and the honest "terms changed" message. No
   order/invoice is created.
5. The Mini App stores the refreshed preview, shows the new conditions, and
   sets `shopIntakeError` to the explanation. The user must click confirm again;
   that click submits the new fingerprint.

## Service contract (no internal bypass left)

`services/shop_moderation_intake.py::confirm`:
- `expected_fingerprint: str = ""`; the previous `None` skip was removed.
- Every caller (native card, panel card, Mini App) must submit the material
  fingerprint it showed.
- Empty / absent / wrong / stale values are refused with
  `STATUS_UNAVAILABLE`, `reason="preview_changed"`, before the purchase claim.
- A non-empty value must equal both the stored preview fingerprint and the
  recomputed current material fingerprint.
- No parallel confirmation layer was added; the existing preview fingerprint
  and refresh mechanism are reused.

Preserved: indefinite propagation and time-tick stability (see parent
correction), ACL/owner-free, CAS/claim fencing, pricing, payment and vote
contracts, and all user terms.

## Files changed

- `web/api/shop_votes.py` — `ConfirmBody.fingerprint`, pass-through, material
  refresh payload (`refreshed`, current preview).
- `web/app.js` — `shopIntakeConfirmBody()`; confirm body includes the shown
  fingerprint; non-purchased response shows the explanation/current terms.
- `services/shop_moderation_intake.py` — uniform bound-terms requirement,
  removed `None` compatibility.
- `tests/js/shop_ui_test.js` — body/fingerprint + stale-refresh UI unit test.
- `tests/test_shop_moderation_intake.py` — new API stale/same-price target/
  missing-fingerprint/wrong-fingerprint/foreign tests; existing service tests
  pass their preview fingerprint; existing web confirm sends it.
- `tests/test_shop_vote_pin_gate.py`,
  `tests/test_moderation_natural_target_resolution.py`,
  `tests/test_own_bot_identity_and_natural_offer.py` — service-level confirms
  now present the preview fingerprint (same assertions).
- `tests/test_commercial_path_law13_e2e.py` — direct Mini App API path uses
  `ConfirmBody` with the shown fingerprint.

## Verification

- GREEN changed contracts: **264 passed** (intake/pin gate/target resolution/
  handler tests/law13 E2E/parity/shop web/shop JS unit).
- Broad impacted commercial/moderation/panel: **600 passed, 5 failed**; the 5
  are pre-existing on baseline `07dab4544` (3 voting-engine legacy UI/control,
  1 execution-window guard, 1 bot-target wording) and unrelated to fingerprint
  consent.
- JS unit file: 40 passed, 13 failed; the same 13 fail on baseline (14 failed
  before, `shop_ui` was one of them and now passes). They are unrelated older
  JS tests (routing/UI audit/round1025 etc.), not the shop confirm contract.
- RED on baseline `07dab4544` with the new tests present: the 3 new API tests
  (missing, same-price target, wrong fingerprint) fail; `node
  tests/js/shop_ui_test.js` errors because the frontend helper is absent.
  The foreign test passes already because ownership is enforced independently
  of fingerprints; it remains a negative cross-user guard.
- Exact commands/results: `test-run-rev15.txt`.

## Remaining acceptance (not claimed)

Separate non-authoring Playwright + Browser Use acceptance of the rendered
Mini App/desktop/mobile refresh flow, and the full live Telegram/real-LLM/
virtual-payment/vote journey remain for Reviewer/later acceptance. No real
Stars, images, Telegram, browser, Gateway, SSH, production, remote or queue
actions were performed. This correction is not product acceptance.
