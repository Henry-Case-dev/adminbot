# Reviewer R1 — S6 U3 (aggregate API, панель, заводской флаг), FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок не вносил.
- Кандидат: product `f6cd011e0ef73fdce9633185f7b2889c2bf7e3fe`; ветка `feat/fct-s6-u3-aggregate-api-2026-11-28`;
  tip `6acbfe007522a49390ac883e686019e0844072cc` (после product — только evidence).
- База: `3a78484b9` (2.58.271); ancestor true. Worktree чистый до/после; мутация восстановлена.
- Evidence: `.../fct-s6-u3-2026-11-28/implementation.md`
  sha256 `02246f77133effe57649ef2e6d09aa6241d2b0278d7536da8c5f1d849927439d` (подтверждён),
  коммит `1c8b4bf5b` — подтверждён.

## VERDICT: NEEDS_FIXES

Блокирующий дефект: осознанный re-pin `routes.py` обновлён в двух местах, но **не обновлён
существующий guard** `tests/test_mca23_planned_vs_actual.py::TestResponseEndpoints::
test_routes_pin_untouched` (он всё ещё пинит `b8f63355…`). На базе тест зелёный, на кандидате —
**падает**, т.е. кандидат оставляет набор красным, а evidence утверждает «пин-тесты зелёные».
Всё остальное в юните проверено и корректно.

## Найденное

### RV-S6U3-01 — IN_SCOPE, blocking: устаревший пин-тест падает
- **Где:** `tests/test_mca23_planned_vs_actual.py:112` — константа ожидания
  `b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a`.
- **Факт:** фактический sha256 `web/api/routes.py` после кандидата =
  `5c20750a0a273651600a2baf1fe0a74a842585742af1e1a846cf1f8ecff79bdf`; новый тест и канон
  `test_round1025_f8_registry.py` обновлены, а этот guard — нет.
- **Repro:** `pytest tests/test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched`
  → **failed** на кандидате; тот же тест на базе `3a78484b9` → **passed**.
- **Ожидаемо:** оба guard'а согласованы с новым пином (либо дублирующий guard удалён — канон пина
  уже `test_round1025_f8_registry.py`), набор зелёный.
- **Фактически:** кандидат-индуцированное падение pre-existing теста + неверное утверждение в
  evidence. Исправление тривиально: обновить константу до `5c20750a…` (или убрать дубль), перегнать
  оба пин-теста.

## Проверено (по пунктам контракта)

1. **Diff `routes.py` — только endpoint.** Один hunk (+28, удалений 0):
   `@api_router.get("/factcheck/temporal/aggregate")` с `since/until/limit` и RBAC. Других
   изменений путей/тела нет. Пин: фактический sha `5c20750a0a273651600a2baf1fe0a74a842585742af1e1a846cf1f8ecff79bdf`
   совпадает с `ROUTES_SHA256_F11` и `startswith("5c20750a")`; `tests/test_fc_trust_s6_aggregate_api.py::test_routes_pin_updated_and_green`
   зелёный; `test_round1025_f8_registry.py` зелёный. `factcheck_prompts.py` sha
   `4cd1e893d8c5fed8566ed242af1b1c54d90da91d71bd6dd7b782f1415dde1bb4` — не изменён.
2. **RBAC/секреты.** `test_requires_auth_and_global_admin`: без initData → **401**, не-admin → **403**
   с `detail`; `test_no_secrets_or_private_text_in_body` подкладывает `SECRET-CLAIM-TEXT` и проверяет
   отсутствие `api_key/token/secret/password/http(s)://` в ответе; `entity_collision_share`/
   `media_partial_share` = `null` в успешном ответе.
3. **Валидация и read-only.** `limit` ge=1 le=100, `since/until` ge=0; `since>until` → **422**
   (и `limit=0/101`, `since=-1`); эндпоинт вызывает только `summarize_factcheck_aggregates`
   (только SELECT: runs/evidence/events), записи нет; тест использует read-only fake-БД.
4. **Флаг.** `config/settings.py`: `FACTCHECK_PIPELINE_V2_ENABLED = _env_bool(..., True)` — заводской
   ON; `pipeline_v2_enabled()` по-прежнему `hot.get("flags.factcheck_pipeline_v2", default)`, т.е.
   приоритет hot/PG → env → factory; `test_hot_override_preserved` подтверждает, что сохранённый
   `False` не перезаписывается (hot False → False, при снятии override → True). `test_factory_default_v2_is_enabled`
   проверяет AST заводского значения.
5. **Публичный код.** Рендер/промпты не тронуты; UI — аддитивный блок в существующей вкладке
   (только global admin: `if (!this.isGlobalAdmin) return;`), без новых страниц/маршрутов, кроме
   одного API; `f8_baseline.json` обновлён на +1 путь (routes-инвентарь).

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_fc_trust_s6_aggregate_api.py` | **9 passed** |
| 2 | `test_fc_trust_s6_aggregates.py` + `test_round1025_f8_registry.py` + `test_mca23_planned_vs_actual.py` + `test_factcheck_p0_fc.py` + `test_factcheck_planner_cfg06.py` | **115 passed, 1 failed** — ровно `test_routes_pin_untouched` (RV-S6U3-01) |
| 3 | RED: база `3a78484b9` + новый API-тест | **7 failed, 2 passed** — совпадает с Builder |
| 4 | На базе `test_routes_pin_untouched` | **1 passed** (падение вносит кандидат) |
| 5 | Негативный контроль: отключена RBAC-ветка (`if False and not ctx.is_global_admin`) | **2 failed** (`test_requires_auth_and_global_admin` + пин), 7 passed; файл восстановлен |

## Findings

### B-1 — BACKLOG_ONLY: живой визуальный прогон панели не выполнялся
Mini App требует Telegram `initData` и запущенного web-сервера с валидной сессией; в этом проходе
доступного harness не было. UI проверен статически: маркеры в `app.js`/`index.html`, `node --check`
синтаксиса JS (тест `test_app_js_syntax_valid`, skip при отсутствии node), отсутствие новых страниц и
изменения существующей разметки кроме аддитивной строки. Это ограничение доказательства, а не
отдельный дефект; перед приёмкой панели остаётся визуальный прогон в реальном Mini App.

### B-2 — BACKLOG_ONLY: расхождение scoping/факт по FCT-905
Scoping предполагал REVIEW для 905 после U3, но в кандидате нет storage-уровневого теста
«ключи/сырой чат не попадают в run/evidence»; честный статус — PENDING (см. ниже). При следующем
касании добавить тест и поднять до REVIEW.

## Статусы строк

- **FCT-901 = REVIEW** — согласен: агрегаты/API готовы, приёмка на реальных прогонах и панель.
- **FCT-902 = REVIEW** — согласен: сшивка закрыта ранее, acceptance/live.
- **FCT-903 = REVIEW** — согласен: счётчики считаются и отдаются API/UI, остаётся живая проверка.
- **FCT-904 = REVIEW** — согласен: приватность/global-admin подтверждены тестами, live-разборка.
- **FCT-316 = REVIEW** — согласен: заводское ON реализовано, сохранённые значения не перезаписываются;
  остаётся подтверждение effective-state на проде.
- **FCT-905 = PENDING** — согласен: нет storage-теста «ключи/сырой чат не попадают в run/evidence»;
  текущий тест доказывает только отсутствие секретов в HTTP-ответе.

## Ограничения доказательств

- Прод effective-флаги и живой Mini App не проверялись (S0/release и визуальная приёмка).
- Широкие наборы Builder'а (378/876) не перепрогонялись; проверены связанные файлы, RED, пин-тесты,
  мутация.
- Временный base-worktree создан штатно и удалён без `--force`; worktree кандидата чистый.

## Итог

`NEEDS_FIXES`: обновить устаревший пин в `tests/test_mca23_planned_vs_actual.py` (или убрать дубль
guard'а), перегнать пин-тесты и исправить утверждение evidence о «зелёных пин-тестах». После этого
кандидат соответствует APPROVED-уровню; остальное (API/RBAC/валидация/флаг/UI-разметка) проверено.