# MODERATION-PRICING-01 / COMPOSITION-F1-r4 — F3 durable term, F5 second await, own-bot edit

Builder engineering evidence (not independent approval, not full pricing DONE).
Revision 61, token `08aa69f8-766f-4eb9-827f-6d387fcc1c90`.
Continues in the registered `a68` worktree. r3 code/evidence
(`a68` / tree `c0f592c8…`) is frozen and untouched.

## Candidate binding

| field | value |
|---|---|
| BASE | `a68a9ff537e21d1b6f849aa12ad17acdf57aad24` / tree `c0f592c8560d67275210a4109d84b22440753d19` |
| r4 product commit / tree | recorded in `candidate.json` |
| r3 product | `ca0f2b9e…` / `625423de…` (unchanged history) |
| independent 8277 evidence | untouched; not rebound |

## Defects fixed (three, one intake owner)

### F3 — one durable canonical duration

`_preview` canonicalized the typed intent's duration to the live tier term,
but the nested `params` had been built from the pre-canonical intent and was
persisted beside the flat canonical value. The session then held two different
durations. Fix: after canonicalizing the intent, rebuild `params` from that
same canonical intent (`_target_params`), so the preview, flat intent, nested
params, confirm quote and execution read one server-owned term. Indefinite
stays `indefinite=true` + `duration=None`; structured terms/target/schedule
are preserved.

### F5 — second confirm await

`shopConfirmIntake` awaited `loadShopOrders()` after a successful confirm and
then called `shopCloseCheckout()` without rechecking `shopOfferEpoch`. If the
user opened a new card during that second await, the old completion reset the
new card. Fix: the post-await busy/close mutations are guarded by the epoch the
confirm claimed. A committed order is preserved; only the stale card reset is
suppressed.

### Own-bot edit reply

`edit_field(field="target")` dropped a bot reply via
`current_reply = None if reply_is_bot else reply` before the canonical
resolution, so a bare own-bot identity became a clarification asking for a
nickname. Fix: an own-bot edit reply with **no replied message id** and no
explicit human name is an explicit target choice; it is refused through the
existing `_refuse_own_bot` boundary (SESSION_CANCELLED, `target_own_bot`, no
order/invoice). A bot-card reply (message id present) keeps the “ask, don’t
cancel” behavior, and a human named by the edit text still wins. No phrase
heuristics or new classifier.

## Verification

### RED on frozen a68

- F3: `test_web_duration_canonical_duration_is_durable_one_representation`
  fails with `assert 86400 == 259200` in the persisted nested params
  (`artifacts/test-logs/red-a68-f3-ownbot.txt`).
- Own-bot: `test_changing_human_target_to_bot_is_refused_not_restored` fails
  in the same a68 run (clarification instead of `target_own_bot`).
- F5: `SHOP_APP_JS=<a68 app.js> node tests/js/shop_duration_selection_test.js`
  fails with “новый оффер во время второго await не сбрасывается старым
  confirm” (`artifacts/test-logs/red-a68-f5.txt`).

### GREEN on r4

- Affected Python suites: **408 passed** (`test_shop_duration_selection_01`,
  `test_shop_moderation_intake`, `commercial_confirm_law13_01`,
  `moderation_duration_handoff_01`, `shop_editable_preview`,
  `commercial_path_parity`, `shop_moderation_intent`,
  `shop_vote_composition_corrective`, `shop_panel`,
  `moderation_interaction_live_01`, `shop_web`,
  `moderation_natural_target_resolution`,
  `own_bot_identity_and_natural_offer`). The former assembly-baseline own-bot
  failure now passes.
- JS: `SHOP-DURATION-SELECTION-OK` (includes the F5 second-await test),
  `SHOP-CHECKOUT-OFFER-SUMMARY-OK`, `SHOP-UI-OK`,
  `SHOP-CHAT-CONFIG-WEB-OK`, `METHODS-DUP-KEYS-OK`.
- Real rendered app (Playwright desktop/mobile + real PG/SQLite/intake/
  payment, port 8920): **134/134 passed**
  (`artifacts/ui_summary.json`), covering F2 selection, F3 same-id duration,
  F4 free→paid, F1 stale 75/free, mobile and foreign/stale FP. 18 preview
  responses in `artifacts/wire_extract.json`.
- Screens: `screens/desktop-buyer-selected-90.png`,
  `desktop-buyer-same-id-120.png`, `desktop-buyer-free-to-paid-75.png`,
  `desktop-buyer-stale-75.png`, `desktop-buyer-stale-free.png`,
  `desktop-buyer-tiers-50.png`, `desktop-buyer-purchased-90.png`,
  `mobile-buyer-selected-90.png`.

## Preservation / limits

- `a68`/`c0f592` and all r2/r3 evidence and the independent 8277/134 evidence
  are untouched; no assembly tree write.
- No claims/store/finance/planner/calendar/Gateway/Harness/source-config
  writes; no live/remote/deploy/version bump/cleanup apply/removal.
- This is not independent approval and not full pricing DONE. Pending
  independent Reviewer and separate UI executor on the frozen r4 candidate.
- Retained scratch:
  `/scratch/runs/b09e23f3a1543f6e/MODERATION-PRICING-01-bc1824de100d/probe-d88695adec`
  (50 MB: frozen r4 server state, isolated PG/SQLite, full wire, logs,
  screenshots; owner Builder; purpose: r4 reproducibility until independent
  acceptance). App/PostgreSQL/browser stopped; no recursive cleanup.
