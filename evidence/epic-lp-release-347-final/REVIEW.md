# Independent final review — EPIC-LP-RELEASE-01, 2.58.347 candidate

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8aedda1dffegTD0XZ4rVSKnYR` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-release-347` at exact candidate
> `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate to record:** `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`
(product merge HEAD `4a30eb9109a57544039b0d432b391887aa581f7a`, tree
`ba12ef8d5470e2552446e14c9194cb3933f13128`; base release candidate
`5c4d86729ddad27c97e064be6534ef2963542c40`).

**Required visual_review scopes:**

- `Telegram: модерация и магазин после обновления 2.58.347`
- `Админка: мобильная 320/390 обрезка таймеров магазина`

**Recommended review_ref:** `evidence/epic-lp-release-347-final/REVIEW.md`.

## What was independently verified

- **Identity / ancestry / remote ref:** `.review-release-347` HEAD is
  `aa245e0ca…`; `refs/heads/release/2.58.347-final` and
  `refs/remotes/origin/release/2.58.347-lp-fixes` both point to
  `aa245e0ca…`. `5c4d8672` is confirmed ancestor. Product diff vs
  `5c4d8672` is exactly 5 unban files (`services/addressee_resolution.py`,
  `participant_directory.py`, `shop_moderation_intake.py`,
  `shop_moderation_intent.py`, new
  `tests/test_moderation_unban_banned_target_347.py`) plus docs-only
  `README.md`; no deletions. All other product files equal `5c4d8672`.
- **Version / schema / constraints:** `APP_VERSION = 2.58.347`
  (`config/settings.py`, meta pin
  `plans/docs/param-registry-round1025.meta.md`); global migration head
  `_SCHEMA_VERSION_OBLIGATION_EFFECTS = 63`; `SHOP_SCHEMA_VERSION = 55`; no
  DDL/new migration, no prompt/owner-settings/product-config changes in
  assembly; excluded event-context `14d5d4229` and limits `1cd61431c` are not
  ancestors. Rollback target `70a34a62` (2.58.346) confirmed
  schema-compatible/code-only.
- **Merges / approved branches:** evidence confirms source commits
  `a01add4f3` (unban fix, REVIEW `f8aa5f04…`), `e5299a0d4` (owner ban/unban
  r2, REVIEW `01f0afd4…`), `db3cadab8` (exact-70 shop re-run, REVIEW
  `7f496217…`) and `14a109f4e` (README) are ancestors of HEAD, evidence dirs
  intact. Final candidate's 5 unban product blobs equal approved
  `bf73c1be`.
- **Correctness / scope:** read actual 5-file unban changes: `allow_banned`
  is opt-in, defaults false, admits only live `kicked`/`banned`; reverse
  admission derives from formal `moderation_interaction.REVERSE_ACTIONS` via
  `is_reverse_capability`; forward actions, `left`, unknown users,
  ACL/payment/shop-origin protections unchanged. `verify_target`/preview/
  confirm/edit/numeric-answer paths pass reverse allowance consistently.
  Final-candidate evidence logs: unban 11 passed; adjacent moderation 215
  passed; JS shop suite 6/6 exit 0; node-check and compileall exit 0;
  whitespace check clean on product. Pre-existing 5 moderation + other
  baseline failures are base-identical/non-regressions; prior combined run
  had candidate-only failures = 0.
- **Visual evidence:** inspected representative rendered artifacts and
  reviews:
  - moderation cards preview/confirm/result 360/1024, PW+BU, 240/240 PASS,
    correct 60-min p2 timer, no overflow/tokens; rendering UI files are
    byte-equivalent to final candidate (`services/shop_panel.py`, handlers,
    vote lifecycle/markup unchanged by final diff);
  - owner ban/unban r2 on exact approved blobs: 109/109 primary, 48/48
    natural unban, 125/125 neighbors; inspected natural-unban preview/result
    and ban screenshots 360/1024 — readable, truthful wording/buttons, no
    clipping;
  - exact-70 shop re-run on base release candidate `5c4d8672` with same
    `web/app.js`/`app.css`/shop UI: 462/462 checks, Escape 16/16 PW+BU,
    owner 320 status row not clipped, no overflow; CSS 320 final review on
    exact CSS `ec205482…` confirms 320 clip fixed (`right=299 ≤ kv=312`),
    390/1280 clean, 121 tests passed; product CSS unchanged in final
    candidate.
- **README:** docs-only change, version/runtime facts consistent; no product
  logic/runtime effect.

## Blocking findings

None.

## Disclosed non-blocking gaps / honest boundaries

- No official Telegram client/WebView/Mini App, no real Stars/payment/refunds,
  no production deploy yet; visual artifacts are isolated local
  Chromium/PW/BU renders with real product handlers/LLM where stated.
- Prior disclosed narrow visual gap remains: independent Browser Use was not
  separately captured on admin-settings 320/390 timer row fixed CSS
  (Playwright exact-fixed CSS proof plus exact-70 PW+BU on final CSS/390/320
  surfaces cover scope; prior `REVIEW-FINAL.md` approved).
- Prior non-blocking observations on plain numeric target continuation and
  model-context-dependent ambiguous reply remain recorded; no order/effect
  created.
- Event-context and limits-removal changes intentionally excluded from this
  release.

## Post-deploy expected verification (DevOps/live smoke)

1. Confirm deployed ref/commit equals recorded candidate/product merge HEAD
   and deployed tree; service active, `/healthz` OK, journal free of
   startup/runtime errors; `APP_VERSION=2.58.347`; schema
   `user_version=63`, `SHOP_SCHEMA_VERSION=55`; no new migrations;
   prompts/owner settings untouched.
2. Run targeted live smoke in authorized environment/test chat: owner ban +
   natural unban of known banned participant, forward action refusal on
   banned/left target, shop Mini App/Web `/web/#/shop` and `/web/shop`
   Escape/close behavior, mobile 320/390 admin timer row rendering; verify
   actual delivered result/vote/effect and no duplicate effects after restart.
3. Run `python manage.py disk audit` / `disk cleanup --apply` per deployment
   hygiene; keep rollback ready to `70a34a62` (code-only).

## Russian outcome

Кандидат `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` — чистая сборка
2.58.347: влиты только ранее одобренные изменения, финальный дефект разбана
исправлен в утверждённом объёме, тесты и независимые свидетельства
подтверждают отсутствие регрессии и визуальных дефектов; обязательные
ограничения (реальный Telegram/WebView/Stars и фактический deploy) честно
зафиксированы для этапа DevOps. Блокирующих замечаний нет; готово к
контролируемой доставке после независимого деплой-смоука.
