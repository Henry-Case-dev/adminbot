# EPIC-LP-RELEASE-01 — release candidate 2.58.347

Собран в чистом worktree от базы `255a8d14` из трёх независимо одобренных
fix-коммитов. Deploy/push/SSH/production не выполнялись; менялись только
release worktree и этот evidence-каталог.

| | |
|---|---|
| База | `255a8d143cc13b577590b9c6b2e68048c35c23a0` (2.58.346, tree `9cbfeee4`) |
| **Code candidate** | **`7a0694942b888d6afa876ab0eab13f7244017632`** (tree `4534099541956190bd58813ab6a6f5c97fc91a04`) |
| Release candidate (+ этот evidence-каталог) | `git rev-parse HEAD` этого worktree |
| Branch | `release/2.58.347-lp-fixes` |
| APP_VERSION | `2.58.347` |
| Schema | global `PRAGMA user_version` 63, shop schema 55 — без изменений, новых DDL нет |
| Rollback | код-онли на `255a8d14` (2.58.346); схема и данные те же |

Полная идентичность — `IDENTITY.md`, история merge — `HISTORY.md`,
конфликты — `CONFLICT-MAP.md`, версия/схема — `VERSION-SCHEMA.txt`.

## Что входит в 2.58.347

Три одобренных среза, влитых настоящими merge-коммитами:

1. **Moderation r3** `74fcbadc` (tree `43e547f6`) — reply на чужую карточку
   модерации несёт структурный `action_named` от модели: ответ только с
   параметром (срок/цель) наследует действие карточки, а явно названное
   другое действие (mute/reverse) отменяет одноразовый черновик и
   обрабатывается обычным L1/Writer. Typed-коды отсутствия цели сохраняют
   действие карточки; неудачный handoff отменяет обе половины черновика.
   Seal `shop.moderation.intent` → `shop-moderation-intent-09`
   (`984370f97238`), factory pin `e6ba78788034`. Owner/Writer/Personality/
   Style промпты не менялись.
2. **Shortfall R11-F1** `95f95842` (tree `c0e8678d`) — failed/unknown
   последний запуск после реальной доставки больше не превращает заказ в
   `delivered`/`stars_paid`: settlement даёт `failed` + `refund_attention`,
   один credit и одну attention-запись. Durable-счётчик исполненных запусков
   тратит `max_runs`, счётчик доставленных считает только полностью
   доставленные запуски.
3. **Shop UI M1–M4 + CSS** `8b55a0d1` (tree `262afbad`) — Mini App 320:
   нижняя навигация сохраняет целые подписи и счётчики; admin free intake
   идёт через реальный server preview (`admin_bypass`); 320/390 scope chip
   переносится; «Активные» — честный allow-list без refund/expired и без
   срока вне active; длинный admin-статус на 320 переносится, а не режется.

Поверх базы 2.58.346 (web/auction/avatar/calendar/preview линия) и только
эти три среза; плюс release-bump `7a06949` (`APP_VERSION` + release note,
pin метаданных каталога).

## Проверки Builder (candidate `7a06949`)

Все прогоны — `pytest -q -p no:randomly`, Python 3.12.16, кроме JS (`node`).
Raw-логи Builder — в `logs/` (21 файл).

| Набор | Результат | Сверка с базой |
|---|---|---|
| Moderation (27 файлов: `test_moderation*`, `test_shop_panel*`, `test_shop_pending_input*`, `test_shop_moderation_*`) | **650 passed / 5 failed** | 5 падений воспроизведены 1:1 на `255a8d14` теми же node ID |
| Shortfall: группы 1–4 (delivery/shortfall/managed 74, settlement 76, free task 71, schedule 43) | **264 passed** | 0 падений |
| Execution/calendar/agentic cluster (interval, mca01, policy, prod agentic, calendar, shop agentic) | **149 passed / 2 failed** | 2 падения (`mca01`) воспроизведены на базе |
| Shop UI pytest (`css_320`, `rebuild_fix_255a`, `shop_web`, `shop_ui_backend`) | **121 passed** | — |
| Shop e2e (`commercial_path_law13_e2e`, `shop_acceptance_virtual_e2e`) | **70 passed** | — |
| JS `tests/js/shop*.js` (5 файлов) | **5/5 OK** | — |
| Web/auction/owner-free (6 файлов) | **212 passed** | 212 passed на базе |
| Media (7 файлов: moderation media, 342, media execution, native media tools) | **165 passed / 1 failed** | то же падение на базе |
| Prompt integrity (`direct_chat_prompts`, `prompt_versioning`, `prompt_field_audit`, `evol018_prompt_audit`, `prompt_baseline`) | **121 passed / 1 failed** | 1 audit-падение то же на базе; база дополнительно падает 13 раз из-за стале-пина factory-набора, который чинит moderation-срез |
| Version-contract callers (27 файлов) | **855 passed / 37 failed** | набор падений **идентичен** базе (diff пуст) |
| Registry/version pins (`test_round1025_f8_registry`, `test_release_manifest`) | **40 passed / 9 failed** | набор падений **идентичен** базе (9/9) |
| Собственные regression трёх fix'ов | **35 passed** | — |
| Version contract (`assert_version_contract`) | **OK**, `2.58.347` | — |
| `compileall` (bot/config/services/handlers/web/tools/tests) | **exit 0** | — |
| `node --check web/app.js`, `tests/js/shop_ui_test.js` | **OK** | — |
| `git diff --check base..candidate` | 1 предупреждение (blank line at EOF) | присутствует уже в одобренном `74fcbadc`, не вносится сборкой |

### Доказательство base-identical

Семь падающих node ID moderation/mca01 прогнаны **одним и тем же** выбором
на базе `255a8d14` и на candidate: **7 failed на обеих сторонах**, списки
совпадают (`logs/base-identical-7.out`). Отдельно подтверждены те же
падения media (1) и prompt-audit (1).

### Что база не проходила, а candidate проходит

- `test_shop_agentic_execution.py::test_task_plan_prompt_pins_match_registry`
  — на базе FAIL (`FACTORY_SET_SHA256_12` `cc3004e9b28f` ≠ фактический
  `2df213e3f4e7`), на candidate PASS (seal-бамп moderation-среза даёт
  `e6ba78788034` == фактический отпечаток). Это починка существующего
  расхождения, а не ослабление теста.
- 13 prompt-baseline тестов, которые на базе падают из-за того же
  рассогласования, на candidate проходят.

Ни один тест не ослаблен, skip/xfail не добавлены, тестовые файлы трёх
срезов сохранены байт-в-байт.

## Независимый combined-прогон (non-author executor, 2026-12-14)

Проверка выполнена **не автором** fix-коммитов в отдельных чистых worktree на
точных `7a069494` (tree `45340995…`) и `255a8d14` (tree `9cbfeee4…`).
Полные команды/выводы — `IDENTITY-EXEC.md`, сравнение — `COMBINED-COMPARE.md`,
 машиночитаемые наборы падений — `logs/combined/compare.json`.

| Набор (BATCHES §1–11) | Candidate `7a06949` | Base `255a8d14` | Candidate-only failures |
|---|---|---|---|
| Moderation | 5 failed / 650 passed | 6 failed / 635 passed | **0** |
| Shortfall groups 1–4 | 264 passed | 262 passed | 0 |
| Execution/calendar/agentic | 2 failed / 149 passed | 3 failed / 148 passed | **0** |
| Shop UI pytest | 121 passed | 116 passed (3 new files absent) | 0 |
| Shop UI e2e | 70 passed | 70 passed | 0 |
| Prompt integrity | 1 failed / 121 passed | 14 failed / 108 passed | **0** |
| Version-contract callers | 37 failed / 855 passed | 37 failed / 855 passed | 0 (same 37 IDs) |
| Registry/version pins | 9 failed / 40 passed | 9 failed / 40 passed | 0 (same 9 IDs) |
| Fix regressions | 35 passed | 19 passed (common files) | 0 |
| JS `tests/js/shop*.js` | 5/5 OK | 5/5 OK | — |
| static | compileall/node 0; diff-check 1 pre-existing blank line | compileall/node 0; diff-check 0 | — |

Общий набор падений — 45 уникальных node ID, все присутствуют на базе.
**Candidate-only = 0**; 15 base-only падений кандидат чинит (13
prompt seal/baseline + `test_referenced_prompt_keys_resolve` +
`test_task_plan_prompt_pins_match_registry`). 19 новых тестов в трёх новых
файлах проходят на кандидате и отсутствуют на базе; удалённых тестов,
добавленных skip/xfail нет.

`logs/combined/` force-add’ятся в Git (`.gitignore:46` игнорирует `logs/`) и
входят в `SHA256SUMS`; все записи манифеста tracked и проверяются
`sha256sum -c` из чистого checkout’а.

## Что осталось (вне этой задачи)

- Независимое review собранного candidate и продуктовая/визуальная приёмка —
  за Reviewer. Остающийся visual gap: независимый Browser Use на точном
  `8b55a0d1` (fixed 320 CSS) и официальный Telegram WebView/Mini App; реальные
  Telegram/Stars не проверялись.
- Deploy/production restart — не выполнялись. Evidence-only коммит и push
  release-ветки в штатный remote выполнены (§7); это не deploy и не приёмка.
- Исторические pre-existing падения (moderation 5, mca01 2, media 1,
  prompt-audit 1, 37 webapp, 9 registry) остаются существующим долгом; они
  не связаны с изменением и воспроизводятся на базе. Независимый combined
  прогон дополнительно фиксирует 45 общих node ID и candidate-only = 0;
  15 base-only падений кандидат чинит.

## Файлы пакета

- `README.md` — этот отчёт.
- `IDENTITY.md` — base/fix/merge/candidate, ancestry, окружение, версия/схема.
- `HISTORY.md` — граф, порядок merge, независимый tree-oracle, побайтовая
  сохранность срезов.
- `CONFLICT-MAP.md` — карта путей и merge-шагов, объяснение отсутствия
  конфликтов и двух замечаний (стале-пин на базе, blank line at EOF).
- `BATCHES.md` — точные file-списки/node ID каждого прогона для
  воспроизведения (`BATCHES.md` §1–11).
- `IDENTITY-EXEC.md` — raw identity/diff/ancestry/blob-команды независимого
  исполнителя.
- `COMBINED-COMPARE.md` — независимый combined-прогон, counts и failure sets.
- `PRODUCTION-LINEAGE.md` — 72 product-пути от production `70a34a62` и их
  prior-approval покрытие/gaps.
- `LEGACY-SHORTFALL.md` — read-only production-проверка `_runs_completed`
  перед деплоем.
- `VERSION-SCHEMA.txt` — точное чтение версии/схемы и rollback.
- `git-identity.txt` — raw `git log` базы, fix'ов, merge'ей и bump.
- `changed-files-vs-base.txt` — ровно 20 путей vs база.
- `logs/` — raw-логи Builder’а; `logs/combined/` — независимые candidate/base
  прогоны, `compare.json` и production legacy-check. Оба каталога force-add’ятся
  (`.gitignore` игнорирует `logs/`) и входят в манифест.
- `SHA256SUMS` — контрольные суммы всех файлов пакета, включая force-added
  логи; проверяются `sha256sum -c` из чистого checkout’а.
