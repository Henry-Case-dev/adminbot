# P0-ADMIN-MODEL-KEYS-2026-12-25 (P0-1) — evidence

- Ветка: `p0-admin-model-keys-2026-12-25`
- Продуктовый commit: `af46327de0101f985819537e2b005d6fdbb4e3a9`
- Предыдущий WIP-коммит: `f3ea516e247b5117b55415cdbf184bbe7900f474`
- База: `69676d2b2`
- Production не затрагивался; P0-2 / P0-3 вне области этой задачи.

## Что вошло

- Единое маскированное поле API-ключа внутри input (`••••••••last4`), глаз только для нового ввода; убраны отдельная плашка, «Заменить», «Удалить» и дубли; отзыв ключа вынесен в отдельное подтверждаемое действие.
- Атомарное согласованное сохранение провайдера/URL/модели/ключа/роли/области через `/api/config`; серверная защита от передачи сохранённого ключа на другой хост; аудит и проверки полномочий.
- «Проверить» проверяет видимый черновик; без изменений — сохранённую конфигурацию; проверка не меняет сохранённую конфигурацию.
- `POST /api/llm/models`: список моделей для видимого черновика, поиск и выбор в UI, ручной ввод сохранён; список грузится только по кнопке.
- Единая серверная классификация ошибок провайдеров: auth / balance / quota / rate limit / model / context / config / transport, человеческие сообщения, `Retry-After`, безопасные техдетали без утечки секретов.
- Статусы и инвалидация по отпечатку конфигурации/черновика: «Есть изменения», «Данные устарели», «Доступна», «Работает резерв» и др.; согласованное отображение в заголовках, карточках и строках подключений.
- Адаптивная вёрстка: desktop-сетка; mobile/Mini App — одна колонка, подписи над полями, поля на всю ширину, touch-цели ~44px, без горизонтального скролла с 320px.

## Фактические проверки

| Проверка | Результат | Артефакт |
|---|---|---|
| Pytest целевой набор из 10 файлов | **200 passed**, 2 warnings | `tests.json`, `logs/pytest.txt` |
| Node-контракты (`p0_model_keys_ui_test.js`, `r05_ux_screens_test.js`, `round1024_image_key_test.js`, `round1025_f9_secret_field_test.js`) | `P0-UI-OK`, `R05-UX-SCREENS-OK`, `IMAGE-KEY-OK`, `F9-SECRET-OK` | `tests.json`, `logs/node.txt` |
| Stub Playwright UI (`tools/ui_p0_model_keys_e2e.py`) | **failures = 0**, 14 cases, `EXIT:0` | `ui-stub.json`, `logs/ui-stub.txt` |
| Реальный локальный backend UI (`p0_local_ui_e2e.py`) | **LOCAL REAL BACKEND FAILURES = 0**, `EXIT:0` | `ui-real-backend.json`, `logs/ui-real-backend.txt` |

### Реальный локальный UI-сценарий

`ui-real-backend.json`: FastAPI `create_app` + реальные маршруты и `web/app.js` в браузере; **внешний провайдер симулирован** контролируемым HTTP-сервером на `127.0.0.1:8891`, БД — in-memory fake PG/ConfigCache из `tests/test_webapp_api.py`. Проверены: маска сохранённого ключа без сырого значения в API/DOM; 401; 402; 429 с `Retry-After: 30`; 404 `model_not_found`; успешная проверка + список моделей + поиск + выбор + атомарное сохранение + reload; отказ смены хоста без нового ключа (422) с сохранением черновика; mobile 320px без overflow.

Оговорка по стенду: fake PG не реализует несвязанные фоновые эндпоинты (`/api/access/chat_links`, `/api/memory/embedding-change` → 503), поэтому resource-load шум этих запросов отфильтрован в console-проверке; JS exceptions (`pageerror`) собирались. Production и реальные платные API не вызывались.

## Скриншоты

- `screenshots/desktop-saved.png` — desktop, сохранённое состояние (stub UI)
- `screenshots/desktop-reserve.png` — desktop, «Работает резерв» (stub UI)
- `screenshots/mobile-320x640.png` — mobile 320px, одна колонка (stub UI)
- `screenshots/mobile-320x640-connection.png` — mobile 320px, форма подключения (stub UI)
- `screenshots/desktop-real-backend.png` — desktop на локальном реальном backend + fake-провайдер
- `screenshots/mobile-320-real-backend.png` — mobile 320px на локальном реальном backend + fake-провайдер

## Ограничения

- Production deploy / SSH не выполнялись.
- Независимое ревью и продуктовая приёмка — за Reviewer/Orchestrator; этот каталог фиксирует инженерные проверки Builder.
- P0-2 и P0-3 вне области задачи.
- Несвязанные pre-existing baseline-падения (`test_webapp_f9_round1025`, `test_global_config_optimistic_round1025`, `test_chat_keys`, `test_p0_delta_routing`) не входили в целевой набор и не исправлялись.
