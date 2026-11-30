# Release 2.58.280 — MODEL-ROUTING completion (combined pre-deploy evidence)

Дата: 2026-12-01. Ветка сборки: `release/2.58.280`.
Состояние: **собрано, интегрировано, проверено; НЕ запушено и НЕ задеплоено.**
Ожидает объединённого integration-ревью.

## 1. Кандидат и база

| Параметр | Значение |
| --- | --- |
| База сборки | `daee2a090429c2975dcad46f7e36da6d3935d24c` (MR-COMPLETE-01/02 + F1), tree `e2a83013721bb1ac90f0c518ec5235aa53a4d8b2` |
| Кандидат сборки (integration + FR + F-1/F-2/F-3) | `e7ef6310d`, tree `cb08d6aeda8f8dd93faf10dba481d1acc5471947` |
| Финальный tip | коммит, содержащий этот файл (родитель — `e7ef6310d`) |
| Production база | `0824c9dd` (2.58.279) |
| Родитель production-ветки | `daee2a09` ← `41b7fba37` ← `0824c9dd` |

## 2. Входы и ревью

| # | Вход | Source | Review |
| --- | --- | --- | --- |
| 1 | Backend arbitrary connections (4 коммита) | `00e139331` → `4637df085` → `1b0274c63` → `50eeeef7a` (candidate `50eeeef7aacc817d0133afa6918d891c252effc5`) | `9c2121f0` / `7A8E347B…` |
| 2 | Frontend arbitrary connections | `a234efef2df25dff6bbd86f4c5c6c682cd90df17` (parent `41b7fba3`) | frontend review: APPROVED_FOR_RELEASE_PREPARATION + FR-1…FR-4 (применены здесь) |
| 3 | MR-COMPLETE-01/02 + F1 | `41b7fba37` → `daee2a090` | review r2 `a9cbcef2` / `A7E3B37C…` |

## 3. Порядок интеграции (cherry-pick)

| # | Source | Новый SHA | Заметка |
| --- | --- | --- | --- |
| 1 | `00e139331` | `efc3fe204` | feat: reusable text connections (backend) |
| 2 | `4637df085` | `222d5f063` | docs: backend evidence |
| 3 | `1b0274c63` | `2fba9ef75` | test: late key addition |
| 4 | `50eeeef7a` | `390f92870` | docs: evidence → final candidate |
| 5 | `a234efef2` | `3f4e4278d` | frontend UI + harness |
| 6 | — | `08656721e` | FR-1…FR-4 + version bump 2.58.280 |
| 7 | — | `c3efa89fe` | evidence (first revision) |
| 8 | — | `adf4568c1` | combined review: F-1 (keyless never assignable) + F-2 (harness parity) |
| 9 | — | `e7ef6310d` | re-review: F-3 (deterministic Chromium gate) |

Все cherry-pick прошли **без конфликтов** (auto-merge). Семантическая проверка ниже
доказывает, что дельта каждого входа сохранена побайтово.

## 4. Доказательства идентичности интеграции (пересчитано под текущий кандидат)

Точная и воспроизводимая процедура (выполнена дважды, значения совпали):

```
git diff -U0 A B -- <paths> | grep -v '^@@' | grep -v '^diff --git' | grep -v '^index ' | sha256sum
```

(нормализуются только номера строк в `@@`-заголовках, сдвинутые F1; содержимое
`+`/`-` строк не меняется). Ниже — полные SHA-256 и число байт.

| Набор файлов | Source delta | Candidate delta | Равно |
| --- | --- | --- | --- |
| production backend: `services/model_slots.py`, `web/api/routes.py`, `tests/fixtures/routes_contract.json` | `bc35d195aaacb0d51d5245b54d3227ba11f6c066a225d2cd15195ce80118e1cd` (27 368 b) от `41b7fba37..00e139331` | `bc35d195aaacb0d51d5245b54d3227ba11f6c066a225d2cd15195ce80118e1cd` (27 368 b) от `daee2a090..e7ef6310d` | да |
| frontend core на integration-tip: `web/app.js`, `web/static/app.css`, `tools/ui_model_center_matrix.py` | `709af574b3861e53b62a580d3de4873d6b14aae2df68479f48342255223926a8` (33 308 b) от `41b7fba37..a234efef2` | `709af574b3861e53b62a580d3de4873d6b14aae2df68479f48342255223926a8` (33 308 b) при `3f4e4278d` | да |

Независимая простая проверка production-бэкенда (без нормализации):
`git diff --stat efc3fe204 e7ef6310d -- services/model_slots.py web/api/routes.py tests/fixtures/routes_contract.json`
→ **пусто**, т.е. после cherry-pick эти файлы не менялись ни одним последующим
коммитом. Дополнительно `web/api/routes.py` и `tests/fixtures/routes_contract.json`
совпадают с reviewed backend кандидатом блоб-в-блоб
(`git diff 50eeeef7a e7ef6310d -- web/api/routes.py tests/fixtures/routes_contract.json` → пусто;
`services/model_slots.py` отличается только F1-правкой `daee2a090`).

Frontend-файлы расходятся с исходной дельтой только на объявленные правки после
integration-tip (каждая — воспроизводимая нормализованная дельта):

| Правка | SHA-256 (норм.) | Файлы |
| --- | --- | --- |
| FR-1…FR-4 (`3f4e4278d..08656721e`) | — (мелкие правки + версия, перечислены в §8) | `tools/ui_model_center_matrix.py`, `tests/test_model_routing_ui.py`, `web/app.js`, `web/index.html`, версия |
| F-1/F-2 (`c3efa89fe..adf4568c1`) | `8e2ad87c6c33594b…` (11 284 b) | `web/app.js` (+10/−6), `tools/ui_model_center_matrix.py` (+81/−36), `tests/test_model_connections.py` (+65), `tests/test_model_routing_render.py` (+6) |
| F-3 (`3b7510a46..e7ef6310d`) | `5108ffa8a7cdaa05fb39fc8283f762401cb22bae711e43dcaff41babafa0a5c7` (1 789 b) | только `tools/ui_model_center_matrix.py` (test infrastructure, +31/−2) |
| Candidate tree | — | `cb08d6aeda8f8dd93faf10dba481d1acc5471947` |

F-3 не меняет product-код: `git diff --numstat 3b7510a46 e7ef6310d` →
только `tools/ui_model_center_matrix.py` (`31  2`).




## 5. Разрешение семантических пересечений (F1 ↔ backend)

F1 (`daee2a090`) и backend (`00e139331`) оба правили `services/model_slots.py` и
`web/index.html`. Конфликтов не возникло, поведение проверено явно:

- `_task_assignment_view` (строка 772): сохранённым считается только
  `base_url`/`model`/`secret`; `display_name` в одиночку — косметика и **не**
  скрывает форму primary/reserve. Комментарий F1 сохранён.
- `plan_text_task_assignment` (mode `inherit`, строка 893): сброс очищает и
  `display_name` (`fields = ("base_url", "model", "secret", "display_name")`).
- `web/index.html`: `modelTaskEditorTask.reserve_reason` рендерится для задач без
  резерва (F1), карточка «Подключения» и модальная форма (backend-UI) — рядом,
  без потери одной из сторон.

F1-тесты (display_name-only, реальное сохранённое подключение, сброс сиротского
label) — зелёные: 13 passed (`-k "display_name or saved_connection or reset"`).

## 6. Контракт бэкенда после F1 (проверено на реальных эндпоинтах)

- `connection:<id>` валиден как primary/reserve любой задачи.
- Удаление подключения очищает ссылки до inherit и возвращает
  `affected_tasks`/`affected_roles` (детерминированно, sorted).
- Форма «только display_name» больше не является подключением.
- Реальное сохранённое специализированное подключение сохраняет приоритет.
- Реестр: **34 задачи / 33 с резервом** (`TEXT_TASKS`/`_RESERVE_TASKS`).

## 7. Frontend-review FR-1…FR-4 (закрыты в этом кандидате)

**FR-1 — harness отдаёт реальные формы ответов.**
`tools/ui_model_center_matrix.py`: POST → `201` + одиночный view; PUT → `200` +
view; DELETE → snapshot + `deleted`/`affected_tasks`/`affected_roles`. Добавлены
наблюдаемые проверки, которые падают, если GET-fallback убрать:
`connection_create_uses_get_fallback`, `connection_update_uses_get_fallback` (счётчик
`GET /api/model-routing` должен вырасти после create/edit) и
`connection_delete_applies_snapshot` (DELETE применяется напрямую, без GET).

RED-доказательство: при временно удалённом `return this.loadTextRouting()` из
`applyRoutingMutation` harness даёт FAIL со строкой
`desktop: POST create did not trigger the snapshot GET fallback` (и строка
подключения не появляется). После восстановления — PASS.

**FR-2 — строковые id и подключение без ключа.**
Harness генерирует `c` + `uuid4().hex[:10]` (как backend), ключ необязателен.
Проверки: `connection_id_shape`, `keyless_connection_rendered` («Ключ не задан»),
`keyless_connection_no_secret`, `key_last4_null_safe` и `key_last4_empty_safe`
(помощник `connectionKeyState` безопасен для `null` и `""`),
`keyless_connection_deleted`. Backend отдаёт `key_last4=""` (не `null`) — покрыто
отдельным реальным тестом; UI терпит оба варианта.

**FR-3 — смешанное назначение на реальном бэкенде.**
`tests/test_model_connections.py::test_real_backend_snapshot_matches_ui_contract_and_mixed_assignment`
использует реальный ASGI-клиент и реальные эндпоинты (снимок маршрутизации не
мокается): create → GET snapshot → `PUT /tasks/factcheck.analysis`
`{primary:"service.primary", reserve:"connection:<id>"}` → ответ **200**.
Вывод: бэкенд принимает смешивание, поэтому UI сохраняет обе группы в одном
списке. В тесте зафиксированы точные модели цепочки
(`service-main` → `ui-reserve-model`), идентичность токена
(`connection:` + id совпадает с хранимым), а также delete → inherited.

**FR-4 — мёртвый computed и ограничение usage.**
Удалён неиспользуемый `modelTaskReserveChoices` (в шаблонах применяется
`modelTaskReserveChoiceGroups`); source-тест обновлён на
`assert "modelTaskReserveChoices" not in JS`. `in_use_by` остаётся task-only:
подключение, назначенное только роли через API, показывается как «Не
используется». UI не умеет назначать подключения ролям (только reset service),
поэтому это состояние достижимо лишь через API; зафиксировано как
**non-blocking limitation**, контракт `in_use_by` не менялся.

## 7a. Combined review: F-1 (blocking) и F-2 (non-blocking)

**F-1 — keyless-подключение попадало в primary/reserve.**
Причина: `modelTaskConnectionChoices` брал все `modelConnections`, а
сконфигурированные подключения уже приходят в `task.choices`, поэтому группа
«Дополнительные подключения» фактически состояла из keyless-записей, которые
бэкенд отклоняет (`422` «выберите настроенное подключение»).

Исправление:
1. `web/app.js`: фильтр `conn && conn.has_key` — keyless не попадает ни в
   primary, ни в reserve, ни в `reconcileModelTaskDraft` (он использует тот же
   `modelTaskAssignmentChoices`). Карточка подключений по-прежнему показывает
   keyless с «Ключ не задан».
2. Stub `tools/ui_model_center_matrix.py`: назначение keyless отклоняется с
   `422` («выберите настроенное подключение»), как реальный бэкенд; harness
   создаёт keyless-подключение и проверяет отсутствие в обоих списках.
3. Реальный тест
   `test_keyless_connection_never_assignable_but_configured_is`: keyless
   отсутствует в `task.choices`, принудительный `PUT` → `422` с точным
   `detail`, сконфигурированные подключения назначаются как primary и reserve
   (`ca-model` → `cb-model`).
4. RED-доказательство: при временно снятом фильтре harness даёт FAIL
   `desktop: keyless connection offered as primary (F-1)` и
   `... offered as reserve (F-1)`; после восстановления — PASS.

**F-2 — паритет harness с бэкендом.**
Stub теперь очищает **всё назначение** при удалении резерва (как
`plan_connection_delete`), а не только reserve-слот. Harness удаляет резерв
первым и проверяет `reserve_delete_clears_assignment`: задача возвращается к
наследованию (значит, primary тоже снят), затем удаляется основное подключение.

## 7b. Re-review: F-3 (blocking) — недетерминированный Chromium-gate

Причина: `conn_b_id` брался как `page.locator("[data-model-connection]").nth(1)`,
а stub (и реальный бэкенд) отдаёт подключения, **отсортированные по случайному
id**. Примерно в половине прогонов на позиции 1 оказывалось основное
подключение; список резерва исключает primary по построению, поэтому
`reserve_has_connection=false` и `select_option` падал по таймауту. Один и тот
же код давал PASS/FAIL в зависимости от случайных id.

Исправление (только harness, product-код не тронут):
1. Резерв ищется по стабильному смысловому маркеру
   `has_text="Резервное доп. подключение"` (как keyless-кейс), основное — по
   `has_text="(изм.)"`; добавлена проверка `row_lookup_by_marker`
   (маркеры указывают на разные реальные id). Ассерты не ослаблены:
   `reserve_has_connection`, выбор резерва в `select_option`,
   `conn_usage_reserve` и `reserve_delete_clears_assignment` остались.
2. Добавлен тестовый режим `UI_MATRIX_ID_MODE=asc|desc` (только инфраструктура):
   детерминированно создаёт оба порядка сортировки id. Gate прогнан 5 раз:
   `asc` (A<B), `desc` (B<A) и 3 прогона по умолчанию (случайные id) — **PASS
   каждый раз**, `reserve_has_connection=true` во всех, `row_lookup_by_marker=true`.
   В checks пишется фактический порядок (`connection_ids_sorted_ascending`), чтобы
   покрытие обоих порядков было видно в evidence.



## 8. Версия

`APP_VERSION` 2.58.279 → **2.58.280**, конвенция «5 файлов / 9 замен»:

| Файл | Замен |
| --- | --- |
| `config/settings.py` | 1 |
| `plans/docs/param-registry-round1025.meta.md` | 1 |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Контроль: `git diff --numstat` по этим файлам = `1/1, 1/1, 3/3, 3/3, 1/1`
(только литералы, без переписывания файлов и смены переводов строк).
Runtime-проба: `config.settings.APP_VERSION == "2.58.280"`.

## 9. Изменённые файлы (`git diff --numstat daee2a090..HEAD`)

```
1	1	config/settings.py
1	1	plans/docs/param-registry-round1025.meta.md
90	0	plans/features/model-routing-ux-01/evidence/connections/backend.md
82	0	plans/features/model-routing-ux-01/evidence/connections/frontend-evidence.md
72	0	plans/features/model-routing-ux-01/evidence/connections/matrix-frontend.json
-	-	plans/features/model-routing-ux-01/evidence/connections/models_desktop_1440x900.png
-	-	plans/features/model-routing-ux-01/evidence/connections/models_desktop_connections.png
-	-	plans/features/model-routing-ux-01/evidence/connections/models_desktop_editor.png
-	-	plans/features/model-routing-ux-01/evidence/connections/models_desktop_initial.png
-	-	plans/features/model-routing-ux-01/evidence/connections/models_mobile_390x844.png
436	14	services/model_slots.py
72	0	tests/fixtures/routes_contract.json
675	0	tests/test_model_connections.py
47	0	tests/test_model_routing_render.py
47	1	tests/test_model_routing_ui.py
3	3	tests/test_q07_field_stats.py
3	3	tools/ui_mod_acl_m4b2_status_e2e.py
1	1	tools/ui_mod_acl_m4b3_status_e2e.py
612	3	tools/ui_model_center_matrix.py
136	10	web/api/routes.py
225	9	web/app.js
168	6	web/index.html
71	0	web/static/app.css
```

Плюс этот отчёт (`plans/reports/release-2.58.280-combined-predeploy-evidence.md`,
исключён из блока выше, чтобы список не ссылался на собственный размер).


## 10. Тесты и результаты

| Проверка | Результат |
| --- | --- |
| routing/task/registry/call-sites + connections + UI + webapp API + factcheck role routing | **241 passed** |
| то же + render/UI (Chromium) | **242 passed** |
| `tests/test_model_routing_render.py` (реальный Chromium, harness) | 1 passed; `status PASS`, `failures []`, `task_rows=34` |
| F1 display_name/saved/reset | 13 passed |
| `python -m compileall` (изменённые модули) | exit 0 |
| `node --check web/app.js` | exit 0 (node v24.16.0) |
| `git diff --check` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` (fixture соответствует `web/api/routes.py`) |
| harness FR-1 RED-контроль | FAIL ожидаемо, восстановлено → PASS |
| harness F-1 RED-контроль | FAIL ожидаемо (`keyless ... offered as primary/reserve (F-1)`), восстановлено → PASS |
| Chromium gate, повторяемость (F-3) | 5/5 PASS: `UI_MATRIX_ID_MODE=asc`, `=desc` и 3 случайных прогона; `reserve_has_connection=true`, `row_lookup_by_marker=true` во всех |

Harness-проверки (Chromium, 1440×900 и 390×844), фактически `true`:
`connection_id_shape`, `connection_create_uses_get_fallback`,
`connection_update_uses_get_fallback`, `connection_delete_applies_snapshot`,
`configured_connection_assignable`, `keyless_not_in_primary`,
`keyless_not_in_reserve`, `keyless_connection_rendered`,
`keyless_connection_no_secret`, `key_last4_null_safe`,
`key_last4_empty_safe`, `keyless_connection_deleted`,
`reserve_delete_clears_assignment`, `row_lookup_by_marker`,
`connections_card=1`, `console_errors_*` без `TypeError`.



## 11. Ограничения и непретензии

- **Не выполнялось**: push, deploy, SSH, production-проверки. Production остаётся
  на `0824c9dd` (2.58.279).
- Frontend-review был APPROVED_FOR_RELEASE_PREPARATION с non-blocking findings;
  FR-1…FR-4 закрыты, combined review вернул NEEDS_FIXES с blocking F-1, затем
  re-review подтвердил F-1/F-2 и вернул blocking F-3 — F-1, F-2 и F-3
  исправлены в этом кандидате и требуют bounded re-review.
- F-1 устранён: keyless-подключение не попадает в primary/reserve и в
  reconciliation черновика; оно остаётся только в карточке. Ограничение
  `in_use_by` (task-only) сохраняется и не связано с F-1.
- F-3 устранён: gate больше не зависит от случайного порядка id; harness
  детерминирован, оба порядка сортировки и случайные прогоны дают PASS.
- Harness — детерминированная заглушка API с реальными формами ответов; она не
  заменяет реальные эндпоинты, которые покрыты отдельными ASGI-тестами
  (включая смешанное назначение).
- Скриншоты фронтенда в evidence — из frontend-кандидата `a234efef2`. После
  FR-1…FR-4 и F-1 разметка и CSS карточки/редактора не менялись: FR-4 удалил
  неиспользуемый computed, F-1 добавил фильтр в JS (`conn && conn.has_key`) и
  правки harness; визуальные состояния карточки те же. Повторный визуальный
  прогон выполняет bounded re-review.

## 12. Итог

Backend и frontend произвольных подключений собраны в одну ветку без потери
поведения F1; добавлен интеграционный тест «реальный бэкенд + контракт UI» со
смешанным назначением; harness приведён к реальным формам ответов, проверяет
GET-fallback, не предлагает keyless в назначениях (F-1), повторяет паритет
удаления резерва (F-2) и больше не зависит от случайного порядка id (F-3);
версия поднята до 2.58.280.
