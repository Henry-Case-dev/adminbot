# shop-avatar-tier-confirm-01

Builder evidence for `SHOP-AVATAR-TIER-CONFIRM-01` on candidate code commit
`19aa819fbb8a5c4c1ce1c1407b312105b28f368a` (base `817b4d8bf`, deployed product
`1fa059a40` / `2.58.348`). No deployment or real Telegram/Stars action was
performed.

## Fix

- `confirmation_fingerprint` now hashes the tier actually resolved on the
  quoted `offer` (`offer.tier.tier_id`), not the draft's pre-resolution
  `session.tier_id`.
- `preview_for_session` synchronizes the draft `duration_seconds`/`tier_id`
  from the resolved offer before rendering, so the rendered confirm callback,
  the saved draft row and the later confirm all use the same fully resolved
  state.
- Existing callback format (`sp:c:<token>:<price>:<fingerprint>`), optional
  legacy fingerprint behavior, tier selection, owner-free/admin bypass and
  genuine stale rejection are preserved.

## First-click proof (tier-priced avatar, 24 часа / 15 ⭐)

- Member: rendered preview button `sp:c:<token>:15:<fingerprint>` clicked once
  -> no alert, one invoice for 15 XTR, order `awaiting_payment`, quote tier id
  matches the saved draft tier.
- Owner: same first click -> no alert, zero invoices, order
  `authorized_unpaid` / `admin_bypass`, queued execution, result says «Запущено».
- Negative: changing tier price 15 -> 16 before clicking the old preview button
  returns the honest «Условия изменились… Звёзды не списаны.» alert, zero
  orders/invoices, and refreshes the card with price 16 and a new callback.

## Tests

- Targeted shop panel/avatar/intent/web/visual suite (post-fix): `542 passed`
  (`raw/pytest-targeted.txt`).
- All shop tests `tests/test_shop*.py`: `2049 passed`
  (`raw/pytest-all-shop.txt`).
- Base targeted existing suite (`817b4d8bf`): `532 passed`, base failures `0`
  (`raw/pytest-base-targeted.txt`).
- New regression file against base: `5 failed, 5 passed`
  (`raw/pytest-base-new-tests-red.txt`), reproducing the first-click stale
  alert on base.

## Rendered evidence

`panel/cards.json` contains 5 candidate-bound panels built from real product
text/buttons captured through the virtual Telegram transport (not official
Telegram client). Playwright Chromium rendered all 5 at `360×1024` with zero
failures: no overflow, no clipped buttons, no internal tokens/hex service IDs,
expected text/buttons present, contrast >= 4.5 (`panel/render-summary.json`,
`panel/png/*`). The avatar emoji glyph renders as an empty box in local
Chromium font fallback; captured product text keeps it as-is; ⭐ is shown as ★
only in local HTML.

## Reading order

1. `identity.json` — candidate/base/deployed identities, file hashes, environment.
2. `checks.json` — panel state assertions plus test/render summaries.
3. `panel/cards.json`, `panel/render-summary.json`, `panel/png/` — captured cards and rendered checks.
4. `raw/` — raw pytest/render/build logs; `source/candidate.diff` — exact code/test diff.
5. `SHA256SUMS` — package integrity.
