# Verdict — VIRTUAL-STAND-RESTORE-01 (final Reviewer, stand scope)

- **Date:** 2026-12-12
- **Candidate:** `030696fc8eab0a359cfa241ba7996f1ef2b79648` (tree `27251ff7982c8d66094695dc942ec329534fd6fd`), evidence HEAD `65eb4982a025ccb50d9a4ee2a30b68a3c75c1515`, branch `integration-semantic-stand`.
- **Independent executor evidence:** commit `a00e2fed2f696d41f9e7d768ad61bfab477c3f8e`, `evidence/virtual-semantic-executor-030696f/`.
- **Product base:** `c8465e442149cbce4c296f84bbc2d05045f873b5` (2.58.344); candidate product-path diff `493a3b0fe..030696fc8 -- services handlers web config bot.py` empty; no deletions.
- **Archive:** `16b7c6c8850b1d8e2dac12ca7e54cf3b0866592ca31bd6dbdae859f484a2ee2b`; binding/manifest hashes cross-link.
- **Verdict:** **READY_TO_SHIP (stand scope).** This is not approval of VIRTUAL-SEMANTIC-01 or the moderation media path.

## Resolution of first-review findings

| ID | Status | Evidence |
|---|---|---|
| B1 | Resolved for all reviewed stand paths | strict tests pass; unknown methods raise `UnsupportedTelegramMethod`; populated/executor journey use strict. The exact low-level lenient branch removal was not directly readable (residual). |
| B2 | Resolved | 11 payments tests (independent balances/transactions, invoice links, pre-checkout, successful-payment, refund linked to payment, distinct ids, restart idempotence, GetStarTransactions reconciliation); effect paid 90/90, free 81/81; product diff empty. |
| B3 | Resolved | top-level `mode`/`config.mode`; viewer shows semantic mode; integration tests pass. |
| B4 | Resolved for independent execution; Browser Use residual | executor identity/diff, archive hash, deterministic suite, effect free/paid, populated rerun, viewer HTTP/DOM, secret scan; evidence-only commit. No Browser Use viewport matrix. |
| N1 | Resolved with caveat | run manifest + MANIFEST.sha256; executor verify OK for journey/L1; effect run reports `semantic_report.json`/`transcript.md` as unexpected because written after `run.finish`; listed files hash correctly. |
| N2 | Resolved | Russian titles/labels; old English title gone. |
| N3 | Resolved (partial) | viewer shows real participant names/aliases; nickname JSON fields remain empty; README overclaim not reread. |
| N4 | Resolved | 155 collected / 154 passed / 1 skipped; failed first attempt 152/2/1 preserved. |
| N5 | Resolved | only skip is the opt-in live test. |

## Findings (non-blocking for stand scope)

1. **Separate product gap P2 (not stand scope):** `services/shop_moderation_intent.py:1528-1531` returns `condition_not_applicable` when an L1 plan carries `match_media` into a capability that cannot honour it. Executor: «запрети @u6003 присылать фото и видео на двое суток» → intake `media_restrict`, but preview collecting/`condition_not_applicable`, no `sp:ic`, order, vote, effect or ledger; P3 blocked. Tracked in `MODERATION-FINAL-ACCEPT-01`; the stand correctly displayed the FAIL. Not a stand defect.
2. **Low — saved populated-run viewer gap:** executor viewer checks cover effect/L1/journey runs, not the candidate's saved populated run / 15-check count; the populated scenario was independently rerun and passed. Non-blocking.
3. **Low/medium — Browser Use residual:** no independent Browser Use desktop/mobile/landscape matrix; Playwright live-DOM and HTTP 200/405/404, read-only/traversal/non-loopback/secret-render negative controls pass. The viewer is a local dev tool, not product UI; adequate for stand scope, full Law 11 viewport acceptance not literally closed.
4. **Low — effect-run manifest format:** files written after `run.finish` show as unexpected; listed hashes correct; evidence-format issue only.
5. **Review-access limitation:** the exact candidate worktree was outside this session's readable root; source/oracles resolution rests on executor raw logs, binding hashes and test names. The pre-fix accessible base still contains an opt-in `strict=False` branch; candidate hash changed and reviewed paths are strict; unverified residual, not a confirmed defect.
6. **Info — diff set:** includes `scripts/run_virtual_semantic*.py` and a review artifact beyond the literal docs/tests/support/tools/evidence wording; product paths remain empty.

## Checks actually performed

Read-only review of executor README, MANIFEST, candidate/product identity/diff, candidate-binding, raw pytest/effect/L1/journey logs, run.json/final_state/semantic_report, viewer HTML/HTTP, negative controls, secret scans, first-review findings; cross-checked local refs/logs, run version commits, manifest hashes and the product `condition_not_applicable` path. No tests executed by the Reviewer; no files written.

## Russian outcome

Стенд и локальный read-only просмотрщик восстановлены и подтверждены независимым executor-прогоном: identity/diff пройдены, продуктовый diff пуст, 155/154/1 (единственный skip — opt-in live), effect free 81/81 и paid 90/90, populated-тест перезапущен и прошёл, viewer отдаёт реальные страницы, POST 405 и traversal 404, секреты не найдены. B1–B4 и N1–N5 по стенду закрыты с оговорками: нет отдельного Browser Use/viewport-матрикса для dev-просмотрщика; точный исходный worktree кандидата был вне области чтения Reviewer; сохранённый populated-run не проверялся отдельным просмотром, но сам сценарий перезапущен. Отдельный продуктовый дефект P2 `media_restrict → condition_not_applicable` остаётся в `MODERATION-FINAL-ACCEPT-01` и не относится к приёмке стенда. Вердикт по стенду: **READY_TO_SHIP (stand scope)**; семантический/модерационный полный путь не одобряется.
