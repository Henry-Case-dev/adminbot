# Tests — 2.58.356

## Commands and results

| Scope | Command (from worktree root) | Result | Evidence |
|---|---|---|---|
| Targeted Python | `python -m pytest -q tests/test_lp_final_ui_copy_356.py tests/test_shop_panel.py tests/test_shop_web.py tests/test_shop_avatar_effect.py tests/test_shop_moderation_intake.py tests/test_shop_moderation_intent.py tests/test_shop_outcome_reaction.py tests/test_owner_free_stale_offer_01.py tests/test_shop_price_display_349_01.py tests/test_evol018_prompt_audit.py tests/test_evol009_memory_diagnostics.py tests/test_webapp_agi_ui.py tests/test_webapp_avatars_ui.py` | **598 passed, 1 failed**; failure is pre-existing baseline `test_legacy_shop_buy_free_error_texts` (also fails on base `d41a29229`) | `checks/pytest-targeted.txt` |
| Prompt audit | `python -m pytest -q tests/test_evol018_prompt_audit.py` | **12 passed**; counts 405 files / 96 candidates / 94 closed / 2 allowlist / 0 outside | `checks/prompt-audit.txt` |
| Targeted JS | `node` on `lp_final_ui_copy_356_test.js`, `shop_ui_test.js`, `shop_offer_presentation_ux_test.js`, `shop_checkout_offer_summary_test.js`, `shop_duration_selection_test.js`, `mod_acl_ux_m4a_w2b_history_test.js`, `asap8_v6_p1_d09_panels_test.js`, `round1047_mca17c_ui_test.js`, `evol_glass_seam_test.js` | **9/9 files passed** | `checks/js-node.txt` |
| Node syntax | `node --check web/app.js` | OK | `checks/js-node.txt` |
| Compile | `python -m compileall -q handlers services web tools scripts config bot.py` | OK | `checks/compile-version-audit.txt` |
| Diff | `git diff --check` | OK | `checks/compile-version-audit.txt` |
| Version/schema/factory | `tests.version_contract` + imports `database`, `shop_store`, `shop_votes`, `prompt_registry` | 2.58.356 / migration_max 65 / shop 56 / votes 55 / factory `1ade908a92cc` / computed same / seal `{}` / IMPORT_OK | `checks/compile-version-audit.txt` |
| Playwright web stand | `STAND_URL=... STAND_META=... python evidence/lp-final-ui-copy-2.58.356/scripts/playwright_checks.py` | **99/99**, 0 page/console errors | `checks/playwright.txt`, `json/playwright_checks.json` |
| Browser Use web stand | `browser_exec` executing `scripts/browseruse_checks.py` against port 48022 | **117/117**, 0 page/console errors | `checks/browseruse.txt`, `json/browseruse_checks.json` |
| Telegram simulator | `python evidence/lp-final-ui-copy-2.58.356/scripts/telegram_star_sim.py` | **PASS**, 5 checks, canonical ★ in cards/buttons/preview, no ⭐ | `json/telegram_star_checks.json`, `raw/telegram-render/`, `raw/telegram-sim-runs/` |
| Viewer Playwright | `python evidence/lp-final-ui-copy-2.58.356/scripts/playwright_viewer_checks.py` | **18/18** | `checks/playwright-viewer.txt`, `json/playwright_viewer_checks.json` |

## Baseline comparison

- `test_legacy_shop_buy_free_error_texts` fails on base worktree
  `HOTFIX-SHOP-WRITEGATE-355` at `d41a29229` with the same assertion
  (`Платная покупка временно недоступна.`).
- Earlier broad affected Python run (42 files): 1188 passed, 5 baseline
  failures; the same five fail on base `d41a29229`.
- Full JS suite baseline: 19 failures reproduced on base `d41a29229`; the
  candidate's targeted affected JS files pass.

## Rendered coverage matrix

- 1440×900 / 1280×900 / 390×844 / 320×640 owner/member Web/MiniApp:
  avatar upload label/status and admin checkout; web storefront/checkout star
  glyph; member boot no admin config/status requests or false toast; history
  panel long chat title/close visibility; sleep history legacy skip/filter/raw
  diagnostics/320 px overflow; sleep/nostalgia workspace overview humanization.
- Telegram simulator/viewer: product cards/buttons and personality preview
  rendered by real handlers, canonical ★, no ⭐; local viewer desktop/mobile.
