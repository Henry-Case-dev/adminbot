# Release 2.58.280 — bounded re-review F-1/F-2 (r2)

Вердикт: **NEEDS_FIXES** — F-1 исправлен и подтверждён, F-2 закрыт, но обязательный
Chromium-гейт стал недетерминированным (блокирующее F-3, дефект тест-инфраструктуры,
не продукта).

- Кандидат: `3b7510a46c90c34137f73cc46a720f4a3ae45bdc`, tree `ede28a0478ce58ff3ad54c55037967785f4f3b9c`, parent `adf4568c1ce636056b979e3f0e505a406c612eb5`.
- Кандидат фикса: `adf4568c1`, tree `797d9dfb3191cebaf40c2a72c1845e948f32842a` (совпадает с заявленным в evidence).
- База сборки `daee2a090`, production-база `0824c9dd` (ancestor подтверждён: exit 0).
- Worktree ревью: `...\worktrees\c742e4de9e92c489\release-2-58-280-27de1b624364-1d81cabf` (clean).
- Режим: read-only; деплой/SSH/push не выполнялись; создан только этот файл в каноническом checkout.

## 1. Дельта и blast radius

`git diff --name-status c3efa89f 3b7510a4` — ровно 5 файлов: `web/app.js`, `tools/ui_model_center_matrix.py`, `tests/test_model_connections.py`, `tests/test_model_routing_render.py`, `plans/reports/release-2.58.280-combined-predeploy-evidence.md`.
`git diff --numstat c3efa89f adf4568c1`: app.js 10/6, harness 81/36, test_model_connections 65/0, render 6/0.

Побайтово не изменились (blob-сравнение с `c3efa89f`): `services/model_slots.py` `4cd043613f5a`, `web/api/routes.py` `20f6d80555ff`, `web/index.html` `7707a84ede92`, `web/static/app.css` `99aa73772fe1`, `config/settings.py` `085bf370af4a`, `tests/fixtures/routes_contract.json` `0e87f24ce2b3`, `tests/test_model_routing_ui.py` `bb9e2ac8f87d`. То есть backend, разметка, CSS, версия и фикстура маршрутов не менялись; `APP_VERSION == "2.58.280"`.

## 2. F-1 — исправлен (подтверждено)

- `web/app.js:9269-9280`: `modelTaskConnectionChoices` фильтрует `conn && conn.has_key` до маппинга; `reconcileModelTaskDraft` (`web/app.js:18333-18346`) строит допустимые id из `modelTaskAssignmentChoices` (`:9281-9284`), поэтому keyless-ссылка не выживает и в черновике.
- Карточка не тронута: `web/index.html:5893-5896` по-прежнему рендерит все `modelConnections`, `applyRoutingSnapshot` (`web/app.js:18316-18321`) не фильтрует.
- Реальный браузер (Brave, harness-стаб, 4 подключения, два без ключа): карточка показывает «Без ключа … Ключ не задан» и «KL … Ключ не задан»; в drawer `direct.react` («Своя модель») select'ы имеют значения `["", "answers.primary", "answers.reserve", "service.primary", "connection:c00000000a1", "connection:c00000000a3"]` — keyless `c00000000a2` и `c04aa03430a` отсутствуют **и в primary, и в reserve**; конфигурированные A/B доступны в обоих.
- Harness-проверки `keyless_not_in_primary`, `keyless_not_in_reserve`, `configured_connection_assignable` присутствуют (`tools/ui_model_center_matrix.py:700-750`) и true в PASS-прогоне; ассерты — `tests/test_model_routing_render.py:102-107`.
- Реальный тест: `tests/test_model_connections.py::test_keyless_connection_never_assignable_but_configured_is` — keyless отсутствует в `task.choices`, принудительный `PUT` → 422 с detail, содержащим «настроенное подключение», configured A/B назначаются primary+reserve, цепочка `ca-model → cb-model`, keyless остаётся в `connections[]`. Файл: 13 тестов, `13 passed`.
- Независимый RED: во временной копии `web/` удалён фильтр `conn && conn.has_key`; при принудительно «удобном» порядке id harness даёт FAIL ровно по F-1: `desktop: keyless connection offered as primary (F-1)`, `... offered as reserve (F-1)`; `configured_connection_assignable` остаётся true. Проверка не тавтологична.

## 3. F-2 — закрыт

- Stub: `apply_assignment` (`tools/ui_model_center_matrix.py:252-268`) отклоняет `connection:<id>` без ключа с backend-текстом; HTTP-probe по стабу: keyless primary → `422 {"detail": "выберите настроенное подключение"}`, keyless reserve → тот же 422, configured pair → `200`.
- `delete_connection` (`tools/ui_model_center_matrix.py:330-338`) теперь снимает **всё** назначение при удалении любого слота — как `plan_connection_delete` (`services/model_slots.py:1183-1187`).
- Harness удаляет именно резерв (`conn_b`) и проверяет `reserve_delete_clears_assignment` + inherit в редакторе; в PASS-прогоне true.

## 4. Evidence

`plans/reports/release-2.58.280-combined-predeploy-evidence.md` обновлён честно: §1 указывает `adf4568c1` / tree `797d9dfb…` (совпало), §3 добавляет коммиты 7-8, §4 оговаривает, что frontend-файлы совпадают с исходной дельтой «при `3f4e4278d`», а production-бэкенд равен исходной дельте в текущем кандидате. Моя независимая проверка (нормализованный `git diff -U0` без `diff --git/index/@@/---/+++`): backend-дельта `41b7fba37..50eeeef7` ≡ `daee2a090..3b7510a4` (28 052 b, sha256 `6fce4dd1c6568f35…`), F1 ≡ (5 485 b, `3c1ac70dd8a266be…`), F-1/F-2-дельта ≡ (11 171 b, `bbd832163df763d2…`). Все три равенства — да.

Мелкое N-1: конкретные числа sha/байт в §4 (27 368 b, 11 284 b, `8e2ad87c…`) не воспроизводятся ни одним из опробованных вариантов нормализации (у меня 28 052 / 11 171 b); идентичность подтверждена, но рецепт §4 стоит либо уточнить, либо убрать точные числа. Не блокирует.

## 5. Прогоны и измерения

| Команда | Результат |
| --- | --- |
| `pytest` (routing/registry/call-sites/task/role + connections + webapp API + factcheck role + render) | **1 failed, 241 passed** (75.05 s) — упал `tests/test_model_routing_render.py` |
| `pytest tests/test_model_routing_render.py -q` ×3 | **1 failed** каждый раз (49.29 / 49.16 / 50.26 s) |
| `python tools/ui_model_center_matrix.py` (plain) | `PASS`, `failures=[]`, `task_rows=34`, новые F-1/F-2-проверки true, mobile overflow 0, console errors `[]` |
| `pytest tests/test_model_connections.py -q` | 13 passed |
| `node --check web/app.js` | exit 0 |
| `python -m compileall -q services/model_slots.py web/api/routes.py tools/ui_model_center_matrix.py` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` |
| `git diff --check 0824c9dd 3b7510a4` | exit 0 |
| runtime | `APP_VERSION 2.58.280`, `TEXT_TASKS=34`, `_RESERVE_TASKS=33` |

Harness не отдаёт отдельного счётчика резервов; «reserves=33» подтверждено рантайм-проверкой реестра (и `direct.l1` — единственная задача без резерва).

## 6. Блокирующее: F-3 — обязательный Chromium-гейт недетерминирован

**Ожидаемо:** заявленные 242 passed воспроизводимы; `tests/test_model_routing_render.py` — стабильный UI-гейт.
**Фактически:** тест падает примерно в половине прогонов (`1 failed, 241 passed`; одиночный тест 3/3 failed), при этом plain-запуск того же harness проходит. Это не окружение и не PowerShell-пайплайн (мой r1-вывод об этом был неверен).

**Корень (воспроизведено контролируемо):** harness берёт id резервного подключения из **порядка строк DOM**: `tools/ui_model_center_matrix.py:783` — `conn_b_id = page.locator("[data-model-connection]").nth(1)...`. Но стаб отдаёт подключения **отсортированными по id**: `_connections_public` — `tools/ui_model_center_matrix.py:172-174` (`sorted(..., key=lambda c: c["id"])`), а id — случайные `c`+10 hex. Если id второго подключения сортируется раньше первого (≈50%), `nth(1)` возвращает **primary**-подключение; резервный список намеренно исключает primary (`web/app.js:9299-9305`), поэтому `reserve_has_connection=false`, а `select_option("[data-model-task-reserve]", "connection:"+conn_a_id)` ждёт несуществующую опцию и падает `TimeoutError` (`tests/test_model_routing_render.py:45` → exit 1).

**Контролируемый эксперимент** (одна и та же сборка, отличается только порядок id; `M._new_connection_id` переопределён в temp-обёртке, продукт не менялся):

| Порядок id | Результат |
| --- | --- |
| A=`c0000000000`, B=`cffffffffff` (B сортируется последним) | **PASS**, `failures=[]`, `reserve_has_connection=true`, `reserve_delete_clears_assignment=true` |
| A=`cffffffffff`, B=`c0000000000` (B сортируется первым) | **FAIL**, `reserve_has_connection=false`, `crash: TimeoutError: Page.select_option` |

Это же объясняет прежние падения harness в r1 (тогда я ошибочно списал их на способ вывода).

**Влияние:** продукт корректен, но обязательный UI-гейт «красный» в ~50% прогонов, а evidence утверждает 242 passed — воспроизводимость essential proof не подтверждена. Деплой с таким гейтом нельзя считать проверенным.

**Минимальное исправление:** брать id по стабильному признаку, как уже сделано для keyless (`:712` `has_text="Без ключа"`): например `conn_b_id = page.locator("[data-model-connection]", has_text="Резервное доп. подключение").get_attribute("data-model-connection")` (и, для устойчивости, так же `conn_a_id` по «Основное доп. подключение»). После этого прогнать render-тест несколько раз и обновить evidence только фактически воспроизведёнными числами.

## 7. Что не изменилось

- Backend (`services/model_slots.py`, `web/api/routes.py`), `web/index.html`, `web/static/app.css`, `config/settings.py`, `tests/fixtures/routes_contract.json`, `tests/test_model_routing_ui.py` — блобы идентичны `c3efa89f`; F1-семантика и backend-контракт не затронуты.
- Pre-existing red (cfg03 3/14, tool_chains+memory_lookup 2/92 с 674 vs 668, migration v44 7/25, dream/cover) не перепроверялись повторно: соответствующие файлы этим дельтом не менялись, а их базовое воспроизведение на `0824c9dd` зафиксировано в r1.
- Non-blocking r1 (`in_use_by` task-only / OBS-3, короткие ключи, подпись коннекшнов в «Модели и группы») остаются как есть и этим дельтом не затрагивались.

## 8. Непретензии

- Push/deploy/SSH/production identity/effective-state не выполнялись; production остаётся на `0824c9dd` (2.58.279).
- Реальный backend проверялся ASGI-клиентом на тестовом кэше; Browser Use — на локальном harness-стабе, не на production.
- Мобильная геометрия в Brave отдельно не эмулировалась; Chromium-harness в PASS-прогоне даёт `mobile_horizontal_overflow_px=0`, разметка/CSS этим дельтом не менялись.
