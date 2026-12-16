# GAPS — SHOP-UNIVERSAL-ACCEPT-F01-RECHECK

1. **Live Telegram недоступен:** `gateway_cli --mode local status` → exit 5,
   `network_unavailable` / `runner_unreachable`. Официальный Telegram-клиент,
   реальные Stars и live-сообщения в «Тестовую» не проверялись; чек-лист:
   `live/telegram-gateway-status.json`.
2. **Combined rendered visual** (Playwright/Browser Use на новых F-01 правках
   `web/app.js`/`web/api/routes.py`) не выполнялся этим функциональным
   executor. F-01 проверен реальным FastAPI HTTP/API probe, реальным Node
   контрактом `web/app.js`, real-model цепочкой на VPS и targeted JS/pytest;
   визуальная приёмка поверхности остаётся отдельным слоем.
3. **Real-model проверен ограниченно** (2 принятых кейса / 10 проверок, 2
   принятых LLM-call events; 3 события всего с сохранёнными attempts). Это
   покрывает F-01 save-after-reload + checkup saved prompt; остальные
   semantic-сценарии (alias/moderation/photo-repeat/self-code) не повторялись
   на новом кандидате, т.к. F-01 diff не затрагивает их продуктовые модули
   (`web/api/routes.py`, `web/app.js` only) и deterministic 93+150 + targeted
   pytest прошли на exact new candidate. Логи прогона показывали auth-ошибки
   настроенных primary/reserve маршрутов с fallback на настроенный nano-gpt
   маршрут; финальные ответы/идентичность модели зафиксированы в JSON.
4. **Base-identical failures:** 5 pytest падений (prompt field audit 1,
   TestB1PromptTelemetry 3, checkup migration contract 1) воспроизведены
   идентично на base `ddf0d602`; full JS: 20 candidate failures входят в
   base-список (на base 22 failed; 2 дополнительных base-падения на candidate
   проходят). Не исправлялись и не ослаблялись; candidate-specific падений 0.
5. **Production не затрагивался:** deploy/restart, production БД/сервис/
   worktree не изменялись. На VPS production использован только read-only
   `.env` внутри процесса и read-only конфиг-снимок; вся работа шла в
   изолированном `/tmp/sua-f01-recheck-20261216`, удалённом после переноса
   результатов. Реальные Stars не тратились.
6. **O-01 LOW** (320px активная вкладка «История» в scrollable strip) не
   входила в F-01 fix и не перепроверялась; в продуктовом diff отсутствует.
7. **Workflow/AGENTS/version** не изменялись; задача не отмечена DONE и
   финального одобрения нет.
