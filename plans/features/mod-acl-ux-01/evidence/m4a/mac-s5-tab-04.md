# MAC-S5-TAB-04 — «Модели и провайдеры»: evidence на 2.58.220

| Поле | Значение |
|---|---|
| Строка | `MAC-S5-TAB-04` (M4A) |
| Acceptance (verbatim) | «Модели и провайдеры: выбранная модель/источник, readiness, параметры провайдера, замаскированные секреты и реальная проверка.» |
| Дата | 2026-11-20 |
| База/выкат | `d03027b1` (2.58.220, content `8e05e9a4`, schema 48, DDL 0) |
| Тестовый коммит | `c6514c26c` (e2e + node guard; product-код не менялся) |
| Артефакт прогона | `w2b-evidence/w2b-evidence-run.json`, flows `w2b_tab04_*` |
| Вердикт | **evidence produced** (не VERIFIED; статус карты не менялся) |

## 1. Наблюдаемый результат

Прогон `#/modules/search/models`, 1440×900, реальные ассеты `d03027b1`:

- карточка подключения `data-connection-card="direct"`:
  «Название», «Назначение», «Основная модель» = `unit/llm-1`,
  «Резервная модель» = `—`, «Статус» = **«Не проверено»**;
- readiness честный: `[data-conn-check][data-check-state="idle"]` и текст
  «Соединение (HTTP/API): ещё не проверялось»; зелёный статус без проверки
  не рисуется;
- «Настроить» раскрывает `[data-connection-settings]` с полями провайдера;
  ключ отображается компонентом `.secret-field` как `••••••7A9F`
  (`data-secret-configured="1"`), сырого ключа в DOM нет;
- «Проверить» вызывает существующий `POST /api/llm/test`; записанное тело:
  `block="direct_main"`, `base_url="https://llm.invalid/v1"`,
  `model="unit/llm-1"`, `api_key=""` (маска не уходит как ключ);
- ответ стаба `{ok:true,http_status:200,latency_ms:42}` отображается как
  «Подключение OK · OK 200 · 42 мс», `data-check-state="ok"` — то есть
  статус является результатом ответа, а не декоративным зелёным.

Скриншоты: `w2b-evidence/w2b-tab04-models-1440.png` (до проверки),
`w2b-evidence/w2b-tab04-check-1440.png` (маска ключа + результат проверки).

## 2. Код (d03027b1)

- `web/index.html` 5036–5130 — `workspaceModelCards`: название/назначение/
  основная и резервная модель/статус, «Проверить»/«Настроить»;
- `web/index.html` 5131–5160 — форма блока, `secret-field`,
  `data-effective-note` для наследования;
- `web/app.js` 2167+ — `buildConnectionCard` (значения только из сохранённых
  `models.*`, без подстановки дефолта);
- `web/app.js` 8452–8479 — `workspaceModelGroups`/`workspaceModelCards`;
- `web/app.js` 28301–28314 — маска (`blockFieldConfigured`/`last4ByKey`);
- `web/app.js` 28315–28389 — `testBlock` → `/api/llm/test`, маска не
  отправляется как `api_key`;
- `services/param_catalog.py` — `models_main`/`keys_llm` и провайдерские
  группы; `web/api/routes.py` — существующий `/api/llm/test`.

## 3. Проверки

| Команда | Результат |
|---|---|
| `python tools/ui_mod_acl_m4_catalog_e2e.py` | `M4A-CATALOG-E2E OK`, failures=0; `w2b_tab04_models/secrets/check` |
| `node tests/js/mod_acl_ux_m4a_w2b_evidence_guard_test.js` | 27 проверок, exit 0 (TAB-07/S15-14; маска ключа — e2e `w2b_tab04_secrets`) |
| `pytest ... test_mod_acl_ux_01_m4_catalog.py` | 19 passed (общий M4/M4A-набор), exit 0 |
| mandatory-386 | 386 passed, exit 0 |

## 4. Границы

- Проверка подключения — существующий UI-путь и реальный контракт запроса;
  ответ провайдера в e2e синтетический, поэтому «провайдер доступен» не
  заявляется. Живая проверка внешнего провайдера остаётся эксплуатационной.
- «Выбранная модель/источник» показана из сохранённых `models.*`; значения в
  прогоне — тестовый маркер `unit/llm-1`, а не production-настройка.
- Живой TMA/роли/403 — W3 (`MAC-S10-16`); product-код, API, схема и карта не
  менялись; VERIFIED не заявлен.
