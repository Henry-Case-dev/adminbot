# Gaps и неподтверждённые свойства

1. **Production не затрагивался:** в этой Builder-задаче не было deploy,
   restart, production writes, миграций на production или чтения/изменения
   живого голосования. Все проверки — isolated/temp SQLite, детерминированные
   и approved-branch evidence; production preflight/backup — evidence из
   approved P0A-ветки (`evidence/p0a-vote-preflight-2026-12-16/`).
2. **Backup-файл P0A недоступен в контейнере:** `backup-checksum.txt` ссылается
   на путь production backup (`/var/www/admin_bot/backups/...`), которого нет в
   контейнере; хеш нельзя перепроверить здесь. На деплое обязательна свежая
   проверенная копия и read-back restore (см. `deployment-gate.md`).
3. **Живой исход активного голосования и live F01:** не наблюдались и не
   выполнялись; при деплое проверить сохранность IDs/deadline/бюллетеней/пина/
   эффекта; если deadline наступит — оформить отдельный durable follow-up и
   проверить фактический итог/эффект, не выставляя PASS заранее.
4. **Реальный Telegram/Stars/APINet/провайдеры:** live smoke, реальные
   Telegram/Stars, реальные вызовы APINet/NanoGPT/OpenRouter не выполнялись;
   zero-APINet-chat проверен тестами/роутингом и должна быть подтверждена по
   production-логам и `/api/status` после деплоя.
5. **Визуальная приёмка:** combined candidate не вводит новой UI-разметки/
   текстов; P0D visual package проверен по SHA256 и продуктовым SHA256
   (source-equivalent approved candidate для direct-chat fallback). Отдельный
   повторный Browser Use/Playwright рендер combined candidate не запускался
   (нет изменений UI-поверхностей beyond approved P0D; P0D package сохранён).
   Многие broad-webapp/JS тесты падают одинаково на base из-за окружения
   (нет Playwright/браузера/устаревшие пины) — см. `BASE-FAILURES.md`.
6. **Исторический P0AB extras-failure:** `test_shop_ui_backend` order-state leak
   воспроизводился в approved P0AB extras-наборе; в нашем broad-shop прогоне
   (2585 passed) он не проявился; отдельного candidate-специфичного падения нет.
