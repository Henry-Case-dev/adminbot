# MOD-ACL-UX-01 reconciliation — 2027-01-02

Кандидат (product/test): `85ced0a318d4eeef8d93bab74060903e65863749`
(ветка `mod-acl-ux-01-resume-2026-12-25`; merge-коммит
`2fac582f4a396117e5c48cc0f217fe62ec74eadc` = production-база 2.58.392,
`release/2.58.392-p0`).
Предыдущий кандидат resume-прохода: `e88bfd47a83020b5b0ea3e4cf736af210c15d995`
(сохранён в истории; его evidence остаётся в `evidence/resume-2026-12-25/`).
Предыдущая production-база: 2.58.389 `ab2b59349`; затем 2.58.390
(`69676d2b2`, уже в истории ветки) и 2.58.392 (`2fac582f4`).

Кандидат не выкатывался; деплой/push production-веток не выполнялся;
независимое ревью этим Builder-сеансом не проводилось, самоодобрение не
выдавалось.

## Что изменено в этом resume-проходе (поверх сохранённого worktree)

1. **MAC-S2-AX-05 — production activity provider (завершение незакоммиченной
   корректировки).**
   - `bot.py`: в `on_startup` регистрируется провайдер активности поверх уже
     инициализированного `DatabaseService`; ошибка регистрации — fail-open
     WARNING.
   - `services/mca_events.py`: `capability_last_activity(db, chat_id,
     capability, key)` читает durable `mca_events` строго по `chat_id` и
     реальным `component` capability (`SELECT MAX(ts) ... WHERE chat_id = ?
     AND component IN (...)`); `chat_id=None`/нет соединения/нет компонентов/
     нет строк → честный `None`; `make_activity_provider(db)` — адаптер.
   - `services/module_registry.py`: `ModuleSpec.activity_components` и
     `activity_components_for(capability, key)` (поиск по id, gate_feature,
     master_param и scope_capability; отдельный gate-маппинг `lore_auto →
     lore.compile`); пустой результат — «источник не поддержан», не
     выдуманный `False`/0.
   - `tests/test_mod_acl_ux_m2_capability_state.py`: production-path тест
     «реальный эмиттер → flush → SQLite → провайдер → resolver»: свой чат
     подтверждает observed, чужой чат/глобальное событие без `chat_id` не
     подтверждают, unsupported capability и nostalgia дают `None`.
   - Пояснение и таблица реальных chat-scoped компонентов:
     `evidence/resume-2027-01-02/m2-activity-provider.md`.
2. **Интеграция с актуальной production-базой 2.58.392.**
   - `git merge 2fac582f4` в ветку без потери прежних коммитов и изменений;
     merge прошёл без текстовых конфликтов; P0-изменения 2.58.392
     (`web/app.js`, `web/api/*`, `services/*`) и resume-изменения MOD-ACL
     сохранены совместно (см. diff относительно `2fac582f4`).
3. **Карта требований (`plans/features/mod-acl-ux-01/requirements-map.json`)
   — снятие overclaim по замечанию Reviewer.**
   - Все 24 строки, ранее переведённые `PENDING→VERIFIED`, возвращены в
     `REVIEW`: Builder не подменяет независимое ревью и не объявляет
     `VERIFIED` без независимого approval. Evidence привязано к кандидату
     `85ced0a31` (repo-relative пути, `artifact_sha256`).
   - 15 из 16 `live_required=true` строк (MAC-S2-81, MAC-S4-161, MAC-S6-345,
     MAC-S10-11, MAC-S10-12, MAC-AC-02, MAC-AC-06, MAC-AC-15, MAC-S15-10,
     MAC-S15-1-01, MAC-S2-TT-2, MAC-S2-TT-3, MAC-S2-TT-6, MAC-S2-AX-05,
     MAC-S4-RPT-01) честно разделены: `live_required=false`, в
     `expected_evidence` — обязательные симуляционные/rendered доказательства
     (реальные обработчики/резолверы/UI-файлы, Law 15), отдельные поля
     `live_disposition_2027_01_02` и `optional_live_observation_2027_01_02`
     описывают необязательное post-deploy наблюдение. Типы доказательств не
     подменялись: используются только `test`/`ui`/`static` по факту.
   - `MAC-S4-157` сохраняет `live_required=true`: источник прямо требует
     воспроизведения отказа «на действующей версии» с тем же Telegram ID;
     production не затрагивался, поэтому live-пункт остаётся невыполненным
     (строка REVIEW, gate честно указывает нехватку live-доказательства).
   - `MAC-DEF-02` остаётся `REVIEW`: шаги (1)–(3) выполнены на кандидате
     (решение о строгой видимости секретов зафиксировано,
     `can_edit_param` role_type-aware, durable-тест), но шаг (4) — релиз
     byte-identical файлов + фиксация/повторный инвентарь ролей на выкате —
     не выполнен; в строку добавлены `open_decision_answer_2027_01_02` и
     `closing_condition_status_2027_01_02`.
   - `expected_evidence` переписан только там, где ранее требовал live, но
     фактическая обязательная проверка — симуляция/rendered; для
     `MAC-S4-157` ожидание live сохранено.
   - Добавлены `candidate_binding_2027_01_02` и `counts_2027_01_02`;
     `candidate_commit` = `85ced0a31`, `deployed_commit`/`deployed_version` =
     2.58.392 `2fac582f4`. Исторические записи `counts_2026_12_25` не
     переписывались.

## Проверки кандидата `85ced0a31`

| Что | Команда/инструмент | Результат | Артефакт |
|---|---|---|---|
| M1 ACL/роли/статусы | pytest 15 файлов/групп | `552 passed, 2 warnings in 50.62s` (exit 0) | `resume-2027-01-02/test-output/pytest-m1.txt` |
| M2 resolver/capability/inflight | pytest 8 файлов (включая production activity provider) | `122 passed, 1 warning in 6.38s` (exit 0) | `resume-2027-01-02/test-output/pytest-m2.txt` |
| M6/M5/M4 registry/catalog/checkpoint | pytest 8 файлов | `89 passed, 5 skipped, 2 warnings in 13.00s` (exit 0) | `resume-2027-01-02/test-output/pytest-m6-m5-m4.txt` |
| JS MOD-ACL (включая D11 403-кэш) | `node --check web/app.js` + `tests/js/mod_acl_ux*.js` | все OK (exit 0) | `resume-2027-01-02/test-output/node-mod-acl.txt` |
| «Статус» rendered UI | `tools/ui_mod_acl_m4b2_status_e2e.py` | `ok=true`, 93 проверки, 0 failures | `resume-2027-01-02/ui/status-report.json` |
| Каталог rendered UI | `tools/ui_mod_acl_m4_catalog_e2e.py` | целевые D6/D9/S2-81/emergency проходят; baseline 55 старых design/copy-ожиданий (как до resume) | `resume-2027-01-02/ui/catalog/m4a-e2e-report.json` |

5 skipped в M6-группе — Playwright-браузерные тесты
`test_mod_acl_ux_m5c_corrective_e2e.py` без browser-фикстуры в этом
окружении; rendered-поведение отдельно покрыто статус/каталог прогонами.

Команды (повторяют прогон на кандидате):

```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_webapp_request_status_log.py \
  tests/test_mod_acl_ux_01_m1_acl_false_403.py \
  tests/test_mod_acl_ux_01_m1_predicate.py \
  tests/test_acl_global_admin_role_permission_gate.py \
  tests/test_mod_acl_ux_m4c_acl_hardening.py \
  tests/test_webapp_access_effective.py \
  tests/test_webapp_access_write_safety.py \
  tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py \
  tests/test_webapp_access_matrix_read.py \
  tests/test_dm_access.py \
  tests/test_pipeline_analytics_asap4.py \
  tests/test_webapp_oversight_api.py \
  tests/test_webapp_analytics_api.py \
  tests/test_webapp_deps.py::TestInitDataValidation \
  tests/test_webapp_deps.py::TestGroupOriginLaunchContext

ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_mod_acl_ux_m2_capability_state.py \
  tests/test_mod_acl_ux_m2_resolver.py \
  tests/test_mod_acl_ux_m2_runtime_edges.py \
  tests/test_mod_acl_ux_m2_consumers.py \
  tests/test_mod_acl_ux_m2_tristate_write.py \
  tests/test_mod_acl_ux_m2_inflight.py \
  tests/test_mod_acl_ux_01_m21_gates.py \
  tests/test_mod_acl_ux_01_m21_adapters.py

ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_mod_acl_ux_m5b_shared_review.py \
  tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py \
  tests/test_mod_acl_ux_m5c_corrective_e2e.py \
  tests/test_asap8_v6_p1_d11_registry.py \
  tests/test_asap8_f5_module_truth.py \
  tests/test_mod_acl_ux_01_m3_module_routes.py \
  tests/test_mod_acl_ux_01_m4_catalog.py \
  tests/test_mod_acl_ux_01_m4_module_params.py
```

Rendered UI запускались с локальными env-путями к отчётам/скриншотам в
`resume-2027-01-02/ui/...`; `/api/*` — синтетические Playwright-стабы,
production backend не использовался.

## Известные baseline-сбои (не скрыты)

- `tests/test_webapp_deps.py::TestFrontNoContext::test_retry_binds_self_and_config`
  падает на базе и на родительских коммитах resume-прохода
  (`retryInitData` не вызывает `self.loadConfig()`, старый тест ожидает).
  Лог: `resume-2026-12-25/test-output/pytest-baseline-failure.txt`; в M1
  прогон включены только относящиеся к ACL классы.
- `tests/js/round1025_f6_analytics_memory_test.js` и
  `tests/js/round1024_nodeflow_test.js` падают на базе (устаревшие ожидания
  `memoryContext.limit` и отсутствия `https://` в `index.html`);
  лог: `resume-2026-12-25/test-output/js-baseline-failures.txt`.
- Полный `tools/ui_mod_acl_m4_catalog_e2e.py` даёт 55 failures старых
  design/copy-ожиданий инструмента (высота карточек 132–164 px, 4 колонки на
  1440, пороги R1/R2/D2, дубль «Время» в R3, D1 320 overflow, W2a
  freshness/footer, W2b envelopes/B3, ready=false без причины). Целевые
  проверки D6/D9/S2-81/emergency проходят; полный список сохранён в
  `ui/catalog/m4a-e2e-report.json` без сокрытия.

## Gate-состояние (без подмены)

- `--stage plan`:
  `stage=plan inventory=279 manual=102 scoped=0 errors=0` (rc 0).
- `--stage review --slice M1 --candidate 85ced0a31`:
  `errors=25` — среди них 9 строк текущего прохода ждут независимого
  Reviewer approval (включая MAC-S4-157 с дополнительным честным
  `live requirement lacks evidence for stage review`), остальные — старые
  строки без нового candidate binding и существующие PENDING/READY_FOR_LIVE
  (MAC-S4-171, MAC-S4-173, MAC-M1-01).
- `--stage review --slice M2 --candidate 85ced0a31`:
  `errors=49` — 8 строк текущего прохода ждут независимого approval;
  остальные — старые строки без нового binding. Ни одной spurious
  `live requirement` ошибки по переклассифицированным строкам нет.
- `--stage review --slice M4B` — `errors=41` (2 строки текущего прохода ждут
  независимого approval + старые без нового binding).
- `--stage review --slice M6` — `errors=28` (3 строки текущего прохода ждут
  независимого approval + старые PENDING/без нового binding).
- Эти ошибки — честное отсутствие независимого одобрения и старых
  привязок, а не подмена статусов; полный review/deploy gate по всем 288
  строкам без независимого ревью и деплоя не проходит и не объявляется
  пройденным.

## Что остаётся не VERIFIED (честно)

- Все 24 строки этого прохода — `REVIEW` до независимого ревью Reviewer
  (не VERIFIED и не самоодобрение). Из них `MAC-S4-157` имеет
  невыполненный обязательный production-live пункт; `MAC-DEF-02` ждёт
  шаг (4) — релиз byte-identical файлов и фиксацию/инвентарь на выкате.
- `MAC-S4-171` — READY_FOR_LIVE; `MAC-S4-173`, `MAC-M1-01` — PENDING
  (политика SELF-DIAG-01 отсутствует/не закрыта).
- M2.1 `MAC-S10-01`, `MAC-AC-04`, `MAC-S15-12`, `MAC-S2-TT-5`,
  `MAC-S2-SHARED-01` — READY_FOR_LIVE (postrelease wait).
- M3/M4A/M4B/M5A/M5B/M5C review/ready/PENDING строки — без независимой
  приёмки/production-наблюдения (перечень прежний, не переоценивался).
- M5L-OBS `MAC-LSN-07..11` — PENDING (postdeploy-only).
- M6/M4/M9/M13/M17 строки независимой приёмки/деплоя — PENDING/без
  нового binding (не переоценивались).

## Ограничения

- M1/M2/M6/M5/M4 тесты — изолированная симуляция на реальных FastAPI
  handlers, guard'ах, резолверах, SQLite/JSON-профилях и стабах кэша/PG;
  Telegram initData синтетические, production не затрагивался.
- Rendered UI — реальные `web/index.html`, `web/app.js`, `web/static/app.css`
  кандидата, локально поданные через HTTP и отрисованные Chromium/Playwright;
  `/api/*` — синтетические стабы. Это не живая TMA-сессия и не production
  backend-запрос.
- Production-наблюдения и живые Telegram/LLM-проверки не выполнялись;
  `MAC-S4-157` (живое воспроизведение с тем же Telegram ID) остаётся
  обязательным непроверенным пунктом. Симуляция не выдаётся за live.
- Независимое ревью кандидата не проводилось этим Builder-сеансом;
  самоодобрение не выдавалось. Деплой и изменение production/release-веток
  не выполнялись.
