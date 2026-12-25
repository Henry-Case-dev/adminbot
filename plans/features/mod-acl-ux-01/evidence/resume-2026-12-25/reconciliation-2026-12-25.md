# MOD-ACL-UX-01 reconciliation — 2026-12-25

Кандидат (product/test): `e88bfd47a83020b5b0ea3e4cf736af210c15d995`
(ветка `mod-acl-ux-01-resume-2026-25`).
База продукта / production: `ab2b593493f696f68d4428effcf4dc09876a016c`
(2.58.389; подтверждено `evidence/release-2.58.389-vmq/DEPLOY_FINAL.md`).
Кандидат не выкатывался; evidence-коммит после кандидата является
metadata-descendant и не меняет product bytes.

## Что изменено в resume-проходе

- `web/api/memory_agi.py`: удалена локальная копия проверки глобального
  админа; все эндпоинты идут через `web.api.deps.user_is_global_admin`
  (исправление false-403 для `role_type=global_admin` без legacy-имени
  `admin` и wildcard).
- `web/api/routes.py`: `_is_global_admin` (фильтр событий ленты логов)
  переведён на единый канон `user_is_global_admin` с сохранением
  fail-closed.
- `web/api/deps.py` и `services/access_preview.py`: MAC-DEF-02 —
  `role_type=global_admin` без wildcard может сохранять глобальный
  не-секретный параметр и активировать глобальный промпт (`chat_id=None`);
  `can_view_key_value` остаётся строгим; custom без `param.*`/`key.*` — 403;
  401/403/503 не смешиваются.
- `web/request_status.py`: одна R17-safe строка `[api-status]` на non-2xx
  под `/api/*`: request id, method, path, status, user, auth, role, scope,
  guard, reason; секреты/initData/query/cookies не логируются.
- `web/api/analytics.py`, `web/app.js`, `web/index.html`: ссылка на полную
  трассу вызова (`#/oversight?tab=models&correlation=...`) из «Последнего
  вызова»; при 403 `/api/config` очищается кэш каталога и скрываются карточки.
- `services/chat_params.py`: ось `observed` подтверждается реальным
  `last_activity_at` от провайдера, не выводится из `effective_runtime`.
- `services/module_registry.py` и тесты: поиск/группы каталога и регрессии
  M2/M6/M5C.
- Тесты: `tests/test_webapp_request_status_log.py`,
  `tests/test_mod_acl_ux_01_m1_acl_false_403.py`,
  `tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py`,
  `tests/test_mod_acl_ux_m2_capability_state.py`,
  `tests/js/mod_acl_ux_m4_review_fixes_test.js`,
  `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4_catalog_e2e.py`.

## Проверки кандидата

| Что | Команда/инструмент | Результат | Артефакт |
|---|---|---|---|
| M1 ACL/роли/статусы | pytest 15 файлов/групп | `552 passed, 2 warnings in 61.23s` | `test-output/pytest-m1.txt` |
| M2 resolver/capability/inflight | pytest 8 файлов | `121 passed, 1 warning in 8.47s` | `test-output/pytest-m2.txt` |
| M6/M5/M4 registry/catalog/checkpoint | pytest 8 файлов | `89 passed, 5 skipped, 2 warnings in 15.30s` | `test-output/pytest-m6-m5-m4.txt` |
| JS MOD-ACL (включая D11 403-кэш) | `node --check web/app.js` + `tests/js/mod_acl_ux*.js` | все OK | `test-output/node-mod-acl.txt` |
| «Статус» rendered UI | `tools/ui_mod_acl_m4b2_status_e2e.py` | `ok=true`, 93 проверки, 0 failures | `ui/status-report.json` |
| Каталог rendered UI | `tools/ui_mod_acl_m4_catalog_e2e.py` | целевые D6/D9/S2-81/emergency проходят; baseline 55 старых design/copy-ожиданий | `ui/catalog/m4a-e2e-report.json` |

5 skipped в M6-группе — Playwright-браузерные тесты
`test_mod_acl_ux_m5c_corrective_e2e.py` без browser-фикстуры в этом
окружении; rendered-поведение отдельно покрыто статус/каталог прогонами.

## Известные baseline-сбои (не скрыты)

- `tests/test_webapp_deps.py::TestFrontNoContext::test_retry_binds_self_and_config`
  падает уже на базе `ab2b59349` и на родительских коммитах resume-прохода:
  `retryInitData` не вызывает `self.loadConfig()`, хотя старый тест этого
  ожидает. Лог: `test-output/pytest-baseline-failure.txt`. В M1-прогон включены
  только относящиеся к ACL классы `TestInitDataValidation` и
  `TestGroupOriginLaunchContext`.
- `tests/js/round1025_f6_analytics_memory_test.js` и
  `tests/js/round1024_nodeflow_test.js` падают на базе (устаревшие
  ожидания `memoryContext.limit` и отсутствия `https://` в `index.html`);
  лог: `test-output/js-baseline-failures.txt`.
- Полный `tools/ui_mod_acl_m4_catalog_e2e.py` даёт 55 failures старых
  ожиданий (высота карточек 132–164 px, 4 колонки на 1440, пороги R1/R2/D2,
  дубль «Время» в R3, D1 320 overflow, W2a freshness/footer, W2b envelopes/B3,
  ready=false без причины). Это baseline самого инструмента, не регрессии
  кандидата; целевые проверки D6/D9/S2-81/emergency проходят.
  Устаревший прогон W2c (17 stale failures) в evidence не включён.

## Симуляция и реальные проверки

- M1/M2/M6/M5/M4 тесты — изолированная симуляция на реальных FastAPI
  handlers, guard'ах, резолверах, SQLite/JSON-профилях и стабах кэша/PG;
  Telegram initData синтетические, production не затрагивался.
- Rendered UI — реальные `web/index.html`, `web/app.js`, `web/static/app.css`
  кандидата, локально поданные через HTTP и отрисованные Chromium/Playwright;
  `/api/*` — синтетические стабы. Это не живая TMA-сессия и не production
  backend-запрос; `limitations` в отчётах фиксируют это явно.
- Production-наблюдения и живые Telegram/LLM-проверки не выполнялись.
  По owner directive 2026-12-24 реалистичная симуляция с реальным
  прикладным кодом является достаточным основанием для функциональной
  приёмки; в отчётах симуляция не выдаётся за live.
- `MAC-S2-TT-3`: в контракте резолвера фактическое значение `source` —
  `"chat"` (origin chat override), а не строка `"chat_override"`;
  acceptance-формулировка «с источником chat_override» трактуется как это
  значение, контракт не переименовывался.
- `MAC-S2-81` / `MAC-S15-1-01`: фактическая строка D5 —
  «Включено · измерение не подтверждено»; она не показывает «Работает» и
  честно сообщает неподтверждённость измерения. Формулировка принята в
  дизайне D5 и проверяется JS/rendered тестами.

## Строки, переведённые в VERIFIED (кандидат `e88bfd47a`)

- M1: `MAC-DEF-02`, `MAC-S4-157`, `MAC-S4-161`, `MAC-AC-06`, `MAC-S10-11`,
  `MAC-S10-12`, `MAC-S15-10`, `MAC-S4-RPT-01`.
- M2: `MAC-S2-81`, `MAC-S10-20`, `MAC-AC-02`, `MAC-S15-1-01`,
  `MAC-S2-TT-2`, `MAC-S2-TT-3`, `MAC-S2-TT-6`, `MAC-S2-AX-05`,
  `MAC-M2-01`.
- M6/M4A: `MAC-S0-09`, `MAC-AMD-02`, `MAC-S2-109`, `MAC-S2-90`,
  `MAC-S17-726`.
- M4B: `MAC-S6-345`, `MAC-AC-15`.

Все записи evidence привязаны к `e88bfd47a83020b5b0ea3e4cf736af210c15d995`
через `candidate_commit`, repo-relative `artifact_path` и `artifact_sha256`.

## Что остаётся не VERIFIED (честно)

- `MAC-S4-171` — READY_FOR_LIVE: backend и 503 rendered есть, но UI-ветки
  401/403/404 не сняты все на реальном экране.
- `MAC-S4-173` — PENDING: политика SELF-DIAG-01 отсутствует в продукте.
- M2.1 `MAC-S10-01`, `MAC-AC-04`, `MAC-S15-12`, `MAC-S2-TT-5`,
  `MAC-S2-SHARED-01` — READY_FOR_LIVE (postrelease wait), production-события
  не наблюдались.
- M3 design/review строки (`MAC-S0-04`, `MAC-S0-07`, `MAC-S2-89`,
  `MAC-S5-276..280`, `MAC-AC-01`, `MAC-AC-05`, `MAC-S3-CAT-01`,
  `MAC-S3-TYPES-01`, `MAC-S3-SHARED-01`, `MAC-S9-ARCH-01/02`, `MAC-M3-01`,
  `MAC-MX-01`, `MAC-S13-ARCH-01`) — REVIEW, независимое решение
  Architect/Reviewer; `MAC-S5-281`, `MAC-AC-09` — PENDING.
- M4A/M4B/M5A/M5B/M5C review/ready rows (`MAC-S5-TAB-02/03/04/05/07`,
  `MAC-S15-14`, `MAC-EXP-08`, `MAC-S7-408`, `MAC-S7-451`, `MAC-S7-454`,
  `MAC-AC-17`, `MAC-S15-1-07`; `MAC-S2-84`, `MAC-AC-08`, `MAC-S6-307`,
  `MAC-S6-346`, `MAC-S15-03`, `MAC-S6-FEED-03`, `MAC-S6-SCN-01`) —
  REVIEW/READY_FOR_LIVE; независимая приёмка или production-наблюдение не
  выданы.
- M5L-OBS `MAC-LSN-07..11` — PENDING (postdeploy-only, production-события
  отсутствуют).
- M6: `MAC-S17-727` (цепочка source→consumer→production→test→visual с
  production-эффектом), `MAC-S17-730` (деплой/defaults/rollback),
  `MAC-M6-01`, `MAC-M4-01`, `MAC-M5-01`, `MAC-S9-REV-01`,
  `MAC-S9-SHOT-01/02`, `MAC-S13-REV-01`, `MAC-S9-BL-*`, `MAC-S10-18`,
  `MAC-AC-10/11/12/19`, `MAC-S17-727` — независимая приёмка/деплой/
  production-наблюдение не выполнены.
- Независимое ревью кандидата не проводилось этим Builder-сеансом;
  самоодобрение не выдавалось. Деплой/push не выполнялись.

## Gate policy mismatch (не обходился)

`requirements_gate.py` на стадии `review` для строк с `live_required=true`
и `live_when=preprod` требует proof type `live|ui|provider`. Для
backend-only симуляционных строк (`MAC-S4-157/161`, `MAC-AC-06`,
`MAC-S10-11/12`, `MAC-S15-10`, `MAC-S4-RPT-01`, `MAC-S2-TT-2/3/6`,
`MAC-S2-AX-05`, `MAC-S10-20`) предоставлен честный тип `test`; подменять
его на `live` или объявлять production-наблюдение запрещено. Строки с
rendered UI (`MAC-S2-81`, `MAC-S15-1-01`, `MAC-AC-02`, `MAC-S6-345`,
`MAC-AC-15`) имеют честный тип `ui` плюс `test` для backend-части.

Планировочный gate на обновлённой карте проходит:
`stage=plan inventory=279 manual=102 scoped=0 errors=0`.
Срезовый review-прогон на кандидате фиксирует фактическую картину:
`--stage review --slice M2` → `inventory=279 manual=102 scoped=49 errors=44`
(40 старых VERIFIED строк без evidence, перепривязанного к новому кандидату,
+ 4 backend `live`-строки TT-2/TT-3/TT-6/AX-05 с честным типом `test`);
`--stage review --slice M1` → `inventory=279 manual=102 scoped=24 errors=23`
(13 старых VERIFIED строк без нового binding, 7 backend `live`-строк с типом `test`,
`MAC-S4-171` READY_FOR_LIVE, `MAC-S4-173`/`MAC-M1-01` PENDING).
Старые строки не перепривязываются вслепую к новому кандидату.

Полный review/деплой gate по всем 288 строкам не проходит также из-за
отсутствующих исторических артефактов (116 уникальных путей, найдено 71 из
699 ссылок), устаревших candidate binding старых строк, отсутствия
независимых Reviewer approval для REVIEW/RFL строк, PENDING строк в других
срезах и отсутствия деплоя кандидата. Это не повод подменять статусы или
объявлять эпик DONE; планировочный gate (`--stage plan`) проверяется
отдельно.
