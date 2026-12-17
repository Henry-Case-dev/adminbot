# RESULTS — SHOP-UX-COPY-CORRECTION-01 (2.58.357)

## Identity
- Base: `864e7a2bda60e493f7b03e5531f6545375727e6b` (2.58.356, product `135279bcc7ec22b7a686698c04dbd5b85b19e530`)
- Candidate product code: `bc652da56a21a8057b86640807d076b7e4e4c6cd`
  (tree `96c1290e9b49da5db3dc6666cb5aba4df1cd9bc6`), branch `fix/2.58.357-shop-ux-copy`
- Version: `2.58.357`; schema unchanged: global user_version 65, shop 56, votes 55
- Prompt identity unchanged: factory `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, audit `405/96/94/2/0`
- Worktree clean at rendered acceptance (`dirty=False`); product logic, prices/authorization/order/vote/persistence contracts, timers and Law 14 prompts unchanged.

## Delivered
- Telegram shop main menu and submenus (`Личность`, `Поручения`, `Модерация`, `Аватар`, `Генерации`) aligned to the owner reference copy/layout, with enabled-only service lines/buttons, dynamic current-chat prices, factual owner-free display, hidden unavailable/disabled tariffs, canonical `★`, and one concrete unavailable reason (moderation vote unavailable included).
- Checkout/downstream screens cleaned across panel/intake/moderation/avatar/task/vote/image/auction paths: short stage instructions, parsed action/target/term/conditions confirmation, edited-field clarifications, wait/confirm/error/cancel/completion screens without technical IDs/JSON/template filler; existing behavior, limits, timers, foreign-message and parallel-checkout protections preserved.
- Active services/history separation: main menu shows compact active services of the current chat; `Мои активные услуги` is personal; `Мои покупки` is personal purchases; `История услуг` respects existing chat-history access policy and excludes private products. Long/indefinite services show content/state/term humanly; completed/replaced services do not linger as active.
- Version/docs/changelog bumped to `2.58.357`; regression tests updated and focused contract tests added.

## Verification
- Broad affected Python suite: `2411 passed, 2 failed`; both failures reproduce on base `864e7a2bd` (`test_d_owner_bypass_waives_payment_not_vote_or_checks`, `test_k_execution_error_after_approval_refunds_and_never_claims_applied` in `test_commercial_path_law13_e2e.py`). No new failures.
- New focus file `tests/test_shop_ux_copy_correction_01.py`: 8 passed.
- Targeted JS (`tests/js/shop*.js`, `moderation_preview_selector_test.js`, `lp_final_ui_copy_356_test.js`) and `node --check web/app.js`: passed.
- Rendered populated virtual Telegram simulator (`scripts/telegram_shop_copy_sim.py`, real Dispatcher/handlers/stores via `tests/support/virtual_telegram_sim.py`): 7 runs, 41 checks, 0 failed — paid member, owner-free, disabled/unavailable, active/history separation, moderation clarification/cancel, published vote controls, legacy+panel owner-free avatar.
- Existing read-only viewer rendered HTML for all 7 runs: 150 viewer checks passed (desktop 1440x900 + mobile 390x844), 14 screenshots, 0 page/console errors, no overflow/clipped buttons, no legacy `⭐`, no forbidden technical/template tokens.
- `git diff --check` and compile checks passed on candidate; exact file hashes in `SHA256SUMS`.

## Honest limits / not claimed
- No production deploy, no official Telegram client, no live Telegram/Stars/provider calls; local isolated simulator + read-only viewer evidence only.
- Independent non-author visual acceptance and a real test-chat live pass remain separate follow-up checks; this package does not claim final reviewer approval or owner routine QA.
