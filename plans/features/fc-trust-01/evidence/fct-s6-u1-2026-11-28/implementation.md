# FCT-S6 U1 — сшивка прогонов и звенья трассы (Builder, 28.11.2026)

Ветка: `feat/fct-s6-u1-run-link-2026-11-28`
База: выложенный **`e46aa0696769a5e2b3caa2c0074c7de209dbb597`** (2.58.268).
Продуктовый кандидат (до evidence-коммита):
**`fa3cb0391f53728d1b64961b34d49cf8eee9174e`**.

Вход: `plans/features/fc-trust-01/evidence/fct-s5-s6-scoping-2026-11-28/
scoping.md` sha256 `e49fbf01…` §S6/§4.2 + `decisions.md` **D-S6-1**
(schema-изменение допустимо, отдельный релиз) и **D-S6-3** (события — только
id/коды; тексты — в `mca_factcheck_runs` под global-admin).

Карта/`progress_scope.json`/`workflow_state.md` не редактировались; дельта — §7.

---

## 1. Схема и миграция (главное)

**Было: v49. Стало: v50.** Шаг `factcheck_run_link_v50`, `MigrationStep(50, …)`,
`PRAGMA user_version` 49→50, PG — no-op (числовой SQLite-ряд).

Аддитивно (без UPDATE/DELETE/backfill существующих строк):

```
mca_factcheck_runs
  + correlation_id TEXT                 -- = pipeline_run_id / mca_bot_outputs.correlation_id
  + INDEX idx_mca_factcheck_runs_correlation (correlation_id)
mca_factcheck_evidence
  + evidence_id TEXT                    -- ev-N текущего прогона
  + opened INTEGER                      -- страница реально открыта
  + strength TEXT                       -- direct/indirect
  (relation TEXT существует с v33 и теперь реально заполняется)
```

Существующие строки остаются как есть (новые колонки NULL); повторный запуск —
no-op (`PRAGMA table_info`-guard); старый код новые колонки не читает —
cold revert безопасен.

**Точный откат (обратимая миграция):**

```sql
DROP INDEX IF EXISTS idx_mca_factcheck_runs_correlation;
ALTER TABLE mca_factcheck_runs   DROP COLUMN correlation_id;
ALTER TABLE mca_factcheck_evidence DROP COLUMN evidence_id;
ALTER TABLE mca_factcheck_evidence DROP COLUMN opened;
ALTER TABLE mca_factcheck_evidence DROP COLUMN strength;
PRAGMA user_version = 49;
```

Тест `test_rollback_sql_restores_v49_shape` исполняет ровно этот SQL и
проверяет: колонок нет, старые строки и их значения целы, `user_version=49`,
старый `SELECT` работает. Данные при откате не теряются.

## 2. Что изменено по задачам

### 2.1 `correlation_id` — сшивка run ↔ события ↔ отправка (FCT-902)

* `DatabaseService.record_factcheck_run` пишет `correlation_id`.
* `tf.record_temporal_run(..., correlation_id=...)`: envelope-ветка передаёт
  `pipeline_run_id` (тот же id уходит в события и в
  `mca_bot_outputs.correlation_id`). Без явного id строка ссылается на свой
  `run_id` — manual-путь, чей ledger использует `run_id`, не теряет звено.
* `run_id` (`tfr-…`) остаётся PK/provenance; трасса больше не рвётся, потому
  что сшивка идёт по `correlation_id`, а не по сгенерированному внутри записи id.
* Тест `test_envelope_run_links_pipeline_and_ledger`: run.correlation_id =
  `corr-env`; тот же id есть в `mca_bot_outputs` после штатной записи ledger.

### 2.2 Legacy-ветка пишет run (FCT-904)

`_run_legacy_branch` (теперь с `db`/`correlation_id`) вызывает
`tf.record_legacy_run`: минимальная честная строка
(`pipeline_version='legacy_single'`, claim/verdict text, стадия `verdict`,
`correlation_id=pipeline_run_id`), без выдуманного envelope и без новых полей.
Тест: строка появилась, вердикт не потерян, deliver дописывается.

### 2.3 Evidence сохраняет провенанс (FCT-902/903)

`_evidence_delivery` заполняет `relation` из роли `ClaimEvidence` (колонка
v33 до этого оставалась NULL); `record_factcheck_evidence` пишет
`evidence_id`, `opened`, `strength`, `relation`. Публичный текст не менялся.
Тест: сохранённые `ev-1 / supports / opened=1 / direct`.

### 2.4 `deliver` в `stage_trace` (FCT-902)

`tf.record_delivery_stage` + `DatabaseService.append_factcheck_run_stage`
(append-only, R17-safe: только стадия/исход). Вызывается ТОЛЬКО после
подтверждённой отправки — в orchestrator (v2, обе ветки) и в ручном handler.
Тесты: до отправки `deliver` нет; после — последняя запись
`{"stage":"deliver","outcome":"success"}`; для legacy-строки тоже.

### 2.5 Совместимость

* Существующий тест миграций обновлён только по числу индексов
  (`idx_mca_factcheck%`: 3→4 — новый correlation-индекс).
* Новых таблиц/метрик/флагов/LLM-стадий нет; события не расширялись.
* `FactcheckPresentation`/публичный текст не менялись.

## 3. RED / GREEN

Новый `tests/test_fc_trust_s6_run_link.py` — **7 тестов**:

| Прогон | База `e46aa0696` | Кандидат `fa3cb0391` | raw |
|---|---|---|---|
| новый файл | **7 failed** | **7 passed** | `raw/red-base-e46aa0696.txt`, `raw/green-s6.txt` |
| обязательный набор (s6 + s5_writer + render + verdict + p0_fc + T-5150 + mca20-integration) | — | **146 passed** | `raw/green-mandated-set.txt` |
| широкий (все `*factcheck*` + `*mca20*` + `*migration*` + fc_trust/*) | 5 pre-existing failures (те же на базе) | **1165 passed / 5 failed** | `raw/green-broad.txt`, `raw/pre-existing-failures-base.txt` |
| миграция v50 (3 теста) | — | **3 passed** | `raw/migration-v50-run.txt` |

RED на базе — по делу: `KeyError: 'correlation_id'`, отсутствующие методы
`record_delivery_stage`/параметры legacy-ветки, `user_version` не поднимается.

**Pre-existing (не наши):** на базе `e46aa0696` уже падают те же 5 тестов:
`test_mca20_rework1_f1_f2::…evidence_injection…` (сетевой fetch выдержек) и 4
`test_memory_communities_migration` (жёстко ждут `user_version=48`, база уже
49). Лог базы приложен; кандидат их не меняет.

## 4. Ограничения

1. В рамках U1 сохраняются только перечисленные поля; расширенный набор
   scoping (`claims_summary`, `queries_count`, `providers`, `latency_ms`,
   `tokens`) не добавлялся — это отдельные данные стадий, не входящие в
   узкую задачу. FCT-902/903 остаются REVIEW.
2. `deliver` дописывается после отправки (append-only UPDATE только
   `stage_trace`/`updated_at`; вердикт/текст/evidence не меняются).
3. Прогон остаётся write-once по содержимому; повторный `run_id` — no-op.
4. Живой прод-прогон/панель не проверялись (S6-U2/U3).

## 5. Воспроизведение

```
# база (чистый worktree e46aa0696) + tests/test_fc_trust_s6_run_link.py:
python -m pytest tests/test_fc_trust_s6_run_link.py -q   # 7 failed
# кандидат:
python -m pytest tests/test_fc_trust_s6_run_link.py -q   # 7 passed
python -m pytest tests/test_fc_trust_s6_run_link.py \
  tests/test_fc_trust_s5_writer.py tests/test_fc_trust_render.py \
  tests/test_fc_trust_verdict.py tests/test_factcheck_p0_fc.py \
  tests/test_t5150_startup_migrations_round1046.py \
  tests/test_mca20_integration_round1045.py -q           # 146 passed
```

## 6. Дельта по строкам S6 (предложение; карту не правил)

| req_id | было → стало | evidence.ref | остаток |
|---|---|---|---|
| FCT-901 | PENDING → **REVIEW** | §1/§2/§3 | агрегаты — S6-U2 |
| FCT-902 | PENDING → **REVIEW** | §2.1/§2.3/§2.4 | расширенные стадийные поля (queries/providers/tokens) — вне U1 |
| FCT-903 | PENDING → **PENDING** | §2.3 (сохранение relation/opened/strength) | счётчики `snippet_only/date_unknown/...` — S6-U2/U3 |
| FCT-904 | PENDING → **REVIEW** | §2.2 | перечень запрещённого во всех публичных путях — S6-U3 |
| FCT-905 | PENDING | — | тесты «ключи/сырой чат не попадают» — S6-U3 |
| FCT-906 | PENDING | — | effective-настройки лимитов — S6-U3 |
| FCT-316 | PENDING | — | заводское ON + effective-запись — S6-U3 |
| FCT-317 | PENDING | — | тест независимости лимитов — S6-U3 |
| FCT-194 | PENDING | — | панель/агрегаты — после S6-U1/U2 |

## 7. Артефакты `raw/`

`red-base-e46aa0696.txt`, `green-s6.txt`, `green-mandated-set.txt`,
`green-broad.txt`, `migration-v50-run.txt`, `pre-existing-failures-base.txt`.
