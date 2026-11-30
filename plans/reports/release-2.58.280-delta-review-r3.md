# Release 2.58.280 — bounded re-review F-3 (r3)

Вердикт: **APPROVED_FOR_RELEASE_PREPARATION** (F-3 закрыт; N-1 — только точность
чисел в evidence, non-blocking).

- Кандидат: `d774d75223fdf6488fa8fae72d6f252c37cf9707`, tree `b0306a78edb61aefb278dd13f5e199abc7b7a6c5`, parent `e7ef6310dd3e946fe3d7c5384686876fad1c60fb`; code-коммит фикса `e7ef6310d`, tree `cb08d6aeda8f8dd93faf10dba481d1acc5471947` (совпал с evidence).
- База сборки `daee2a090`, production-база `0824c9dd` (ancestor ok).
- Дельта с `3b7510a4`: **только** `tools/ui_model_center_matrix.py` (31/2) и `plans/reports/release-2.58.280-combined-predeploy-evidence.md` (78/29). Product-код и тесты не менялись.
- Worktree чистый; read-only; деплой/SSH/push не выполнялись.

## 1. F-3 — исправлен

- Резерв ищется по смыслу: `tools/ui_model_center_matrix.py:803-805` — `page.locator("[data-model-connection]", has_text="Резервное доп. подключение").first`; основной — по `has_text="(изм.)"` (`:806-807`). Позиционных `.nth(...)` в harness больше нет (`git grep "\.nth("` → пусто).
- Ассерты не ослаблены: `reserve_has_connection` (`:828-832`), `select_option("[data-model-task-reserve]", "connection:"+conn_b_id)` (`:833`), `conn_usage_reserve` (`:846-847`), удаление именно резерва + `reserve_delete_clears_assignment` (`:853-871`) — те же проверки, только `conn_b_id` теперь семантический.
- Добавлены информационные checks `row_lookup_by_marker` и `connection_ids_sorted_ascending` (`:808-812`); они не входят в failures (не гейтят) и честно показывают фактический порядок id.
- Тестовый режим `UI_MATRIX_ID_MODE=asc|desc` (`:57-75`) детерминированно создаёт оба порядка; по умолчанию `random`.

## 2. Детерминированность (мои прогоны)

5 прогонов gate, все PASS, `reserve_has_connection=true`, таймаутов нет:

| Режим | status | reserve_has_connection | reserve_delete | row_lookup | ids_asc | task_rows | failures |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `asc` | PASS | true | true | true | true | 34 | 0 |
| `desc` | PASS | true | true | true | false | 34 | 0 |
| `random` #1 | PASS | true | true | true | true | 34 | 0 |
| `random` #2 | PASS | true | true | true | false | 34 | 0 |
| `random` #3 | PASS | true | true | true | true | 34 | 0 |

Во всех прогонах также true: `keyless_not_in_primary`, `keyless_not_in_reserve`, `configured_connection_assignable`, `conn_usage_reserve`. То есть ранее падавший порядок (`desc`, B<A) теперь проходит.

## 3. RED-доказательство (независимое)

Во временной in-memory копии harness восстановлен прежний `page.locator("[data-model-connection]").nth(1)` (файл на диске не менялся), запуск с `UI_MATRIX_ID_MODE=desc`:

- RED: `FAIL`, `crash: TimeoutError: Page.select_option: Timeout 30000ms exceeded`, `reserve_has_connection=false`, `row_lookup_by_marker=false` — ровно F-3-симптом.
- Кандидатский harness с `desc` — `PASS` (см. таблицу выше).

## 4. Тесты и статика

| Команда | Результат |
| --- | --- |
| `pytest` (routing/registry/call-sites/task/role + connections + webapp API + factcheck role + render) | **242 passed** (46.15 s) |
| `python tools/ui_model_center_matrix.py` (`asc`/`desc`/`random`×3) | 5/5 PASS, failures 0 |
| `node --check web/app.js` | exit 0 |
| `python -m compileall -q services/model_slots.py web/api/routes.py tools/ui_model_center_matrix.py` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` |
| `git diff --check 0824c9dd d774d752` | exit 0 |
| runtime | `APP_VERSION 2.58.280`, `TEXT_TASKS=34`, `_RESERVE_TASKS=33` |

## 5. Что не изменилось

Blob-сравнение `3b7510a4` vs `d774d752` — SAME для `web/app.js` `e41e6121e0a3`, `services/model_slots.py` `4cd043613f5a`, `web/api/routes.py` `20f6d80555ff`, `web/index.html` `7707a84ede92`, `web/static/app.css` `99aa73772fe1`, `config/settings.py` `085bf370af4a`, `tests/fixtures/routes_contract.json` `0e87f24ce2b3`, `tests/test_model_connections.py` `e43aae6bade5`, `tests/test_model_routing_render.py` `7b2f7636990b`, `tests/test_model_routing_ui.py` `bb9e2ac8f87d`.

- Backend: `git diff --stat efc3fe204 e7ef6310d -- services/model_slots.py web/api/routes.py tests/fixtures/routes_contract.json` → пусто; `routes.py`/fixture блоб-в-блоб равны `50eeeef7`; `model_slots.py` отличается от `50eeeef7` только F1 (7/6, те же hunk'и display_name/reset).
- F-1 поведение прежнее (фильтр keyless в app.js не менялся) и подтверждено в 5/5 прогонах; F-2 паритет (422 keyless, снятие всего назначения при удалении резерва) сохранён.
- Pre-existing red (cfg03 3/14, 668/674, migration v44 7/25 и др.) не перепроверялись повторно: их файлы не менялись, базовое воспроизведение на `0824c9dd` зафиксировано в r1.

## 6. Evidence / N-1 (non-blocking)

- §1 указывает `e7ef6310d` / tree `cb08d6ae…` — совпало.
- §4 хэши **воспроизводятся** ровно: backend `bc35d195aaacb0d51d5245b54d3227ba11f6c066a225d2cd15195ce80118e1cd`, frontend-core `709af574b3861e53b62a580d3de4873d6b14aae2df68479f48342255223926a8`, F-1/F-2 `8e2ad87c6c33594b…`, F-3 `5108ffa8a7cdaa05…` — при нормализации «убрать `@@`/`diff --git`/`index`» **и снять завершающий перевод строки**.
- Но заявленная в §4 команда (`… | sha256sum`) без снятия `\n` даёт другой хэш: в bash для backend — `06665de51d4275e75c238f310f0f9f1a299853342e3a7dbe8588adfb357b6ed6` (28 244 b), а не `bc35d195…`.
- И числа байт в таблице не совпадают с фактическими: backend 28 243 (заявлено 27 368), frontend-core 34 219 (33 308), F-1/F-2 11 438 (11 284), F-3 1 819 (1 789).
- Вывод: идентичность входов **истинна и подтверждена мной независимо** (равенство source/candidate дельт, плюс пустой diff бэкенда после cherry-pick и блоб-равенство routes/fixture), но §4 как «точная воспроизводимая процедура» требует правки: либо `… | perl -0pe 's/\n\z//' | sha256sum` (или иной явный strip), либо указывать хэши без завершающего `\n` и исправить байты. На релиз не влияет.

## 7. Непретензии

- Push/deploy/SSH/production identity/effective-state не выполнялись; production на `0824c9dd` (2.58.279).
- Прогоны — локальный Chromium/Playwright и ASGI-клиент, не production-инстанс.
