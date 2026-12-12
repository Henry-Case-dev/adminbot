# COMMERCIAL-PATH-LAW13-01 — R1/R2 correction

Reserved revision: 12, token `4c6e95ee-ef47-44c2-aac1-8ead305de83c`
Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/commercial-confirm`
Author candidate: `84143df38c6ba4c96a03ee0d7e868f97c6f11b91`
Head at start: `07dab454415ac1def02e54127433e21a58375dbe`
Correction commit: **`c63e8d8302cb6f9ecd199f1efd228192d4c78b47`**

Read: `/workspace/adminbot/evidence/commercial-confirm-review/review-84143df38.md`
(R1 P2, R2 P1).

## R1 — foreign confirm/cancel must not strip the author's card

`handlers/shop_votes.py::shopmod_callback`:

- `shopmod:ok:<session>[:fp]` now handles `STATUS_NOT_OWNER` before the
  material-change branch: it answers with an alert and returns **without**
  `edit_reply_markup`. The shared card keyboard survives a foreign click.
- `shopmod:no:<session>` does the same for `STATUS_NOT_OWNER`; only a real
  `cancelled`/`purchased` outcome removes the keyboard.
- `STATUS_NOT_OWNER` was removed from the generic strip set.
- A stale-material refresh now also guards a `NOT_OWNER` result from
  `refresh_preview`, so a foreign stale click cannot re-render or strip the
  author's card.

The lifecycle paths (`shopmod:cancel`, `ownerok`, `ownerno`) already kept the
card on `not_owner`; unchanged.

## R2 — unbound/stale callbacks cannot confirm unseen terms

`services/shop_moderation_intake.py::ShopModerationIntake.confirm`:

- Contract is now explicit:
  - `expected_fingerprint=None` — caller presents no card (internal
    programmatic continuation; the authenticated web `/confirm` path keeps
    working as before);
  - `expected_fingerprint=""` — a real **unbound** callback (legacy card or
    hand-crafted button). It proves nothing about visible terms, so it is
    refused with `STATUS_UNAVAILABLE`, `reason="preview_changed"`;
  - a non-empty value must equal **both** the stored preview fingerprint and
    the newly recomputed material fingerprint.
- The comparison block used to be skipped for the empty string
  (`if expected_fingerprint:`); it is now entered for every card callback and
  rejects `not submitted_fp or not stored_fp or mismatch`.
- On refusal the existing handler paths (`handlers/shop_votes.py`,
  `handlers/shop_panel.py::_handle_intake_confirm`) call `refresh_preview` and
  render the current card with its new fingerprint. No order, invoice or
  effect is created before the user clicks that fingerprint.

Preserved unchanged: indefinite propagation (`duration=None`, `indefinite`
flag), material fingerprint fields (price/effective price/tier/authorization/
conflict/policy/restriction state), pricing, ACL/owner-free privilege, CAS
revision/claim fencing, and all user terms.

## Alternate entry points inspected

- `handlers/shop_votes.py` — native callback parser; unbound 3-part
  `shopmod:ok:<session>` now reaches `confirm` as `""` and is refused.
- `handlers/shop_panel.py::_handle_intake_confirm` — panel `sp:ic:<token>`
  without fingerprint is normalized to `""`; the same refusal + refresh path
  applies (verified handler-level).
- `handlers/shop_panel.py::_continue_tier_wait` — passes the actual preview
  fingerprint (non-empty), unchanged.
- `handlers/shop_panel.py::_handle_confirm` — delegates intake products
  without a fingerprint; with the strict service this now refreshes instead of
  charging. This legacy `sp:c` branch is not rendered for intake products
  (`services/shop_panel.py::intake_view` emits `sp:ic:<token>:<fp>`), so normal
  behavior is unchanged and fails closed.
- `web/api/shop_votes.py::shop_confirm` — authenticated Mini App
  `session_id` API, not a card callback. It omits the argument (`None`) and
  therefore keeps the pre-existing direct flow; the Mini App always renders
  the preview returned by its own `/describe`, and its sessions are not shared
  with the group panel card. Closing this surface with a presented fingerprint
  would require a web API + `web/app.js` contract change, outside this
  correction's authorized write set; flagged for the assembler/Reviewer.

## Tests (handler-level RED/GREEN, not service-only)

Added to `tests/test_commercial_confirm_law13_01.py`:

1. `test_foreign_confirm_and_cancel_keep_the_author_card` — real
   `ShopModerationIntake` + real `shopmod_callback`; foreign confirm and
   cancel leave `message.edited` unset; the author then confirms successfully
   (one invoice/order).
2. `test_unbound_and_stale_callbacks_refresh_without_charge` — real intake,
   same-price (`5000 ⭐`) target edit changes the fingerprint; the 3-part
   unbound callback and the old-fingerprint callback both re-render the
   current card, create no order/invoice and leave the session `preview`; the
   fresh rendered fingerprint then purchases `target_user_id=5100`.
3. `test_panel_unbound_confirm_requires_the_fresh_fingerprint` — real panel
   callback/parse path; `sp:ic:<token>` without fingerprint refreshes, charges
   nothing; the rendered fresh `sp:ic:<token>:<fp>` charges once.

RED evidence: all three fail with the correction source reverted; GREEN:
22 passed in the two handler test files. Broad impacted regression set:
782 passed; the 5 failures are the same pre-existing failures reproduced on
the unmodified author candidate. Details in `test-run.txt`.

Existing fixtures that used a fingerprintless `sp:ic` merely to reach the
claim/race boundary now pass the actual seeded fingerprint (no assertions
changed): `test_moderation_cancel_race_01.py` (13), `test_shop_panel.py` (2),
`test_shop_natural_purchase.py` (2), `test_shop_release_258298.py` (1).

## Scope / not claimed

- Writes: only `handlers/shop_votes.py`,
  `services/shop_moderation_intake.py`, the directly required tests above, and
  this evidence directory. No main/integration/shared-tree edits, no browser,
  Gateway, SSH, production, deploy, remote or queue access.
- No real Stars, real image generation, live Telegram or UI acceptance was
  run or claimed. This correction is not permanent-ban product acceptance.
- Remaining independent acceptance: Reviewer re-run; live natural free/paid
  permanent-ban journey through real LLM, preview, payment, vote, restriction
  state, refund/rejection, concurrency/recovery; Playwright + Browser Use UI.
