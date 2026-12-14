# MODERATION-REVERSE-RENDER-EXEC-01 — rendered acceptance evidence

- **Task:** MODERATION-REVERSE-RENDER-EXEC-01 (independent non-authoring executor; MODERATION-REVERSE-RENDER-347 evidence).
- **Date:** 2026-12-14.
- **Candidate:** `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` (tree `3c1c32238f2a9aa9236cb82422c66f37996cbc26`, APP_VERSION `2.58.347`, SHOP_SCHEMA_VERSION `55`).
- **Product/tests/source/queue/deploy/production writes:** none. Only this new evidence directory was written; production `/var/www/admin_bot` was read-only and remained at exact candidate `aa245e0ca`, clean, service active. No deploy, restart, real Telegram, real Stars or owner QA.
- **Result:** **PASS — 10 scenarios, 198/198 checks, 0 failed, 46 real product LLM calls**.
- **This document is evidence, not approval.** It is candidate-bound input for independent review.

## Quick index

| Path | Contents |
|---|---|
| `RESULT.md` | Full Russian report: identity, method, contract checks, former-defect closure, visuals, gaps, reproduction. |
| `identity.json` | Candidate/tree/version, materialization, production read-only check, file hashes, runner/renderer hashes, model, per-report hashes, totals. |
| `checks.json` | All 198 checks with names/status and compact expected/actual; full values in `raw/reports/*.json`. |
| `raw/reports/` | 10 final runner JSON reports (candidate aa245e0ca, dirty=false, virtual Telegram, real product model). |
| `raw/runlogs/` | 10 final `vtsim-*` run directories (`run.json`, `events.jsonl`, `timeline.md`, `summary.json`, `final_state.json`). |
| `raw/retained-attempts/` | Earlier harness/model-adaptation attempts retained honestly; all harness expectation or route-correction issues, not product defects. |
| `raw/secret-scan.txt` | Credential-value scan result (PASS, matches=[]; values never printed). |
| `runner/run_reverse_347.py` | Exact runner used on VPS; SHA-256 `8f64a4035d53fdcc8bbdc352eb0ae7a136792dbc4bbb1030d04aabc5315e241f`. |
| `render_evidence.py` | Local HTML/Chromium renderer; SHA-256 `283ac3a984eb4efceb2436c2b5c4189f632ec0c1386890f7866b5eacb2ab0ce0`. |
| `screenshots/html`, `screenshots/png`, `screenshots/index.json` | Actual captured card/keyboard/alert reconstructions at mobile 360 and desktop 1024; 16 PNGs, all `overflow_x=false`. Not an official Telegram client. |
| `COMMANDS.md` | Exact reproduction commands and identity verification. |
| `SHA256SUMS` | Hashes of every package file except `SHA256SUMS`; verify with `sha256sum -c SHA256SUMS`. |

## Short outcome (Russian)

На точном продукте `aa245e0ca` (2.58.347) все обязательные проверки прошли:

- редактор действия для открытого `media_restrict` не содержит `unmute` / `media_allow` / `media_unrestrict`, сохраняет соседние значения и точные callback keys `sp:ifa:<token>:<cap>`;
- stale reverse callbacks (`unmute`, `media_allow`, `media_unrestrict`) дают точный alert, durable-строка/fingerprint/revision/updated_at и карточка не меняются, заказов/invoice/precheckout нет; alias `media_unrestrict` распознан;
- **бывший дефект закрыт:** при `awaiting_edit_action` и реально ограниченной цели (`restricted`, фото/видео запрещены) reply на live-карточку с обратной просьбой получает точный отказ pre-L1 handler; durable-строка (capability, pending/intent, fingerprint, revision, updated_at) байт-в-байт не изменена, SQL trace = 0 statements/0 writes, карточка не переписана, заказов/invoice/precheckout не создано; callback даёт тот же точный текст; соседний forward edit (`mute`) через тот же reply path продолжает работать в той же сессии;
- natural reverse из открытого редактора участника создаёт новую независимую сессию `media_allow` на цель 6003, цена 0, старое окно удалено (`message_deleted`), старый durable checkout не изменён, новый independent order исполнен (`media_allow`, `media-allow:6003`, `applied`, 3/0, цель снова `member`);
- контроли target/duration/sibling, wrong-target, foreign callback, stale after new, restart и полный Dispatcher reply-path проходят; визуальные карточки/клавиатуры/alerts отрендерены локально на 360 и 1024 без горизонтального переполнения.

Главные честные ограничения: это виртуальный Telegram-симулятор и локальная HTML-реконструкция, не официальный клиент; `show_alert` флаг не записывается симулятором (проверен текст alert и исходник `alert=True`); состояние `awaiting_edit_action` подготовлено явно (как в регрессии Builder) после отрисовки реального редактора действия, а pre-L1 handler вызван напрямую с реальным Telegram-подобным Message; полный путь через Dispatcher дополнительно проверен отдельным сценарием и даёт безопасный новый независимый checkout без изменения старой строки. Подробности — в `RESULT.md`.
