# GAPS — что не подтверждено этим пакетом

1. **Real-model доступ выполнен через авторизованный SSH VPS.** В локальном
   контейнере по-прежнему нет `.env`/provider credentials, но follow-up
   выполнен на VPS `192.255.209.205` в изолированной git-archive копии
   точного кандидата `/tmp/sua-combined-rm-20261216/cand` с production venv
   python; credentials читались внутри процесса read-only из
   `/var/www/admin_bot/.env` и не печатались. Production worktree/service/DB не
   изменялись; все временные файлы VPS/контейнера удалены. Результаты:
   `real-model/` (8/8 кейсов, 71/71 checks; все failed-attempt сохранены).
   Остаточные ограничения:
   - часть кейсов стохастична: первый g1-прогон alias turn 4 и moderation
     alias clarification не прошли, неизменный повтор g5 прошёл; оба
     результата сохранены;
   - exact photo-repeat фраза без явного имени/антецедента выбрала
     подтверждённого участника `@alex_petrov` (5005), не SLAVIK; доставка
     проверена именно выбранному планом участнику; отдельно анафорический
     контекст «указанного участника» из истории чата не исследовался;
   - self-code tool в изолированной git-archive копии возвращает
     `verified=false`/`outcome=partial` (`delivery_chunk`) из-за отсутствия
     deployed-манифеста/git-identity в архиве и частичной выдачи; реальные
     сниппеты независимо сверены с exact candidate bytes; агентом выполнено
     чтение реального локального файла и содержательный ответ;
   - real-model проверен только ограниченный представительный набор кейсов
     (8 кейсов, 38 LLM-call events в принятой композиции; 65 событий по всем
     попыткам), а не полная матрица всех продуктовых функций.
2. **Live Telegram недоступен.** Повторный `gateway_cli --mode local status` →
   `network_unavailable` / `runner_unreachable` (exit 5). Авторизованный
   Telegram Web/CDP runner в контейнере отсутствует; live-сообщения в
   «Тестовую», реальные Stars и официальный клиент не проверялись. Чек-лист
   для будущего live-запуска: `live/telegram-gateway-status.json`.
3. **Combined rendered visual (Playwright/Browser Use)** не дублировался в
   этом функциональном прогоне: его отдельно готовит sibling non-author
   executor. UI-утверждения ограничены HTTP/API/FastAPI + DOM/контрактами
   промптов/чекапа, состоянием checkout/магазина и серверной проекцией;
   эстетика/раскладка на размерах устройств здесь не оценивались.
4. **Slice real-model/visual evidence не переносится автоматически** на
   combined candidate: продуктовые файлы отличаются; на exact candidate
   выполнены собственные deterministic, pytest и real-model проверки.
5. **Base-identical падения**: 4 теста в `pytest-prompt-checkup.log` падают
   идентично на базе `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
   (`checks/prompt-failures-base.log`); 3 из них — устаревший fake
   `_FakeLLM.generate(role=...)`, 1 — migration contract. Не исправлялись и
   не ослаблялись; кандидат-специфичных падений нет.
6. **Production не затрагивался**: deploy/restart, production backup/adopt,
   реальные голоса/платежи/пользовательские данные, workflow-задача,
   AGENTS, версия и продуктовый код не изменялись. Backup проверен только
   изолированной SQLite-логикой. На VPS production использован только
   read-only `.env` и read-only конфиг-снимок; запись шла только в `/tmp`
   изолированной копии и удалена после переноса результатов.
7. **Ограничения семантики**: real-model покрывает представительные
   естественные пути alias/moderation/photo-repeat/self-code/checkup, но не
   заменяет полную продуктовую приёмку всех формулировок; свобода речи
   оценивается владельцем в обычной эксплуатации. Обработчиков
   «фраза → действие» в проверенных путях не найдено; статическая проверка
   photo-repeat фразы дала 0 совпадений.
