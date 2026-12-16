# GAPS — SHOP-UNIVERSAL-ACCEPT-FINAL-353

1. **Live Telegram недоступен:** `gateway_cli --mode local status` → exit 5,
   `network_unavailable` / `runner_unreachable`. Официальный Telegram-клиент,
   реальные сообщения/голосования/кнопки в «Тестовой» и реальные Stars не
   проверялись; чек-лист — `live/telegram-gateway-status.json`. Повторять
   проверку имеет смысл только после восстановления внешнего runner.
2. **Real-model на exact `7eecf718` не запускался:** 0 новых платных вызовов.
   Переиспользованы validated real-model пакеты (`ddf0d602` 8/8 71/71;
   `d04d56a4` F-01 6/6 + checkup 4/4) с эквивалентностью по отсутствию
   изменений L1/Writer/prompt semantic путей и неизменности F-01/prompt
   файлов; см. `reuse/prior-evidence-equivalence.md`. Уточнение привязки:
   combined 8/8 71/71 в сохранённом пакете привязан к `ddf0d602`, а не к
   `d04d56a4`; оба — предки `7eecf718`.
3. **Точная rendered visual перерисовка на `7eecf718` не выполнялась** в этом
   быстром functional-проходе. Переиспользованы visual-пакеты на предках:
   Web/MiniApp combined (`ddf0d602`) + F-01 recheck (`d04d56a4`); Telegram
   T01 recheck (`38c24c2a`, 1974/1974) + P0D/Law14 recheck (`905eb294d`,
   241/241). Эквивалентность основана на пустом diff `web/`, отсутствии
   изменений `direct_chat_service.py`/Telegram UI и неизменных промптах;
   vote handler diff не меняет тексты/клавиатуры. Единственное видимое
   отличие — строка версии `2.58.353` в docs/настройках; динамический вывод
   версии в UI отдельно не перерисовывался.
4. **Base-identical:** в выполненных exact-candidate срезах падений 0;
   base-identical сверка не требовалась. Исторические base-identical
   падения `test_round1025_f8_registry.py` (9) из release-пакета 2.58.353
   не перепроверялись в этом focused-проходе и не исправлялись.
5. **Ошибочный локальный селектор Law14** (`checks/law14-focused-attempt1-nodeid-error.log`,
   pytest exit 4 «not found») сохранён; корректный запуск дал 10 passed.
   Это ошибка команды, не продуктовый сбой.
6. **Production/workflow/AGENTS/версия:** production deploy/restart/writes не
   выполнялись; `plans/workflow.db`, `AGENTS.md` и продуктовые файлы не
   изменялись; задача не отмечена и финальное одобрение не выдавалось.
7. **F8/исторический долг:** pre-existing O-01 LOW (320px активная вкладка в
   scrollable strip) и 9 base-identical F8 failures остаются известными
   историческими residual/долгами вне объёма этого изменения.
