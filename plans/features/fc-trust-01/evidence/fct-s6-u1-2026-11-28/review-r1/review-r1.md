# Reviewer R1 — S6 U1 (сшивка прогонов, схема v49→v50), FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок не вносил.
- Кандидат: product `fa3cb0391f53728d1b64961b34d49cf8eee9174e`; ветка `feat/fct-s6-u1-run-link-2026-11-28`;
  tip `589269b04d4b6f87620bf89110f7ac34ac000f7f` (после product — только evidence).
- База: `e46aa0696` (2.58.268); ancestor true. Worktree чистый до/после; мутация восстановлена.
- Решения: `fct-s5-s6-scoping-2026-11-28/decisions.md` (D-S6-1, D-S6-3).
- Evidence: `.../fct-s6-u1-2026-11-28/implementation.md`
  sha256 `eb6580ece163d84eb252432653431ed633571789e4d084803faa988515e0e66b` (подтверждён),
  коммит `4acfa6bd2` — подтверждён.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

Миграция безопасна и обратима: только аддитивные nullable-колонки + индекс, без UPDATE/DELETE/backfill;
идемпотентна; откат SQL исполнен тестом, старые SELECT/INSERT продолжают работать. Блокирующих
findings нет.

## Миграция v49→v50 — безопасность и откат

**Что делает** (`services/database.py`, `_migrate_factcheck_run_link_v50`):
- `mca_factcheck_runs.correlation_id TEXT` + `CREATE INDEX IF NOT EXISTS
  idx_mca_factcheck_runs_correlation`;
- `mca_factcheck_evidence.evidence_id TEXT`, `opened INTEGER`, `strength TEXT`;
- `relation` не создаётся (существует с v33, теперь заполняется);
- `PRAGMA user_version = 50` после commit; `schema_migrations` пишется runner'ом.

**Почему безопасна**
- Нет `UPDATE`/`DELETE`/backfill: существующие строки не переписываются (тест: старый run/evidence
  сохранены byte-в-байт, новые колонки NULL).
- Идемпотентность: guard по `PRAGMA table_info` + `IF NOT EXISTS`; повторный `initialize()` —
  no-op, одна запись `version=50` в книге.
- Частичный сбой: каждая колонка проверяется отдельно; версия не поднимается до успешного commit,
  повторный запуск дозаполнит недостающее.
- Cold revert кода: старый INSERT/SELECT (2.58.268) не знает новых колонок и работает с ними как
  с nullable.
- Перед применением срабатывает СУЩЕСТВУЮЩИЙ migration backup-guard (`VACUUM INTO` + read-back,
  ADR-1027-1 D2) — на проде это полная копия БД, учитывать место/время (проектное правило диска).

**Откат (документирован, исполнен тестом)**
```
DROP INDEX IF EXISTS idx_mca_factcheck_runs_correlation;
ALTER TABLE mca_factcheck_runs DROP COLUMN correlation_id;
ALTER TABLE mca_factcheck_evidence DROP COLUMN evidence_id;
ALTER TABLE mca_factcheck_evidence DROP COLUMN opened;
ALTER TABLE mca_factcheck_evidence DROP COLUMN strength;
PRAGMA user_version = 49;
```
После отката старый `SELECT claim_text, factual_verdict ...` и `url, relation` возвращают исходные
данные; столбцов v50 нет. SQLite поддерживает `DROP COLUMN` (проверено исполнением).

**PG.** `database.py` — SQLite-only runner (`PRAGMA user_version`); в репозитории нет PG-схемы/бэкенда
для `mca_factcheck_runs`/`mca_factcheck_evidence` (grep по `mca_factcheck_runs` — только
`database.py`, `mca_process_registry.py`, `module_registry.py`). Формулировка «PG — no-op» соответствует
существующему прецеденту; если PG-бэкенд появится, v50 придётся зеркалировать.

## Проверено

1. **Correlation.** Envelope: `record_temporal_run(..., correlation_id=run_id)`, где `run_id` —
   `pipeline_run_id` (передаётся в `_run_envelope_branch`); тот же id у событий и
   `mca_bot_outputs.correlation_id` (существующая запись ledger'а). Legacy: `record_legacy_run`
   пишет честный run с `pipeline_version='legacy_single'` и тем же correlation. Manual/tool:
   `record_temporal_run` без pipeline id само-сшивается на собственный `run_id` (тест).
   Temporal-shell handler вызывает `record_temporal_run` до отправки, поэтому `deliver`-append находит run.
2. **Evidence provenance.** `_evidence_delivery` добавляет `relation` из фактической роли
   `ClaimCoverage.evidence`; `record_factcheck_evidence` пишет `evidence_id/relation/source_kind/
   opened/strength` (opened NULL-safe: 1/0/NULL). В `<evidence>` промпта новые поля не попадают
   (формат фиксированный: id/published/source/opened/strength) — публичный текст не менялся.
3. **deliver.** `record_delivery_stage` вызывается строго внутри `if delivered_first_id is not None`
   после `deliver_factcheck` и после ledger-записи; UPDATE только `stage_trace`+`updated_at`,
   append-only строка `{"stage":"deliver","outcome":"success"}`. R17-safe (стадия/исход).
4. **Нет регрессий.** Публичный рендер не тронут (`factcheck_renderer.py`/prompts нет в diff);
   новых таблиц/метрик/флагов/LLM-стадий нет; `record_factcheck_run` — 40 колонок/40 `?` (совпадает),
   `record_factcheck_evidence` — 15/15; DDL только аддитивный; карты/`progress_scope`/`workflow_state`
   в diff отсутствуют.

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_fc_trust_s6_run_link.py` + `test_t5150_startup_migrations_round1046.py` | **14 passed** (21.77 s) |
| 2 | `test_fc_trust_s5_writer.py` + `test_fc_trust_verdict.py` + `test_factcheck_p0_fc.py` | **69 passed** (12.10 s) |
| 3 | RED: база `e46aa0696` + новый тест | **7 failed** (миграция ×3, run-link ×4) — совпадает с Builder |
| 4 | Негативный контроль: index-DDL пропущен в миграции | **1 failed** (`test_v49_to_v50_adds_columns_and_keeps_rows`, нет индекса), 6 deselected; файл восстановлен |
| 5 | Миграционные тесты | реальный `DatabaseService.initialize()` на v49-схеме с двумя старыми строками: version 49→50, колонки+индекс, строки целы; повтор — no-op; откат-SQL — форма v49 и старые SELECT |

## Findings

### B-1 — BACKLOG_ONLY: append стадии выбирает «последний» run по correlation
`append_factcheck_run_stage` ищет `ORDER BY created_at DESC, run_id DESC LIMIT 1`. Если один и тот же
`pipeline_run_id` породит несколько run-строк (повтор/ручной перезапуск с тем же id), `deliver`
припишется к последней. На штатном пути correlation уникален (cooldown/already_delivered), риск низкий;
при S6-U2 добавить выбор по точному `run_id`, если появятся переиспользования.

### B-2 — BACKLOG_ONLY: DDL-шаг не в одной транзакции
SQLite DDL делает implicit commit; при сбое между колонками версия не поднимается, повтор
дозаполняет (guard'ы), т.е. безопасно, но промежуточное состояние возможно. Для аудита достаточно
текущего guard-подхода; менять на единый batch нет необходимости.

## Статусы строк

- **FCT-901 = REVIEW** — согласен: durable run/evidence пишутся и сшиты, но агрегаты панели — S6-U2.
- **FCT-902 = REVIEW** — согласен: звено «run ↔ события ↔ отправка» закрыто (correlation + deliver),
  остаётся приёмка/живой прогон.
- **FCT-903 = PENDING** — согласен: счётчиков (`snippet_only`, `date_unknown`, …) в этом юните нет,
  они в S6-U2 (D-S6-2), новых метрик не вводили.
- **FCT-904 = REVIEW** — согласен: legacy-run теперь пишется durable; полный перечень запрещённого в
  публичном тексте остаётся проверкой/приёмкой, не блокером.

## Ограничения доказательств

- Реальная прод-миграция не выполнялась (не задеплоено); проверено на копии v49-схемы тем же
  `DatabaseService.initialize()`. Backup-guard на прод-объёме — операционный шаг релиза.
- Заявленные Builder'ом 5 pre-existing failures отдельно не перепроверял (вне изменённых файлов).
- PG-бэкенда для этих таблиц в репозитории нет; «PG no-op» проверен отсутствием кода, не запуском PG.
- Временный base-worktree создан штатно и удалён без `--force`; worktree кандидата чистый.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`. Миграция: безопасна (аддитивно, идемпотентно, без переписывания
данных), откат — задокументированный SQL (DROP INDEX/COLUMN + user_version=49), исполнен тестом;
cold revert кода совместим. B-1/B-2 — backlog. Статусы: 901/902/904 REVIEW, 903 PENDING.