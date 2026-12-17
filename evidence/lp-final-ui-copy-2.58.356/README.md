# LP-FINAL-UI-COPY-356-01 — release 2.58.356 evidence

Forward candidate for **2.58.356** on top of deployed 2.58.355 baseline
`d41a2922981147a808890fb1bec5e9128fe4cc87` (product
`04a1bab1a3189611273501ade366fe0a0cafef1f`).

- Product candidate: `135279bcc7ec22b7a686698c04dbd5b85b19e530`
  (tree `881975ee5eac5dae9508632a0b6d91a1194f3712`)
- Branch: `fix/2.58.356-lp-final-ui-copy`
- App version: `2.58.356`
- Schema unchanged: global `PRAGMA user_version` 65 / shop schema 56 /
  votes schema 55
- Prompt identity unchanged: `FACTORY_SET_SHA256_12 1ade908a92cc`,
  `seal_integrity {}`, audit pin `405/96/94/2/0`
- Surface: isolated local real-candidate app stand + virtual Telegram
  simulator/read-only viewer. External PostgreSQL/Telegram/Stars/LLM boundaries
  are simulated. **NOT official Telegram, NOT production.** No deployment,
  no live Telegram/Stars/image-provider call, no workflow marking, no final
  approval in this package.

## Delivered scope

1. **SHOP-AVATAR-OWNER-COPY-01 (done):** human owner-facing avatar copy in
   the API save note, admin upload label and saved state; internal `asset_id`
   API/client field preserved; admin/free checkout footer now states the real
   next state (`После запуска результат и статус появятся в разделе «Покупки».`)
   while the paid Telegram Stars warning is unchanged.
2. **SHOP-STAR-GLYPH-01 (done):** canonical `★` (U+2605) emitted across
   Telegram panel/commercial-display/intake/avatar/vote surfaces and web
   price/card/button surfaces; stored/legacy `⭐` (U+2B50) remains parsed and
   normalized (moderation intent free detection, outcome-reaction money marker,
   web conversion, intake renderer). Numeric prices/API values unchanged.
3. **WEB-MEMBER-BOOT-403-TOAST-01 (reproduced and fixed):** ordinary-member
   boot had no `/api/config/keys/status` call but did show three false red
   `Доступ запрещён…` toasts from admin-only status loaders (adjacent vitrines,
   dossier feed, activity). Root cause fixed by gating those loaders to global
   admin and hiding the admin-only activity card from members. Rendered member
   boot now has zero admin-only API requests, zero false toasts, working
   storefront/checkout; admin screens/errors remain intact.
4. **ADMIN-UI-LEGACY-DEBT-01:** the functional truthfulness fix for historical
   `memory_dream_log` rows with `kind='skipped'`, `status='budget_skip'` and
   `cluster_id IS NULL` is included (row API additive `skip_origin`, UI label
   `пропущено: сон был выключен (старая запись)`, DB rows not rewritten). The
   already-made cosmetic fixes (history header title/scope constraint, 320 px
   sleep-history filter stacking, humanized kind/chat/status fields with raw
   diagnostics expanders, removal of unused `oversightDeepReasonLabel`) are
   retained as working changes. Per owner amendment, remaining purely
   cosmetic/compositional old-admin polish is formally **deferred/transferred
   to EPIC-ADMIN-UI-REDESIGN**; `ADMIN-UI-LEGACY-DEBT-01` is not claimed DONE
   here.
5. **Version/docs:** `config/settings.py`, catalog meta, README and CHANGELOG
   updated for 2.58.356 with rollback baseline and unchanged schema/prompt
   statements.

## Rendered verification (candidate-bound)

| Driver | Checks | Passed | Failed | Screenshots |
|---|---:|---:|---:|---:|
| Playwright Chromium (fresh headless) | 99 | 99 | 0 | 21 |
| Independent MCP Browser Use (own Chromium) | 117 | 117 | 0 | 19 |
| Playwright Chromium on Telegram simulator viewer | 18 | 18 | 0 | 2 |
| Local Telegram simulator scenario checks | 5 | 5 | 0 | rendered HTML in `raw/telegram-render/` |

All rendered checks had 0 page errors and 0 non-resource console errors; both
drivers covered 1440/1280 desktop and 390/320 mobile where applicable:
avatar admin upload/flow; web price/star surfaces; owner/member checkout copy;
history panel long chat title; sleep history legacy-skip/filter/320 px layout;
humanized sleep/nostalgia workspace overview; member boot; Telegram
cards/buttons/preview star glyph.

## Tests / audit

- Targeted Python suite: **598 passed, 1 failed** — the one failure is the
  pre-existing baseline failure `test_legacy_shop_buy_free_error_texts`
  (verified identically failing on base `d41a29229`).
- Prompt audit: **12 passed**, counts `405/96/94/2/0`.
- Targeted JS: **9/9 test files passed** (`node --check` OK).
- `compileall`: OK; `git diff --check`: OK; version contract/import smoke:
  OK (2.58.356 / v65 / shop56 / votes55 / factory `1ade908a92cc` / seal `{}`).
- Full JS suite has pre-existing baseline failures (same 19 failures observed
  on base `d41a29229`), not introduced by this change; targeted affected files
  pass.

## Files

- `scripts/` — reproducible local stand, Playwright, Browser Use, simulator
  and viewer check scripts.
- `json/`, `checks/`, `png/`, `raw/` — machine-readable results, command
  outputs, screenshots, virtual simulator run/render artifacts.
- `RESULTS.md`, `FINDINGS.md`, `TESTS.md`, `identity.json`, `commands.txt`,
  `SHA256SUMS`.

## Limits

Local isolated simulation/stand only; no official Telegram client, live
Telegram/Stars, real external image provider, production deployment or owner
routine QA. Cosmetic old-admin redesign items are deferred to
`EPIC-ADMIN-UI-REDESIGN` per owner amendment. No workflow status was changed.
