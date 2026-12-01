# Release 2.58.292 — mechanical assembly (image-edit execution + self-diag source-reader)

**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-292-e41b7c60`, ветка `release/2.58.292`.
**База:** `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` (production 2.58.291).
**Кандидаты (оба APPROVED_FOR_RELEASE_PREPARATION):**

| # | Кандидат | Tree | Review | Коммит review |
|---|---|---|---|---|
| 1 | `b1303eefbde98e1f7c167695ee9056149d2bd28f` | `6c1ff56be746d867be993107e3cc44f91764ebdc` | `plans/reports/image-edit-execution-review-r1.md` | `14814e1d0` |
| 2 | `52a54fda9b4cafc5552fe759e14d6283a0727a3c` | `6bdc1064da4cc1a2b51d5f8b73d823c449e6c8b4` | `plans/reports/self-diag-source-reader-review-r1.md` (r2) | `3bdbea586` |

Review-отчёты в дерево релиза **не входят** (они живут в коммитах `14814e1d0`/`3bdbea586`, как и в предыдущих релизах). `52a54fda9` принёс свою r1-редакцию отчёта как часть ветки — файл осознанно исключён; в релизе только продуктовые пути, bump и этот отчёт.

## Состав изменения (13 файлов продуктового состава против базы + этот отчёт)

8 продуктовых/тестовых + 5 version-only. Никаких промптов, настроек (кроме литерала версии), DDL, зависимостей, `media/`, `handlers/`, `web/`.

| Файл | Источник | Base blob | HEAD blob |
|---|---|---|---|
| `services/direct_chat_service.py` | **union** (оба кандидата) | `9e423591a2da4d564e9c1ec9a82deaaf75cb62d2` | `4e37c0fa211b2bda8d9112117364ebd81ddcac02` |
| `services/tool_router.py` | **union** (оба кандидата) | `44feecbbadb0048a46fac7b4b8a132641e6ede6e` | `bf0f05039d6c823134e311ee2ff62d11ba7a5b4a` |
| `services/direct_execution.py` | только кандидат 1 | `d0800462eb1aa23901126c5f271bf7a5de8f0df1` | `d92e6e3895ba00e17a74bf477336e2d099d75149` = c1 |
| `services/direct_l1.py` | только кандидат 1 | `18cf59c52c7ed3c7d32adc15b1a72526b680c1eb` | `10e848dc8e4ebad230835968e4161c278a3a6136` = c1 |
| `tests/test_direct_execution_image_edit_derivation.py` (new) | только кандидат 1 | — | `aaec19977e8622f37503d43c3c38fa015395f104` = c1 |
| `tests/test_p0_media_phantom_intent.py` | только кандидат 1 | `8da3b34326aaa9190a53c991eaa2a91365ab3aa5` | `4d4fba183e973f0efe35d84fee9ff27768936c65` = c1 |
| `tests/test_diagnostic_probes.py` | только кандидат 2 | `2f7fffd8bc9cc71aa2f057686b21d17e2129bd83` | `b4da5bff61cbfe7fc04265525f50f75f908d520a` = c2 |
| `tests/test_selfdiag_corrective_research.py` | только кандидат 2 | `895562cc56f80b9282d2eb18e5159bde766c6413` | `ef16b0b37989cb9ef895a14b707e28b45b849943` = c2 |

Шесть файлов с единственным источником **побайтово равны** blob'ам своего кандидата (не «эквивалентны», а тот же git blob).

### Расхождение с постановкой задачи (честно)

- Кандидат 1: фактический net diff `bfea4f164..b1303eefb` — **6** файлов, не 5: кроме перечисленных в задании в него входит `tests/test_p0_media_phantom_intent.py` (осознанное изменение ожидания `ASSOC_MISSING` → `ASSOC_RESOLVED` + assets, часть фикса intake; подтверждено review r1 §6). Файл включён как часть одобренного кандидата.
- Кандидат 2: продуктовый диф `bfea4f164..52a54fda9 -- services tests` — **4** файла (2 сервиса + 2 теста), не 3.
- Под overlap попадают ровно 2 файла; других пересечений между кандидатами нет.

## Union: доказательство в обе стороны

Объединение получено реальным 3-way merge (`ort`), без ручных правок и без конфликтов. Затем история сведена в один продуктовый коммит.

- Изменённых строк в общих файлах ровно сумма: `direct_chat_service.py` 46 + 117 = **163**; `tool_router.py` 52 + 39 = **91**.
- `git diff b1303eefb..be8c565f2 -- services tests` (union против кандидата 1) **побайтово совпадает** с `git diff bfea4f164..52a54fda9 -- services tests` — 4 файла / **15 hunks**, после нормализации номеров строк в `@@` тела hunks идентичны.
- `git diff 52a54fda9..be8c565f2 -- services tests` (union против кандидата 2) **побайтово совпадает** с `git diff bfea4f164..b1303eefb -- services tests` — 6 файлов / **21 hunk**, тела идентичны.

(Доказательство относится к продуктовому коммиту `be8c565f2`; последующий version-only коммит меняет в `tests/` только литерал версии в `test_q07_field_stats.py`, что в union-доказательство не входит.)

То есть ни один hunk не потерян, не переписан и не продублирован; поведение каждой стороны сохранено полностью. Области не пересекаются: media intake/derivation/`edit_image` target specs (кандидат 1) против announced-tool reconciliation и `inspect_runtime` arguments (кандидат 2).

## Version bump 2.58.291 → 2.58.292

Тот же паттерн, что у 2.58.291 (`4a182289c`): **5 файлов / 9 вхождений**, +9/−9, отдельный коммит.

| Файл | Base blob | HEAD blob | Вхождений |
|---|---|---|---|
| `config/settings.py` | `e85b4d02e26d…` | `794057c343e2…` | 1 |
| `plans/docs/param-registry-round1025.meta.md` | `3604eb8bccc1…` | `63893e63f7bc…` | 1 |
| `tests/test_q07_field_stats.py` | `1bffba93c895…` | `e1d3d4559a84…` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | `b643aaf54929…` | `01d80a568355…` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | `159cd65fd413…` | `f7919251b4bb…` | 1 |

Доказательство «только литерал»: байтовая замена `bytes.replace(b"2.58.291", b"2.58.292")` с контролем числа вхождений; обратная замена в каждом файле даёт исходный blob (`reverse_equal=True` для всех 5). Word-diff показывает только `2.58.291` → `2.58.292`. `git grep -c 2.58.292` = ровно эти 5 файлов (1/1/3/3/1). Исторические упоминания `2.58.291` в коде кандидата 1 (`LIVE 2.58.291 (photo + caption edit)` — факт инцидента) и в evidence/review **не** переписаны.

## Прогоны (venv проекта, Python 3.12)

| Набор | Результат | Комментарий |
|---|---|---|
| Обязательный: `test_direct_execution_image_edit_derivation.py` + `test_selfdiag_corrective_research.py` + `test_diagnostic_probes.py` | **121 passed, 2 failed** | ровно 12 + 109 passed; 2 падения — предсуществующие |
| Direct-профиль (15 `test_direct*.py`) | **461 passed, 7 failed** | все 7 имён воспроизведены на базе |
| Image-профиль (14 `*image*.py`, включая новый файл) | **435 passed, 1 failed** | падение воспроизведено на базе |
| Action-runtime профиль (6 `test_action_runtime_*.py`) | **174 passed, 0 failed** | — |

Предсуществующие падения (точные имена):

1. `tests/test_selfdiag_corrective_research.py::TestContinuationContext::test_continuation_plan_uses_real_ledger_report_and_reads_code`
2. `tests/test_selfdiag_corrective_research.py::test_direct_l1_addendum_and_outage_keeps_previous_decision`
   — причина: локальные `_Stub._l1_reply_block()` не принимают `preserve`; на базе `direct_chat_service.py` уже вызывает `preserve=True`. Review r2 независимо получил те же 2 падения на базе; диф кандидата эти заглушки не трогает.
3. `tests/test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure`
4. `tests/test_direct_fallback_recompose_asap32.py::TestGenerateChatRecompose::test_chat_recomposed_under_fallback_budget_tools_kept`
5. `...::test_chat_no_adapter_primary_sized_payload_fallback`
6. `...::test_chat_adapter_failure_loud_oversized_diagnostic`
7. `...::TestGenerateStrengthenedDiagnostics::test_generate_adapter_error_loud_and_payload_intact`
8. `...::test_generate_adapter_invalid_shape_loud`
   — 3–7 (пп. 3–8) прогнаны на отдельном checkout базы `bfea4f164`: **идентичный набор 7 имён** (26 passed / 7 failed) → новых падений нет.
9. `tests/test_cfg02c_image_isolation.py::TestSharedCeilingHonesty::test_usage_breakdown_separates_user_and_cover` — на базе тот же результат (18 passed / 1 failed).

Примечание по среде: первый прогон image-профиля упёрся в per-test timeout 60 с на `test_image_generation_round1023::test_no_plaintext_image_key_in_repo` (сканирование дерева worktree). Файл отдельно — 58 passed за 49 с; повторный прогон профиля — 435 passed / 1 pre-existing failed. Это среда, не диф.

## Статические проверки

- `python -m compileall -q services tests web` → exit 0.
- `python -m tests.routes_contract --check` → `CHECK OK`.
- `git diff --check bfea4f164..HEAD` → exit 2, **единственная** находка: `tests/test_direct_execution_image_edit_derivation.py:486: new blank line at EOF` (review r1 N4, non-blocking). Не исправлено намеренно: правка изменила бы blob нового файла и нарушила бы побайтовое равенство кандидату 1.
- `web/` в диффе отсутствует → `node --check` не требуется.

## Границы и откат

- Всего 13 файлов продуктового состава + этот отчёт: 8 продуктовых/тестовых + 5 version-only. DDL/`CREATE|ALTER|DROP` в `services/` — 0 вхождений.
- Нет изменений в `prompts/`, `media/`, `requirements*`, `database.py`, `services/migrations/`, `handlers/`, `docker/`, `web/`.
- Откат: **`bfea4f1646adf9f678f3070f08d6b447dafb2aa6`** (production 2.58.291). Откат — deploy предыдущего SHA; схема БД, данные, настройки и секреты не меняются, миграций нет.
- Push, deploy и правки очереди/чекпойнта не выполнялись — это задача DevOps/Orchestrator.
