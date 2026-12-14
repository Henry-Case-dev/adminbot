# moderation-owner-ban-347-r2

Independent non-author acceptance evidence for MODERATION-OWNER-BAN-ACCEPT-01 on exact candidate `bf73c1becca6b596aa29f2162d7d90a466c7ce50` (tree `d0c8a05c2791b7dbc55d5c1bb119eefc776bd584`, code fix `e7c4d68b`).

- **Primary owner ban: PASS** — часовой и бессрочный бан, owner-free, 3/0, точные сроки, `delivered/admin_bypass`, 0 ledger/refund, одно уведомление, restart без дублей.
- **Natural unban known banned U11: PASS** — preview `unban` без `target_not_member`, confirm 3/0, реальный unban, target `member`, 0 ledger/refund.
- **Neighbors: PASS** — mute, unmute numeric, media restrict, media allow alias, delete-new preview (без order/invoice до confirm), forward/unknown/left negatives.
- **Два честно зафиксированных наблюдения:** plain numeric target answer в альтернативном продолжении и один model-dependent false claim в ambiguous-варианте длинного сценария; fresh focused ambiguous — PASS.
- **Deploy:** не выполнялся; production/Telegram/Stars не затрагивались.

Читать:
1. `RESULT.md` — полный русский отчёт, шаги, counts, gaps.
2. `identity.json` — candidate/tree/version/materialization, hashes, model, session `ses_d8b23558effekaoMroNJxRg7m6`.
3. `checks.json` — curated machine checks и наблюдения; точные отчёты — `raw/full_report.json`, `raw/unban_report.json`, `raw/ambiguous_report.json`.
4. `raw/runlog_*/` и `raw/*_run.log` — фактические события, ответы модели, финальное состояние.
5. `screenshots/` — natural-unban preview/result и finite/indefinite/no-target карточки 360/1024; локальный рендер фактических текста/кнопок, не официальный Telegram.
6. `SHA256SUMS` — целостность.

Все счётчики привязаны к exact `bf73c1be`; виртуальные Telegram/Stars и реальный продуктовый LLM различены в `RESULT.md`.
