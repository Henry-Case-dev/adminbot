# Release 2.58.290 — mechanical assembly (AR-C4 reconciliation + AR-C5 authorization + probe reasoning)

**Роль:** сборка релиза из трёх независимо одобренных кандидатов (`APPROVED_FOR_RELEASE_PREPARATION`) + отдельный version-only bump. Продуктовых правок в этой задаче не делалось.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-290-arc45-9c3f2e18`, ветка `release/2.58.290`.
**Дата:** 2026-12-02. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не трогались.

## Идентичность

| Роль | Значение |
|---|---|
| Base (production 2.58.289) | `47ca9e6c5e66ae6963bb27bd09fce056023fe4fb` (tree `3dc8622c45a32ef82939f9953f24b7b1509ea975`) |
| Кандидат 1 — AR-C4 | `e55d3b959be56e54f361076d32f64a2015c6167d` (tree `c4733a0ab31373a3234a2e6e7a57ba1f623db8d9`), ветка `feat/ar-c4-reconciliation`, base `e10582249` |
| Кандидат 2 — AR-C5 | `3eb9ff4a3198899c64339543d2172ea09afe6ff3` (tree `661735bea082792d9898961d1dc13b493cdabffe`), ветка `feat/ar-c5-authorization`, base `d60ce1cc6` |
| Кандидат 3 — probe reasoning | `36230c82b2c7164edd312f92a4b976224201995a` (tree `d4bae5e3a7c3b2fb390f00f68f6be6af6fcc7d5f`), ветка `hotfix/probe-reasoning`, base `47ca9e6c5` |
| Review AR-C4 (r2) | `41872b039` → `plans/reports/ar-c4-review-r1.md` |
| Review AR-C5 (r3) | `cf9dab34c` → `plans/reports/ar-c5-review-r2.md` |
| Review probe | `123e7fe6a` → `plans/reports/probe-reasoning-review-r1.md` |
| Commit AR-C4 (cherry-pick ×3) | `1820a27f8`, `496b2f950`, `027dfe92b` (оригиналы `6558e21f4`, `43040fbf6`, `e55d3b959`) |
| Commit AR-C5 (net diff) | `15f96500f` (tree `4361606a3ea51d34958e558285a52fb3e16a76bc`) |
| Commit probe (cherry-pick) | `a36a64e0e` (оригинал `36230c82b`) |
| Version-only commit | `914543371` (tree `55bedbd952ddf540fd7e8ba0c6651bf4ba6253e7`) |
| Этот evidence-коммит | финальный HEAD ветки `release/2.58.290` |

## Метод сборки

1. **AR-C4 — whole-commit cherry-pick** трёх коммитов. Base `e10582249` — предок `47ca9e6c5`, а 2.58.289 не менял ни один файл AR-C4, поэтому конфликтов нет. Все 6 файлов после cherry-pick побайтово равны кандидату.
2. **AR-C5 — net product/test diff** `git diff d60ce1cc6..3eb9ff4a3 -- services tests` (10 файлов), применён `git apply -3`. Отклонённый lexical-коммит `f285cea97` **не применялся**; net diff уже содержит его откат (F1 rework «состав хода решает семантика, не лексика»). 8 из 10 файлов побайтово равны кандидату; два файла требуют осмысленного объединения с AR-C4/2.58.289 (ниже).
3. **Probe — cherry-pick** `36230c82b` (родитель — release base, файлы не пересекаются). Оба файла побайтово равны кандидату.
4. Review-коммиты (`41872b039`, `cf9dab34c`, `123e7fe6a`) в релиз не входят.

## Побайтовая идентичность (HEAD `914543371`)

Blob каждого файла в HEAD сверен с blob кандидата (`git rev-parse <cand>:<path>` == `git rev-parse HEAD:<path>`). `MATCH` — точное совпадение; `UNION` — два файла, где пересечение слайсов требует объединения (см. ниже).

| Файл | Blob в HEAD | Статус |
|---|---|---|
| `services/direct_chat_service.py` | `9e423591a2da4d564e9c1ec9a82deaaf75cb62d2` | **UNION** (AR-C4 `b730dd24f` / AR-C5 `3e299bee2`) |
| `services/mca_intents.py` | `f34f2f2b48e62eecac256cf6a74d93fa33c1e287` | MATCH AR-C4 |
| `services/mca_vision.py` | `dbc888d7329cb520d11c2b6d8c29cff23ce7a379` | MATCH AR-C4 |
| `services/task_supervisor.py` | `03f19a72e0917bf2d39ae724e975e3f03bfa8695` | MATCH AR-C4 |
| `services/worker_budget.py` | `74b074a6a0254fba104ad458cf13cea88368c7be` | MATCH AR-C4 |
| `tests/test_action_runtime_reconciliation.py` | `7464260e93d4be878e3d5638990c366bc140e06b` | MATCH AR-C4 |
| `services/action_policy.py` | `ee00f70279f856d70063cf44fd3a8a3d3d6677fe` | MATCH AR-C5 |
| `services/action_runtime.py` | `81f4a184569c6b1947ff400d634373d9c69462d4` | **UNION** (AR-C5 `a296e8054`) |
| `services/direct_capabilities.py` | `54302035d95a63be47a0f0dee09648b57e9af61b` | MATCH AR-C5 |
| `services/image_generation.py` | `d57aee1e4996f8307d8ae43937cfaf65162052b7` | MATCH AR-C5 |
| `tests/test_action_runtime_authorization.py` | `027d9e022354094ec77085751308219b46d177dd` | MATCH AR-C5 |
| `tests/test_action_runtime_contract.py` | `470624beae519dcb9e64282aaeb329eff4a10fef` | MATCH AR-C5 |
| `tests/test_addtr_postgen.py` | `0b85a5b3a774be06894068df9beb1d299ba2cdc0` | MATCH AR-C5 |
| `tests/test_p0_meme_image_only.py` | `11736340aa712a2a01f781f72a26ac271e572905` | MATCH AR-C5 |
| `tests/test_rlr_negative_matrix.py` | `283ae34d9e4db4db911384afd83983e8fadfd0fb` | MATCH AR-C5 |
| `services/llm_probe.py` | `e1846ab6ddedff627d4b804853a5f876f08f1ffd` | MATCH probe |
| `tests/test_llm_probe_routing.py` | `67853c8285ccbbc2bcf94fd1a60bba41fb131963` | MATCH probe |

Итог: 15 из 17 продуктов/тестовых файлов — побайтово кандидаты; 2 файла — объединение, описанное ниже. Ни одного третьего файла сверх трёх слайсов и version-only набора.

### Объединения (2 файла)

**`services/action_runtime.py`.** Кандидат AR-C5 построен на blob `f67fd76f` (до 2.58.289), а релиз уже содержит AR-C1/AR-C2 (`resolve_output` + `allow_text`, blob `a56ec8b3`). Применены ровно три хунка AR-C5: module docstring, docstring `ActionAuthorization`, `authorize_action` → `services.action_policy`. Изменения AR-C1/AR-C2 (`allow_text`, `REASON_MISSING_OUTPUT`) сохранены; `git diff HEAD -- services/action_runtime.py` до коммита показывал только эти три хунка, без откатов.

**`services/direct_chat_service.py`.** AR-C5 удаляет ранний выход «картинка доставлена → текст подавлен», а AR-C4 разместил внутри этого блока durable-backfill квитанции. Объединение:
- подавление текста остаётся удалённым (AR-C5 COMP-05), `text reply suppressed` в файле — 0 вхождений;
- `ensure_media_receipts` сохранён на пути молчаливой артефакт-доставки (без изменений от AR-C4) и добавлен на продолжающийся текстовый путь под существующим guard `_image_delivered_this_turn(...)` — то есть обязательство AR-C4 COMP-15 («подтверждённая медиа-доставка → квитанция до завершения хода») не потеряно, но и не возвращает подавление текста;
- breaker-reset AR-C5 в молчаливом пути сохранён;
- `_claim_resume_intent(user_id=...)`, `_resume_intent_run_facts`, отмена/revoke-логика AR-C4 не тронуты.

### Сравнение деревьев `services` + `tests`

Diff HEAD против каждого кандидата полностью объяснён: чужие слайсы + дельта 2.58.289, которую кандидат не содержит + version-only `tests/test_q07_field_stats.py`. Проверка множеств — `unexplained=[]`, `missing=[]` для всех трёх:

- vs AR-C4 `e55d3b959`: 20 путей = AR-C5 (10) ∪ probe (2) ∪ дельта `e10582249..47ca9e6c5`.
- vs AR-C5 `3eb9ff4a3`: 19 путей = AR-C4 (6) ∪ probe (2) ∪ дельта `d60ce1cc6..47ca9e6c5` ∪ version-only test.
- vs probe `36230c82b`: 16 путей = AR-C4 (6) ∪ AR-C5 (10) ∪ version-only test.

Деревья кандидатов (`c4733a0ab`, `661735bea`, `d4bae5e3a`) — частичные слайсы на разных базах, поэтому целиком с HEAD не совпадают; побайтовая таблица выше и есть точное доказательство состава.

## Version bump 2.58.289 → 2.58.290

Тот же паттерн, что у 2.58.289 (`bec843da5`): 5 файлов / 9 вхождений, +9/−9. Отдельный коммит `914543371`.

| Файл | Base blob | HEAD blob | Вхождений |
|---|---|---|---|
| `config/settings.py` | `87127f1d14dfd1c79bb713654d3ac51e1b4ff134` | `c89be4dbeef29ab82c945d2c0daedaeb6b310692` | 1 |
| `plans/docs/param-registry-round1025.meta.md` | `ddda3dacb8cddb3a914a247ae98504b374f0bb7d` | `4710607a8c488c5180e7bf93bfa9d6d9ea914abf` | 1 |
| `tests/test_q07_field_stats.py` | `d83acf5cfc3194504cd8ac9826f1377dd5bcd353` | `572ebac6033c35e4f6bd40c3590e4e79389ef1f1` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | `6c5f648ebb8665d858f3d610a06acd72852ebeac` | `62c2dd251ddd4d7eaa28b2ede59532ddc643edb6` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | `a570d4bd07acc26576afa0b7c604dd03768a9921` | `59a1af08e7cf5f7a2be2b4b3a6d5df9da4a19d8f` | 1 |

Доказательство «только литерал»: байтовая замена `bytes.replace` с контролем числа вхождений; обратная замена `2.58.290 → 2.58.289` в каждом файле даёт blob, **побайтово равный** base (`reverse_equal=True` для всех 5). BOM/CRLF сохранены (`config/settings.py` — BOM+CRLF, остальные — без BOM, LF). Word-diff `--word-diff-regex='[0-9.]+'` — только `[-2.58.289-]{+2.58.290+}`.

## Прогоны (venv проекта, Python 3.12)

| Набор | Результат | Комментарий |
|---|---|---|
| `test_action_runtime_reconciliation.py` + `test_action_runtime_authorization.py` + `test_llm_probe_routing.py` | **87 passed** | 20 + 34 + 33 — ровно как в трёх review |
| Action-runtime + image/meme (14 файлов: contract/media/plan/reconciliation/authorization, p0_meme, rlr, addtr, image_generation, unified_image, asap5_image, soul1_capability, cfg02b, tool_schemas) | **438 passed** | новых падений нет |
| Direct-chat suite (21 файл: `test_direct_*`, asap7/asap8 direct, soul1 direct, rc direct) | **600 passed, 7 failed** | те же 7 падений воспроизведены на 2.58.289 (`991988e6c`, base+docs): `test_build_l1_context_bot_replies_caps_and_limit`, `test_direct_fallback_recompose_asap32` ×5, `test_lag400_middle_topk_under_pressure` — pre-existing |
| mca19 A–G + rework + evol_vision | **178 passed, 2 failed** | `test_vision_routes_in_fixture_baseline`, `test_js_mirrors_mod_vision` — ровно как в review AR-C4 (pre-existing) |
| 10 image/tool файлов review AR-C4 | **336 passed, 1 failed** | `test_write_points_go_through_single_writer` (census allowlist-drift) — ровно как в review AR-C4 |
| `test_status_service` + `test_webapp_api` + `test_round106_ia_smoke` | **256 passed, 3 failed** | `test_youtube_gate_only_summary`, `test_modules_exactly_11`, `test_access_windows` — ровно как в review probe (pre-existing) |
| `test_deep_sleep` + `test_frontend_tab_mapping` | **86 passed, 3 failed** | frontend-mirror drift — ровно как в review probe (pre-existing) |

Все падения — предсуществующие на base/2.58.289 и не связаны с собранным диффом; ни один затронутый слайсом файл в этих наборах не отказывает. Новых отказов нет.

## Статические проверки

- `python -m compileall -q services tests` → exit 0.
- `python -m tests.routes_contract --check` → `CHECK OK` (`tests/fixtures/routes_contract.json` соответствует `web/api/routes.py`).
- `git diff --check 47ca9e6c5..HEAD` → exit 0, whitespace-ошибок нет.

## Границы изменения

- Всего в `47ca9e6c5..HEAD` 22 файла: 17 продуктов/тестовых трёх слайсов + 5 version-only.
- Затронутые каталоги: `config`, `plans`, `services`, `tests`, `tools`.
- Нет изменений в `prompts/`, `media/`, `web/`, `requirements*`, `database.py`, `services/migrations/`, `handlers/`, `docker/`.
- Нового DDL нет: в diff по `services/` нет `CREATE TABLE`/`ALTER TABLE`/`DROP TABLE`/`CREATE INDEX`/миграций. Схема не меняется (`v48`, DDL 0).
- `config/settings.py`: единственное изменение — литерал `APP_VERSION = "2.58.290"`; остальной файл байт-идентичен base (доказано обратной заменой).
- Runtime-данные, настройки, ключи и секреты не читались и не писались; рабочее дерево перед evidence-коммитом чистое (`git status --porcelain` пуст).

## Откат

`47ca9e6c5e66ae6963bb27bd09fce056023fe4fb` (production 2.58.289). Откат — deploy предыдущего SHA; схема БД, данные, настройки и секреты не меняются, миграций нет.

## Остаётся вне этой задачи (честные пробелы)

- Push и deploy `release/2.58.290` на production штатным процессом, проверка фактической identity/версии (`APP_VERSION=2.58.290`), health, effective-state и свободного места — задача DevOps, не выполнялась.
- Живые Telegram-проверки семантической композиции AR-C5: «чистая» просьба о картинке → одно сообщение (модель отвечает пустой строкой), картинка + осмысленный текстовый запрос → картинка и текст доставляются оба.
- Живая проверка AR-C4 reconciliation: рестарт между производством и доставкой → повторная доставка того же артефакта без платного вызова; reaper-терминал → `delivery_unknown`, без слепого повтора; отмена/revoke до отправки.
- Живая проверка probe после выката: reasoning-модель даёт `reasoning_only` (non-fatal `ok=true`) вместо ложного `empty_response`, диагностический бюджет 256.
