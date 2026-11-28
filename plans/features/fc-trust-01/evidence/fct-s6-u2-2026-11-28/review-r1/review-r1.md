# Reviewer R1 — S6 U2 (сводные показатели прогонов), FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок не вносил.
- Кандидат: product `936bc31a76971e47e7f101bcddc1e7656d7c7270`; ветка `feat/fct-s6-u2-aggregates-2026-11-28`;
  tip `199405d290354045a999fbc7f973c43ddc9bb5e2` (после product — только evidence).
- База: `438ad790e` (2.58.270); ancestor true. Worktree чистый до/после; мутация восстановлена.
- Дельта: ровно 2 файла — `services/temporal_factcheck.py` (+236) и
  `tests/test_fc_trust_s6_aggregates.py` (+220). DDL/флагов/LLM нет.
- Evidence: `.../fct-s6-u2-2026-11-28/implementation.md`
  sha256 `36a112209b151034def9e85f47062a36331715e128b284e2fde0ddbab975f4c7` (подтверждён),
  коммит `3417c1692` — подтверждён.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

Блокирующих findings нет: агрегатор чистый и детерминированный, сводка — только SELECT, отсутствующие
сигналы честно `None` (не 0), деления на пустой знаменатель нет, публичный код/API не тронуты.

## Проверено

1. **Чистая функция.** `aggregate_factcheck_snapshots(runs, evidence_rows, event_rows, limit, truncated)`
   не делает I/O и не пишет: нормализует sqlite3.Row/dict, фильтрует evidence по run_id, считает
   доли. Детерминированность: порядок входа сохраняется, `limit` применяется к переданному порядку,
   `truncated` — честный флаг.
2. **Сводка `summarize_factcheck_aggregates`.** Только SELECT: runs по `created_at` (since/until) + `LIMIT
   limit+1` (truncated), evidence чанками по 400, события `factcheck_claims` по `pipeline_run_id`
   чанками; ошибка чтения событий не рвёт агрегат (сигнал = None). `limit` санитизирован 1..5000,
   `db=None` → честный пустой результат. Коммитов/DDL нет.
3. **Показатели.**
   - `execution_status` — из `entity_ids` событий по correlation_id (=pipeline_run_id), только при
     наличии сигнала; прогон без события при известном статусе честно `unknown`; нет сигнала → `None`.
   - `execution_cause` — распределение только непустых причин; нет → `None`.
   - `snippet_only_share` — `opened=0` / строки с известным `opened` (NULL старой схемы вне знаменателя).
   - `date_unknown_share` — `published_at IS NULL` / все evidence строки выбранных прогонов.
   - `verdict_mismatch_share` — доля прогонов с `stage: verdict` и `outcome: corrected` среди прогонов,
     где стадия verdict записана. Продюсер реально существует:
     `factcheck_service.py:4349-4352` (`validator_outcome = "corrected" if corrected else "validated"`).
   - `entity_collision_share`/`media_partial_share` — `None` (поля нет в durable-схеме; догадка запрещена).
   - Пустые входы → все доли `None`, `runs=0`, без исключений (guard знаменателя).
4. **Границы.** `routes.py` sha256 `b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a`
   — совпадает с заявленным пином; `factcheck_prompts.py` sha256
   `4cd1e893d8c5fed8566ed242af1b1c54d90da91d71bd6dd7b782f1415dde1bb4` (канон S5) — не изменён;
   `web/app.js` в diff отсутствует. Новые функции нигде не вызываются вне тестов → публичное поведение
   не изменилось (API/UI — отдельный шаг). DDL-паттернов 0; карты/`progress_scope`/`workflow_state` не тронуты.

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_fc_trust_s6_aggregates.py` + `test_fc_trust_s6_run_link.py` + `test_fc_trust_verdict.py` | **40 passed** (15.48 s) |
| 2 | RED: база `438ad790e` + новый тест | **9 failed** — совпадает с Builder |
| 3 | Негативный контроль: `entity_collision_share` = 0 вместо None | **4 failed** (`test_no_signal_is_none_not_zero`, `test_summary_over_seeded_runs`, `test_db_none_returns_honest_none`, +1), 5 passed; файл восстановлен |
| 4 | Пины `routes.py`/`prompts.py`/`app.js`/DDL | см. п.4 — совпадают/не изменены |

## Findings

### B-1 — BACKLOG_ONLY: прогоны без correlation_id попадают в `unknown`
Строки v33 с NULL `correlation_id` (до S6-U1) при наличии событийной сигнализации честно считаются
`unknown` — это соответствует контракту «нет события → unknown», но старые прогоны в распределении
завышают unknown. Если для панели это важно, можно исключать NULL-correlation строки из распределения
или считать отдельной колонкой; на текущий юнит не влияет.

### B-2 — BACKLOG_ONLY: объём evidence не ограничен явно
Evidence читается для всех выбранных run (до 500 × evidence). Read-only и чанками, но при больших
наборах стоит ограничить/агрегировать в SQL (`COUNT/SUM`) на шаге API. Не блокирует: в этом юните
API нет.

## Статусы строк

- **FCT-903 = REVIEW** — согласен: вычисление счётчиков готово и проверено, но UI/панель и два сигнала
  (`entity_collision`, `media_partial`) — отдельный шаг; VERIFIED до подключения панели был бы
  преждевременным.

## Ограничения доказательств

- Проверено на сидированных тестовых БД/строках, не на прод-данных; API/UI не запускались (их нет в юните).
- Широкие наборы Builder'а не перепрогонялись; проверены связанные 3 файла, RED и мутация.
- Временный base-worktree создан штатно и удалён без `--force`; worktree кандидата чистый.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`; B-1/B-2 — backlog. FCT-903 = REVIEW.