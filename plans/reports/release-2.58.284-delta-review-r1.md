# Release 2.58.284 delta review r1 — LP-12-B (social sources) before deployment

- **Вердикт: APPROVED_FOR_RELEASE_PREPARATION.** В сборке нет блокирующего дефекта, регрессии или отсутствующего существенного доказательства. NB-1..NB-4 ниже — не блокеры.
- **Кандидат:** `e556100e09e9f73f97bd3873d0fba4f784bc3a75` (tree `56070ff04c51932a6a9e01dc92ac41fd6b66ef3e`).
- **Цепочка:** продукт `98e3aa3e8` (байт-идентичен одобренному `e77f9b23b`), corrective F1 `692f82f60`, version-only `045052e96`, docs whitespace `0bcf81d25`, evidence tip `e556100e0` (этот отчёт — его родитель).
- **База / production 2.58.283:** `307ec25354357c8e000f79caa5f242596db0cf8f`.
- **Одобренные артефакты (вердикт не пересматривается):** продукт `e77f9b23b`, corrective `f10878d5a`; LP-12-B review r1/r2 в canonical `42166f9fd` (`plans/reports/lp-12-b-review-r1.md`, `lp-12-b-review-r2.md`).
- **Режим:** независимое read-only ревью; без push/deploy/SSH и правок продукта/тестов. Worktree `WorkspaceData/worktrees/.../release-2-58-284-lp12b-537b06dfacf3-645c9499`, ветка `release/2.58.284`.
- **Гигиена:** `git status --porcelain` в релизном worktree пуст до и после. Временный base-worktree (`307ec2535`) создан только для сравнения падений и удалён штатным `git worktree remove` (без `--force`); временные патчи/скрипты удалены.

## 1. Композиция (проверено независимо)

`git diff --name-status 307ec2535 e556100e0` = **ровно 105 путей**, разбивка сверена точно:

- 84 продуктовых пути (71 test: 70 `M` + 1 `A`, и 13 не-тестовых);
- 16 corrective-only путей (19 corrective минус 3 пересечения с продуктом: `test_cfg03_param_audit.py`, `test_post_asap5_w2_tech_reasoning.py`, `test_prompt_migrations.py`);
- 4 version-only файла сверх продукта (`config/settings.py`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`; пятый version-файл `param-registry-round1025.meta.md` уже входит в 84);
- 1 отчёт сборки.

Арифметика: `84 + 16 + 4 + 1 = 105`. Пересечение product∩corrective фактически **3**, а не 4; вариант «4 пересечения» дал бы двойной счёт. Лишних продуктовых путей нет (`M 101 / A 4 / D 0`).

Идентичность переноса (байтовая, cmd-redirect, не текстовая перекодировка):

- `git diff --binary 307ec2535 98e3aa3e8` == `git diff --binary 307ec2535 e77f9b23b`: **224 607 B**, SHA-256 `1DC400C340171B237E8F9C963DFA96AC52BFC104ED2D7E1E0461D978A0A56571`; карта «путь+blob» 84/84 совпадает.
- `git diff --binary 0ca56ad2a 692f82f60` == `git diff --binary d0df53cdb f10878d5a`: **43 113 B**, SHA-256 `53CDF8C00D6F03C8BFC8F8E4131F9362376628EFA6E5080600F1F03C6D9F4944`; карта 19/19 совпадает.
- Из 100 путей product∪corrective на `692f82f60` и кандидате **98 blob-идентичны**; расходятся ровно два сознательных: `param-registry-round1025.meta.md` (литерал версии) и evidence `lp-12-b-candidate.md` (минус один завершающий `0A`: кандидат оканчивается `` ` ``+`.` , эталон — `` ` ``+`.`+`\n`, префикс побайтово равен).
- Version-коммит `045052e96`: **5 файлов / 9 вхождений**, word-diff ровно 9 удалённых и 9 добавленных токенов, все — литерал `2.58.283`→`2.58.284`. Runtime `from config.settings import APP_VERSION` → **2.58.284**. Иных version-поверхностей нет; оставшиеся `2.58.283` — только исторические комментарии о прежних прод-байтах в `chat_prompts.py`/`prompt_migrations.py`.
- `git diff --check 307ec2535 e556100e0` → **exit 0**; `--shortstat` = 105 files, +2085/−434.

## 2. Тесты (воспроизведено)

venv `C:\Code\Python\adminbot\.venv`:

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_lp12b_social_selection.py` | **18 passed** (4.1 s) |
| A9 + LP-12-B (9 файлов) | **169 passed** |
| 71 изменённый test-файл на кандидате | **65 failed, 2260 passed** (139 s) |
| те же 70 файлов на базе `307ec2535` | **113 failed, 2194 passed** (154 s) |
| сравнение множеств падений | **новых 0**, закрыто **48**, `novel_ids=0` |
| `python tools/gen_param_registry_round1025.py --check` | `CHECK OK: реестр 676 == REGISTRY…`, exit 0 |
| `python -m compileall -q` (100 изменённых .py) | exit 0 |
| runtime каталог | REGISTRY 676 / GROUPS 123 / `_TAB_BY_GROUP` 121 / TAB_RULES 23 |
| `node` | не применимо: `web/**` в диффе отсутствует (0 файлов) |

Тесты не ослаблены и не удалены: `D`-статусов 0, удалённых `def test_` 0, добавленных `skip/xfail` 0, добавленных assert-строк 383 против удалённых 280. Новый файл добавляет ровно 18 тестов; содержание — независимые оракулы (явный список 19 имён, enum-ы, запрет shell/chat_id в схеме и в исходнике handler-а, счётчики якорей, truth table с monkeypatch-гейтами, `_NoAdapter`/`_NoFetcher` доказывают отсутствие адаптера/сети при OFF), а не сравнение константы с самой собой.

Дополнительно прогнаны prompt-audit файлы вне 71-набора: `test_evol016_prompt_journal_v39.py`, `test_evol018_prompt_audit.py`, `test_prompt_field_audit.py` → **5 failed / 27 passed** на кандидате и **те же 5 id** на базе `307ec2535` (предсуществующие, не регрессия; NB-4).

## 3. Prompt-контракт (проверено на реальных байтах)

- Активные байты базы: **21 617 символов**, sha12 **`64a80fb8c4ff`** — совпадает с seal `307ec2535` (`prompt_registry.py`: `l1-planner-delivery-scope`/`64a80fb8c4ff`).
- `PREV_DIRECT_L1_PLANNER_SC0` **побайтово равен** базовому активному промпту (проверено загрузкой исходника базы, не только пином).
- Активный SC12: **22 683 символа**, sha12 **`8e6536a6226d`**. `difflib` даёт ровно один непрерывный `replace` строк 107–109 → 107–125 (блок правила 4); обратная замена SC12→P0GM даёт базу байт-в-байт. Правила 1–3 и 5–9, схема JSON и все прочие секции не затронуты.
- Одна секция `ПРАВИЛА:`; правила 1…9 по одному разу; второго блока приоритетов/классификатора/таблиц нет (вхождения `ПРИОРИТЕТ`/`классификатор` = 0/0 в базе и кандидате).
- Label `l1-planner-social-selection`; seal `8e6536a6226d`; `FACTORY_SET_SHA256_12 = 25c48d093c8e` == runtime fingerprint; `seal_integrity()` → `{}`.
- **Стартовый путь — не строковая лестница.** `bot.py:1429-1430` вызывает `migrate_prompt_canons` → `prompt_release_policy.apply_release` (метка+печать), а не `PROMPT_MIGRATIONS` (тот оставлен для истории/тестов). При старте 2.58.284: sealed-текст совпадает, сохранённая `factory_revision` предыдущей метки отличается от новой → `PLAN_ACTIVATE`: пишутся строки в `prompt_revisions`/`prompt_activations` (PG) и активное значение в `bot_settings` (`cache.set(..., "prompts")`). DDL/новых таблиц нет.
- **Откат только кода** на `307ec2535` безопасен: метка базы отличается от активированной → на рестарте база реактивирует свои байты `64a80fb8c4ff` (append-only журнал, обратной миграции БД не требуется). Оговорка: при owner-`baseline_assign` (pin) активация в обе стороны пропускается — это предсуществующее поведение EVOL-016, не дефект сборки.

## 4. Tool / capability / settings

- Канон: runtime **19**; `search_social_sources` — последняя (индекс 18); первые 18 записей структурно идентичны базе (`json.dumps(sort_keys=True)` equality = True), в схеме нет shell/CLI/chat_id, `required=["platform","operation"]`, `additionalProperties=false`, enum `dvach` / `search|read|browse` / `index|catalog`.
- Handler: ровно один registry-entry (`services/tool_router.py:2287`, реализация `:4371`); гейт проверяется **до** создания адаптера (`:4406`); OFF → точный `disabled` payload без сети; `search` → `unsupported/no_native_search`; валидация platform/operation/полей/board/thread/url/source; board/thread/num валидируются адаптером regex (`dvach.py:77-79,480-482,555-557,602`), host allowlist + `SafeFetcher` (нет SSRF/traversal). Усечение — существующее окно `search` + `evidence_limits`; `record_outcome` на ok/error (`:4490,:4497`) даёт cooldown/recovery.
- Capability: `resolve("social_sources")` → `ready`, **8 substates** (7 `unsupported/no_backend`, dvach `ready`); ключи/сеть не читаются; truth table/cooldown покрыты тестами; пустой `substates` не меняет сериализацию прочих capability.
- Settings: ровно **2** флага (`flags.social_sources_enabled`, `flags.social_source_dvach_enabled`), оба factory **ON** (`config_cache._PG_ONLY_BOOL_DEFAULTS`), `secret=False`, `per_chat=True`, группа `flags_social_sources` **in-place** в существующей вкладке `mod_search` (TAB_RULES остаётся 23); нового мастера нет — effective = существующий `flags.search_enabled` AND секция AND platform-ось. Runtime: flags 111, REGISTRY 676/123/121/23.
- Анонс: все production-точки LLM-payload используют `active_tools_for_chat` (`direct_chat_service.py`), гейт соблюдается; `TOOL_CALLING_TOOLS` остаётся безусловным только как канон/схема.

## 5. Риск деплоя и что обязан проверить DevOps

- Нет DB-миграции/схемы (max `_SCHEMA_VERSION_MEMORY_TOPICS = 51` без изменений; `services/database.py` не тронут), нет новых зависимостей (`requirements.txt`/`pyproject` не изменены), нет `web/**`/media. Изменение поведения: текст правила 4 L1, анонс 19-го инструмента, capability-вид, 2 флага (ON).
- После `git pull --ff-only` на `e556100e0` + `systemctl restart admin_bot` проверить: identity/версия **2.58.284**, `/healthz`, активный prompt label `l1-planner-social-selection` и sha `8e6536a6226d`, канон 19 (read-only import), capability `social_sources` и 8 substates, effective ON обоих флагов при сохранённых override/ACL, строки активации в журнале, отсутствие неожиданных LLM/сетевых вызовов на старте, journal на ошибки, диск/cleanup, схема 51.
- **Откат:** redeploy `307ec2535` + restart; промпт вернётся к `64a80fb8c4ff` автоматически по метке, обратная миграция БД не нужна; затем проверить, что инструмент/capability исчезли, а версия снова 2.58.283.

## Неблокирующие наблюдения

- **NB-1. Fail-open гейта при отказе резолвера.** `services/social_sources/gates.py:38,73,83,96` и `services/tool_schemas.py:1416,1572` при исключении импорта/вызова `feature_gates` падают в hot-default (True), тогда как сам `feature_gates.module_enabled` fail-closed. Путь достижим только при сломанном импорте/стеке; инструмент read-only и factory-ON. Не блокер; стоит ужесточить до fail-closed.
- **NB-2. Строковая ступень миграции — не стартовый механизм.** `PROMPT_MIGRATIONS`/`ROLLBACK_MIGRATIONS` обновлены корректно, но активация на старте идёт по метке/печати. DevOps должен проверять по label/sha, а не по лестнице.
- **NB-3. `operation=search` всегда `unsupported/no_native_search`** — честное ограничение (нативного API нет); модель может потратить один вызов. Задокументировано.
- **NB-4. 5 prompt-audit падений вне 71-набора** воспроизводятся теми же id на базе — предсуществующие, к дельте не относятся.

## Честные пробелы

- Журнал/БД-путь активации промпта не исполнялся живьём (локально нет PG): вывод об активации/откате — из кода `activation_plan`/`_apply_scope_release`/`_refresh_runtime_caches` и пинов, не из реального журнала.
- Полный `pytest tests` не запускался (долгие/сетевые pre-existing кейсы); срез — A9, 71 файл, base-сравнение, prompt-audit.
- Live-проба 2ch не выполнялась; сеть в прогонах не использовалась.
- Production/effective-state не проверялись — это зона DevOps после выката.