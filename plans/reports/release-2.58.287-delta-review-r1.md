# Release 2.58.287 — независимое дельта-ревью r1 (AR-C2 PLAN-BINDING)

**Кандидат:** `3eb6a86d00307c8480b5414d2be1fff2db2ca1fe` (tree `0ae036ffe06c934ceefac4e74ab798ea87ca1d03`)
**База / production:** `56b82ab2621e2d2e3144e61fecff6569ed0bfb83` (2.58.286, tree `7c64d1391c2b0d1826d8a82477b12e43f2b0f7ea`)
**Одобренный слайс:** AR-C2 `5c472715b94330fa5038cda9cbc12583e56879a4`; его ревью `plans/reports/ar-c2-review-r1.md` @ `d03fef91f` (SHA-256 `290125eab0478d657509248725266c2ec91fe182c775ff62a0601240296b8cce`, 14 726 B)
**Роль:** независимый read-only Reviewer. Деплой/SSH/push/product-правки не выполнялись; продуктовый вердикт слайса не пересматривался.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.**

Блокирующих дефектов не найдено. Сборка — ровно одобренный AR-C2 (побайтово) + version-only bump + отчёт; на обычных планах поведение кандидата байт-идентично production-базе (независимая дифференциальная проба, §4); новых путей в production нет (`bind` не эмитит ни один продюсер, `publish_outputs` не имеет production-вызовов), миграций и зависимостей нет. Замечания — унаследованные неблокирующие F-1…F-5.

## 1. Композиция (измерено)

`git diff --name-status 56b82ab26 3eb6a86d0` — ровно **9 путей**, +817/−21:

| Тип | Путь | Источник |
|---|---|---|
| M | `services/action_runtime.py` | AR-C2 |
| M | `services/tool_loop.py` | AR-C2 |
| A | `tests/test_action_runtime_plan.py` | AR-C2 |
| M | `config/settings.py` | version-only |
| M | `plans/docs/param-registry-round1025.meta.md` | version-only |
| M | `tests/test_q07_field_stats.py` | version-only |
| M | `tools/ui_mod_acl_m4b2_status_e2e.py` | version-only |
| M | `tools/ui_mod_acl_m4b3_status_e2e.py` | version-only |
| A | `plans/reports/release-2.58.287-assembly.md` | отчёт сборки |

3 пути AR-C2 + 5 version-only + 1 отчёт — как заявлено. Ничего вне этих поверхностей (`tool_router.py`, `tool_result.py`, `tool_schemas.py`, `image_generation.py`, `direct_chat_service.py`, `direct_execution.py`, `response_extent.py`, `web/`, prompts, `migrations/`, `requirements*` — не изменены).

## 2. Идентичность переноса (измерено)

- Blob-ы кандидата **совпадают поштучно** с `5c472715b`: `services/action_runtime.py` `a56ec8b31e3ab6bcb964f4be182d9358df9e004f`, `services/tool_loop.py` `a38935e17b091e97261c89b5d711c5be9aa7e55c`, `tests/test_action_runtime_plan.py` `608ed262dadac162d78bf98d070dee3a344700a7`. База: `f67fd76f…` / `13cbd802…` (совпадает с родителем источника) — дрейфа контекста нет.
- Патч продукта байт-идентичен: `git diff --binary 56b82ab26 3eb6a86d0 -- <3 пути>` = `git diff --binary 728bba786 5c472715b -- <3 пути>` = **42 652 B**, SHA-256 **`18a567e39dca1df695a7dbad13d2cd21b873c3784c04183e449584e9e0695113`** (равенство байтов, не только хеша).
- Cherry-pick `1ca686ea3`: автор/дата источника сохранены, трейлер `(cherry picked from commit 5c472715b…)` присутствует.
- Внутренняя согласованность отчёта сборки подтверждена: tree `e1c2849e9` = `313f7f77…`, tree `5c472715b` = `ee47941a…`, `56b82ab26..e1c2849e9` = 8 путей, +717/−21.
- `git diff --check 56b82ab26 3eb6a86d0` — **EXIT 0**.

Замечание по воспроизводимости: хеш/размер патча воспроизводятся только при чтении **сырых байтов**; PowerShell-пайп (`git diff … > file`) перекодирует вывод и даёт другое число. Команда для DevOps — через `subprocess`/`Out-File -Encoding Byte`.

## 3. Версия

- 5 файлов / **9 вхождений** (1+1+3+3+1), 9 добавленных и 9 удалённых строк, в каждой только литерал `2.58.286` → `2.58.287`.
- Обратная замена `2.58.287` → `2.58.286` во всех 5 файлах даёт blob, **побайтово равный** base — сильнейшее доказательство «только литерал».
- BOM `config/settings.py` сохранён: первые байты `efbbbf` и до, и после; длина 362 839 B не изменилась.
- Runtime: `import config.settings` → `APP_VERSION = 2.58.287`.
- `HEAD (short)` в `.meta.md` намеренно не менялся — как в предыдущих bump-коммитах.

## 4. Поведение: независимая дифференциальная проба

Независимо от тестов кандидата: `git archive 56b82ab26` в отдельный каталог, один и тот же probe-скрипт на базе и на кандидате, реальный `chat_with_tools` + стаб-router, сравнивались payload модели, вызовы router'а, число LLM-вызовов, `reason`/`degraded`.

| Сценарий | База 2.58.286 | Кандидат 2.58.287 |
|---|---|---|
| План продюсера `response_extent.build_tool_plan` (fetch_1, fetch_2, web_1; `optional`, `depends_on: []`) | SHA-256 `ed1e4809b1149633cf1e726e0a755c2475213a8b9fb0d3b7383925a81f5d0c94` | **тот же** |
| `tool_plan=None` | payload `[{"role":"user","content":"сравни"}]`, 1 LLM-вызов | **тот же** |
| Тот же план, **все** шаги падают | SHA-256 `250fc953f9843476cc410443e576200290a6a03b3aaf2d22c03913917ec5e8d0` | **тот же** |

Вывод: обычные планы и fast-path `None` не меняются, план не мутируется, второго LLM-вызова нет. Третий сценарий специально проверяет границу F-3 (появление блока ограничений) — на обычном плане она **не наблюдаема**, потому что `plan_parts` непуст и при полном провале шагов.

## 5. Тесты (мой прогон, venv проекта, `PYTHONPATH=.`)

| Набор | Результат |
|---|---|
| `tests/test_action_runtime_plan.py` | **13 passed** |
| `tests/test_mca23_phase2.py` | **44 passed** |
| те же два вместе | **57 passed** = 13+44 |
| `tool_loop + tool_router + tool_schemas + action_runtime_contract` | **151 passed** |
| `direct_chat + tool_chains_round1026 + smart_exec_evidence` | **234 passed** |
| `smart_exec_ab_round1114 + smart_exec_evidence + tool_calling_round1015 + agentic_events_round1026` | **126 passed** |
| `action_runtime_contract + tool_schemas` (AR-C1) | **89 passed** |
| `compileall` (3 перенесённых + 4 bump-файла) | EXIT 0 |
| `python -m tests.routes_contract --check` | `CHECK OK … соответствует web/api/routes.py`, EXIT 0 |

Все шесть чисел воспроизведены на кандидате, а не переписаны из отчёта; состав профилей 151/234/126 даёт ровно эти суммы. В новом файле нет `skip`/`xfail`; удалённых строк в `tests/` — 3, и все три — литералы версии в `test_q07_field_stats.py`. Ослабления тестов нет.

Качество оракула: тесты бьют по поведению (фактические вызовы router'а, текст payload, reason-коды), а не по внутренним структурам; неверная реализация (dispatch зависимого, подстановка пустой строки, отсутствие причины) падает. Новый файл — 432 строки, 13 тестов, включая 25-шаговый план, цикл, чужой тип, пустой/пропавший выход, deny-путь и direct-chat smoke с `tool_plan=None`.

## 6. Контракт и потребители формы шага (`bind: {}`)

`normalize_tool_plan` теперь добавляет `"bind": {}` каждому шагу. Проверены все потребители нормализованного шага:

- `services/tool_loop.py:1982` — единственный продюсер плана в исполнителе; читает `step_id/tool/arguments/depends_on/failure_policy` + новый `bind`.
- `services/direct_execution.py:1026` — тоже вызывает `normalize_tool_plan`, но читает только `depends_on`/`step_id` (`:1034-1059`); лишний ключ игнорируется, `_topo_order` на шагах без `bind` ведёт себя как раньше.
- `tests/test_mca23_phase2.py:189-239` — сравнений целого dict нет (`== []`, `[s["tool"] …]`, `steps[0]["failure_policy"]`), поэтому 44 passed честно.
- `_args_fingerprint` берёт только `arguments`; `TOOL_PLAN_CREATED` эмитит только `tools=[…]`; в БД/инспектор нормализованный план не сериализуется.
- `action_runtime.REASON_CODES` **побайтово равен** базе (5 кодов); `REASON_REQUIRED_DEPENDENCY` вне закрытого набора и имеет потребителей только внутри `tool_loop.py:2249,2295,2370,2408` и одну проверку в тесте — валидатора по закрытому набору нет.
- Новых `emit_agentic_event`/topic-строк в diff нет.
- `from services import action_runtime` цикла не создаёт: `action_runtime` импортирует только stdlib (`base64/dataclasses/json/re/time/typing`), обратного импорта в `tool_loop` нет, import-time I/O и сети нет.
- `resolve_output` вызывается только из `tool_loop.py:1643` и тестов — расширение `allow_text`/`missing_output↔type_mismatch` не затрагивает других продуктовых потребителей.

## 7. Deploy risk

- **Миграций нет**, файлы схемы/`database.py` не изменены; зависимостей нет. Схема и данные на проде не меняются.
- **Фактическая инертность в production:** `publish_outputs` не имеет production-вызовов (только `tests/test_action_runtime_contract.py` и стаб в новом тесте), а `bind` не эмитит ни один продюсер плана — единственный продюсер `services/response_extent.py:799-817` даёт только `optional` и `depends_on: []`. Значит `_outputs_by_step` пуст, `bind`-ветки не исполняются, `required`-блокировка недостижима (у сгенерированных шагов нет зависимых).
- `required`-семантика — реальная контрактная дельта (F-4), но недостижима: `direct_execution.py:585-1386` эмитит только `optional`, `:948` не изменён.
- Визуальная приёмка неприменима: `web/**` не менялся.

## 8. Чек-лист DevOps (postdeploy, после `git pull --ff-only` + `systemctl restart admin_bot`)

1. **Identity:** `HEAD` каталога = доставленный коммит с деревом `0ae036ffe06c934ceefac4e74ab798ea87ca1d03`; `.deploy/release.json` → `verified` только при реальном совпадении.
2. **Version:** runtime `APP_VERSION` = `2.58.287` и `config_version` в ответе статуса = `2.58.287`.
3. **Health ×2:** `/healthz` HTTP 200 до и после рестарта с интервалом ≥60 с; оба 200.
4. **Journal:** нет новых `ERROR`/`Traceback`, нет `ImportError`/`AttributeError` по `services.action_runtime`/`services.tool_loop`.
5. **Schema:** та же, что на `56b82ab26` (миграций не было; DDL 0).
6. **Canon:** `TOOL_CALLING_TOOLS` = **19** (измерено на кандидате), порядок не изменился.
7. **Read-only parity:** обычный план без `bind` даёт тот же payload, что на базе (probe §4, хеши `ed1e4809…`/`250fc953…`); `tool_plan=None` — payload равен тексту пользователя, 1 LLM-вызов.
8. **Topics/REASON_CODES:** наборы не расширены (5 reason-кодов, новых topic нет).
9. **Startup:** в журнале нет сетевых/LLM-вызовов при старте.
10. **Disk:** `python manage.py disk audit` + `disk cleanup --apply` (deploy-пул keep=2), свободное место в норме.
11. **Rollback:** только код — вернуть `56b82ab26` и рестарт; откат БД/схемы/данных не требуется.

## 9. Неблокирующие находки (унаследованы от AR-C2, адресаты C3/C6)

- **F-1. Списковые bind-пути дают dict, а не list.** `services/tool_loop.py:1571-1594` (`_split_arg_path`/`_set_arg`): `path[0]` → `{"path": {"0": …}}`. Потребителя сегодня нет; C3 владеет `edit_image.references` и его acceptance (план §AR-C3) требует base + 1..N ссылок — значит list-aware сеттер или явный отказ должны появиться там. Для этого релиза не блокирует.
- **F-2. Сброс `ctx.current_plan_step` не в `finally`** (`:2429`). Продуктовых читателей атрибута нет.
- **F-3. Блок плана добавляется и при пустом `plan_parts`** (`:2416`). Независимо доказано, что на обычных планах это не наблюдаемо (§4, третий сценарий — байт-идентичный payload); достижимо только с `bind`/циклом, которых продюсер не создаёт.
- **F-4. `required`-блокировка — контрактная дельта**, недостижимая на текущих продюсерах (§7).
- **F-5. `required_dependency` вне `REASON_CODES`** — допустимо, это текст limitation; C6 не должен трактовать его как envelope-код.

**Наблюдение (не дефект, действий не требует):** docstring `tests/test_q07_field_stats.py:4` помечает фиксированный коммит-анкер `aa4e9098a` текущей версией релиза `(2.58.287)`. Это устоявшаяся конвенция bump-коммитов (в `c262ca60c` так же: 2.58.285 → 2.58.286), не runtime-утверждение.

## 10. Честные пробелы

- Полный `pytest tests` не прогонялся — только назначенные профили и затронутые поверхности.
- Live Telegram E2E не выполнялся: у AR-C2 пока нет production-продюсера `TypedOutputs`, поэтому пользовательского пути нет; проверка шла на стаб-router'е и реальном `chat_with_tools`.
- Deploy/effective-state не проверялись — вне роли (DevOps, чек-лист §8).
- UI-проверки (Playwright/Browser Use) неприменимы: `web/**` не менялся.