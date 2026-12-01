# Release 2.58.286 — independent delta review r1 (AR-C1 assembly)

**Кандидат:** `56b82ab2621e2d2e3144e61fecff6569ed0bfb83` (tree `7c64d1391c2b0d1826d8a82477b12e43f2b0f7ea`)
**База / production:** `a4eaebc5e05cc149eec816d405b5efd4d9b661cb` (2.58.285, tree `b9c1afff384131fe38d42337c68d80b6c51a75a8`)
**AR-C1 cherry-pick:** `bb577c3092044d2123c335af82ed98be3351a97a`; **version-only:** `c262ca60c5a079e8cb77f18be06b297e82e7c05d`; **сборка/evidence:** `56b82ab26`.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-286-arc1-df948ea4ba78-6e4cc568`, ветка `release/2.58.286`, дерево чистое.
**Роль:** независимый read-only Reviewer. Деплой/SSH/push/product-правки не выполнялись. Продуктовый вердикт AR-C1 (`plans/reports/ar-c1-review-r1.md`) не пересматривался; проверена сборка и риск выката.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**

Сборка механическая и точная: продуктовая часть побайтово равна одобренному AR-C1 (6 blob-ов), version-commit меняет только литерал версии, отчёт — 12-й путь. Продуктового поведения, кроме одного default-allow хука перед handler'ом и аддитивных метаданных, нет. Блокирующих дефектов не найдено. Одна неблокирующая находка D-1: контрольные SHA/размеры в `release-2.58.286-assembly.md` не воспроизводятся (идентичность доказана напрямую); кандидат из-за этого менять не нужно — эрратум фиксируется здесь.

## 1. Состав: ровно 12 путей

`git diff --name-status a4eaebc5e 56b82ab26` — 12 путей (6 AR-C1 + 5 version + 1 отчёт), `+1436/−13`:

| Тип | Путь | +/− |
|---|---|---|
| A | `services/action_runtime.py` | +479 |
| M | `services/capability_registry.py` | +138/−1 |
| M | `services/tool_result.py` | +9/−2 |
| M | `services/tool_router.py` | +33/−1 |
| A | `tests/test_action_runtime_contract.py` | +637 |
| M | `tests/test_tool_schemas.py` | +26 |
| M | `config/settings.py` | 1/1 |
| M | `plans/docs/param-registry-round1025.meta.md` | 1/1 |
| M | `tests/test_q07_field_stats.py` | 3/3 |
| M | `tools/ui_mod_acl_m4b2_status_e2e.py` | 3/3 |
| M | `tools/ui_mod_acl_m4b3_status_e2e.py` | 1/1 |
| A | `plans/reports/release-2.58.286-assembly.md` | +105 |

Коммит-цепочка: `a4eaebc5e` → `bb577c309` (product) → `c262ca60c` (version, ровно 5 путей) → `56b82ab26` (только отчёт). `c262ca60c..56b82ab26` — только `release-2.58.286-assembly.md`; `bb577c309..c262ca60c` — только 5 version-путей.

## 2. Идентичность AR-C1

- `git diff --binary 728bba786^ 728bba786` и `git diff --binary bb577c309^ bb577c309` **байт-идентичны**: 68 186 байт, SHA-256 `4a12a2a0b023dbc71c9f6d71e6267329deea62c1161b39f9d680f4470420ec18` (обе стороны; `git show --binary --format=` — тот же хэш).
- 6 blob-ов кандидата равны источнику `728bba786` поштучно:

```
services/action_runtime.py            f67fd76f320a2d4f55ab9c1a5fbbd278e27af256
services/capability_registry.py       ea8862ac19d963852ffa147761323a7a3d453ca9
services/tool_result.py               4911b123005731b58392cbe1ad19bcb381cde3e9
services/tool_router.py               06272c27c76972fd1330df574503a93bb50ee2b4
tests/test_action_runtime_contract.py 15c1c717a582edadedf805bc432b7fb8c6392387
tests/test_tool_schemas.py            8b2298572bba11c341edef60a39e55209ce06b9f
```

- Контекст базы совпадает с родителем источника `a58745539`: 4 изменяемых пути (`capability_registry`, `tool_result`, `tool_router`, `test_tool_schemas`) имеют одинаковые blob-ы в `a4eaebc5e` и `a58745539`; два новых файла в базе отсутствуют. Значит перенос применился к идентичному контексту.
- `728bba786` — не ancestor базы (ветка отведена от LP-12-C), но перенесён ровно один продуктовый коммит: `git log a4eaebc5e..56b82ab26` содержит только `bb577c309` и `c262ca60c`.

## 3. Version-only bump

- Отдельный коммит `c262ca60c`, 5 файлов / 9 вхождений (1+1+3+3+1).
- Обратная замена `2.58.286 → 2.58.285` на уровне байтов даёт файл, побайтово равный blob-у базы, во всех 5 файлах; иных отличий нет.
- BOM сохранён: `config/settings.py` начинается с `EF BB BF` и в базе, и в кандидате.
- Runtime `APP_VERSION` = `2.58.286` (`import config.settings`).
- `git diff --check a4eaebc5e 56b82ab26` — exit 0.

## 4. Тесты (venv проекта, Python 3.12, запуск из worktree кандидата)

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_action_runtime_contract.py tests/test_tool_schemas.py` | **89 passed** (5.08 s) |
| Профиль dispatch/tool-loop (9 файлов: router, tool_loop, calling, chains, coordinator, caps_tool_results, mca11, contract, tool_schemas) | **341 passed** (8.81 s) |
| Профиль capability registry/adapters/gates (7 файлов) | **177 passed** (11.38 s) |
| Профиль core route/decision/agentic (4 файла) | **158 passed** (6.02 s) |
| `pytest -q tests/test_webapp_api.py` | **171 passed**, 1 pre-existing deprecation warning |
| `compileall` по 7 изменённым py-файлам | exit 0 |
| `python -m tests.routes_contract --check` | CHECK OK, exit 0 |

Оракулы не ослаблены: удалённых строк в тестах нет, кроме литералов версии `2.58.285` в `test_q07_field_stats.py`; в новом файле нет `skip`/`xfail`. Интеграционные проверки реальные: `test_dispatch_default_allow_is_byte_identical_for_all_canon_tools` (хук ровно один раз на 19 инструментов, вывод и порядок), `test_dispatch_unknown_tool_does_not_invoke_action_hook`, `test_dispatch_deny_decision_blocks_handler` (handler не вызван), `test_make_envelope_emission_is_unchanged`, `test_capability_metadata_table_covers_existing_capabilities`, AST-проверка импортов.

**Про именованные профили 233/158/147:** в репозитории нет манифеста/раннера профилей; builder использовал эквивалентные наборы 341/177/158. Это честная замена, не сокращение охвата: затронутые `tool_router`/`capability_registry`/`tool_result` покрыты, 158 совпал точно, 341 — надмножество dispatch-профиля. Блокером не считаю.

## 5. Независимая runtime-проверка (собственный probe, не тесты builder'а)

Дифференциальный прогон на базе `a4eaebc5e` и кандидате `56b82ab26`, реальный `ToolRouter.dispatch` с детерминированными handler-заглушками всех 19 инструментов:

- канон инструментов: 19 имён, SHA-256 сериализации `TOOL_CALLING_TOOLS` **одинаков** (`4454c109…70ddf4ad`) на базе и кандидате;
- `LEGACY_ENVELOPE_KEYS` — те же 12 ключей; `make_envelope` для образца даёт одинаковый SHA-256 (`7ea98dc3…`) на базе и кандидате; новые 4 ключа только объявлены в `CANONICAL_ENVELOPE_KEYS` (`services/tool_result.py:114-121`) и не эмитятся;
- все 19 инструментов дошли до handler'а ровно один раз, порядок совпал; хэш фактических аргументов handler'ов (`SEEN_SHA 1cbd5b5d…`) и выводов (`OUTS_SHA cefdf5ed…`) идентичен базе — хук не мутирует аргументы;
- неизвестный инструмент отсекается до хука (хук не вызван);
- deny-решение: handler не вызван, возвращена `ОШИБКА … действие отклонено (ref_out_of_scope)`;
- fail-open: исключение внутри хука не ломает dispatch (handler выполнился); `None`-решение также безопасно;
- метаданные capability не меняют статус: `ready/""` и `unsupported/no_tool` сохраняются, unknown — без метаданных; `as_dict()` добавляет только 5 аддитивных ключей (`capability_registry.py:144-171`);
- новых импортов shell/SQL/HTTP нет: `action_runtime.py` импортирует только `base64/dataclasses/json/re/time/typing`; в `tool_router.py` один внутренний импорт `services.action_runtime` (`tool_router.py:100`, вызов `:2327-2337`).

## 6. Продуктовое поведение и риск

Изменённые поверхности: `action_runtime` (новый контракт, никем не исполняется), аддитивные ключи конверта, `ToolContext` (+3 поля в конце сигнатуры), один default-allow хук, аддитивные метаданные capability, тесты. Не изменены: `tool_loop.py`, `services/tool_schemas.py` (канон 19 инструментов), media/image handlers, prompts, `web/**`, схема БД, зависимости, лимиты/квоты. Миграций нет (ни одного migration-файла), новых зависимостей нет, startup-сетевых/LLM-вызовов нет (импорт чистый).

Риск выката низкий. Единственное runtime-влияние хука — вызов чистой синхронной функции перед handler'ом; fail-open. Метаданные меняют только read-model `capability_view`/inspector (аддитивно; F-5). Потребители проверены тестами (`webapp 171`, `routes_contract`, capability-профиль 177).

## 7. Обязательные postdeploy-проверки DevOps (кандидат `56b82ab26`)

1. Идентичность: `git rev-parse HEAD` на сервере = `56b82ab2621e2d2e3144e61fecff6569ed0bfb83` (или точный approved merge-commit с тем же tree), `APP_VERSION=2.58.286`.
2. Health/identity дважды с интервалом: HTTP `/healthz` 200, version 2.58.286, без restart-loop; journal без новых ERROR/Traceback.
3. Схема: `PRAGMA user_version` и счётчик таблиц не изменились (ожидаемо v51/134), миграций не запускалось.
4. Канон: все 19 инструментов присутствуют, `TOOL_CALLING_TOOLS` SHA-256 = `4454c109775a59e66e2ea1a10a9904f2991c246cfb24f38997f89cde70ddf4ad`.
5. Read-only dispatch sweep (или эквивалент): 19 инструментов доходят до handler'а один раз, аргументы не мутируются, ошибок хука нет.
6. Capability metadata: поля `output_types/effect/idempotent/retryable/auth_class` присутствуют в `capability_view`, статусы/reason_code не изменились.
7. Topics/`REASON_CODES` (mca_events) не изменились; новых фоновых задач/сетевых вызовов при старте нет.
8. Диск: свободное место + `python manage.py disk audit` и `disk cleanup` (deploy-пул keep=2).
9. Rollback: code-only на `a4eaebc5e` (без схемных/данных-операций), затем health/version.

## 8. Находки

**D-1 (non-blocking, evidence accuracy).** `plans/reports/release-2.58.286-assembly.md` указывает для C1-патча SHA-256 `b1391679…`, 89 640 байт, и для полного diff — `4bb94d0c…`, 437 197 байт. При стандартных настройках git эти значения не воспроизводятся: фактический C1-патч — 68 186 байт / `4a12a2a0…`; полный `a4eaebc5e..56b82ab26` — 242 124 байта / `a2687bfd…`. Варианты `--full-index`, `-U5/-U10/-U12..26`, `--patience/--histogram/--minimal` и `git show` дают другие значения; метод, породивший цифры отчёта, не установлен. Идентичность при этом доказана напрямую (6 blob-ов + байт-идентичность commit-diff), поэтому вывод не зависит от этих констант. Кандидат менять не нужно (это сломало бы review); рекомендуется зафиксировать эрратум в следующем docs-коммите, не входящем в релиз.

**Наследуемые C1 F-1..F-6** остаются неблокирующими и не пересматривались: deny-list неполон по вариантам имён (F-1), ref-токены не подписаны (F-2), `origin/sha256` не валидируются (F-3), дублирующий канал выходов (F-4), `as_dict()` всегда эмитит 5 ключей (F-5, deploy-facing: inspector), baseline-падение `test_checkup_contract` (F-6, в прогнанных наборах не встречалось).

## 9. Честные пробелы

- Полный `pytest tests` не прогонялся (как и в предыдущих механических сборках); прогнаны назначенные наборы и затронутые поверхности, 0 failed.
- Deploy/effective-state не проверялись: это зона DevOps, вердикт — только готовность к выкату, не подтверждение прода.
- UI/Browser Use не применимы: `web/**` не менялся; F-5 проверен кодом и тестами потребителей.
- Причина расхождения контрольных SHA в assembly-отчёте не установлена (D-1); на идентичность кандидата не влияет.

## Заключение

`56b82ab26` = одобренный AR-C1 + version-only bump + assembly-отчёт, без иных продуктовых изменений. Канон 19 инструментов, legacy-конверт и dispatch-поведение идентичны базе; хук default-allow, deny/fail-open семантика подтверждены; метаданные аддитивны и не меняют статусы. Кандидат готов к release-preparation и выкату по чек-листу §7.