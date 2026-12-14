# moderation-owner-ban-347

Краткий указатель к evidence пакету MODERATION-OWNER-BAN-ACCEPT-01.

- **Primary verdict: PASS** — владелец на `6bc4810a` выполнил обычный бан (1 час и бессрочно) через реальный Dispatcher/L1/intake/panel/order/vote/effect; owner-free, order delivered, ledger/refund чистые, ровно одно уведомление, restart сохраняет restriction без повторного эффекта.
- **Neighbor verdict: PARTIAL** — mute и media_restrict PASS; natural unban упирается в `target_not_member`; delete-new не проверен из-за внешнего LLM-таймаута.
- **Deploy:** не выполнялся; production/Telegram/Stars не затрагивались.

Читать:
1. `RESULT.md` — полный русский отчёт, шаги, counts, gaps.
2. `identity.json` — точный candidate/tree/version/hashes/model/owner hash.
3. `checks.json` — curated machine checks; точный executor report — `raw/executor_report.json`.
4. `raw/run.log`, `raw/llm_calls.json`, `raw/runlog/` — фактические события, ответы модели, финальное состояние.
5. `screenshots/` — карточки 360/1024 (локальный рендер фактических текста/кнопок, не официальный Telegram).
6. `SHA256SUMS` — контроль целостности.
