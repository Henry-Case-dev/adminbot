# Проверка кандидата `92546aff67ea4bb3bc76ee63e9d2478896cdc730`

## Детерминированные тесты

- Локально: `pytest -q tests/test_identity_media_incident_364.py tests/test_evol_social_frame.py tests/test_direct_chat_addressee_social_362.py tests/test_p0t_reply_target.py` → **65 passed**.
- На VPS (production venv, копия кандидата): `pytest -q tests/test_identity_media_incident_364.py tests/test_shop_universal_agency_01.py tests/test_shop_universal_agency_01_followup.py tests/test_shop_universal_media_events_01.py tests/test_evol_social_frame.py tests/test_direct_chat_addressee_social_362.py tests/test_p0t_reply_target.py tests/test_direct_l1_l1d_contract.py` → **178 passed, 2 failed**.
- Два падения — известные независимые несоответствия пинов канонического промпта в `tests/test_direct_l1_l1d_contract.py` (`test_canon_schema_has_delivery_fields`, `test_migration_ladder_leads_prod_109_to_new_canon`). Промпты и константы этих тестов в изменении не затрагивались; падения воспроизводились до правок.

## Live-приёмка (реальная модель, населённый симулятор)

- Сценарии 13–23: **11/11 PASS, 50/50 проверок**, модель `nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`; полный отчёт — `results.json`, сводка — `README.md`.
- Покрыто: роли/имена по canonical user_id, пересекающиеся имена, смена ника, третье лицо; валидные PNG/JPEG-потоки, `.bin`/без расширения, HTML/JSON/битые данные; внешний поиск без результата без подстановки истории; намеренная переотправка истории с `origin=chat_history`; ответ на ответ бота с привязкой к текущему сообщению 1421 (не 1419).
- Production DB, Telegram и внешние платные сервисы не изменялись; Browser Use — отдельное расширение, поставлено в очередь согласно директиве и не реализовывалось здесь.
