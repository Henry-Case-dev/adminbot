# FC live canary — S12 wave (2.58.236)

- **Release:** `e0cc93246` / 2.58.236 · harness v1.4.0, sha256 `afcd6ee0…` (verified) · окно 14:08:48–14:08:50Z.
- **Итог:** 3 checks: **observed 2** (оба `plumbing`), **not_observed 1** (`unavailable`), **error 0**;
  `production_observed=0`; provider calls **0/3**.
- **Не VERIFIED:** evidence для Reviewer/PM.

## 1. Checks

| Check | Status | evidence_class | req ids | Факт |
|---|---|---|---|---|
| `budget_scenarios` | **observed** | plumbing | SFC-12-07, SFC-5-10 | Сценарии A–J: effective OFF не ограничивает и не режет; ON даёт новые заводские значения (120/600/24/64/100000/20/32); сохранённые настройки уважаются; скрытых старых cap нет; части/результаты/выдача не теряются (`rows+remainder==total`), lossless >100000 симв. → ≤2 части, 16 частей сохранены; страница 10 результатов при `page_size=20`, `max_rows_per_query=4` → ровно 4 |
| `metric_distinguishability` | **observed** | plumbing | SFC-13-03 | Метрики различают: ранний успех (`sufficient_evidence`), отсутствие прогресса (`no_progress`), отказ провайдера (`providers_unavailable`), технический предел (`technical_limit`), бюджетный предел (`budget_exhausted`); `unexplained_stop` — маркер необъяснимой остановки; `deadline_exceeded` — универсальное основание; частичный результат не выдаётся за аварию |
| `production_smoke` | **not_observed** | unavailable | SFC-14-03 | **Пропущен до вызова**: `provider_budget_insufficient` — «needs ~10 calls, 3 left of cap 3; the check is skipped instead of being truncated mid-pipeline». Identity при этом снят: git HEAD `e0cc93246…`, manifest `deployed_sha=e0cc93246…`/`version=2.58.236`, runtime `2.58.236`, provenance consistent; `identity_code=local_unverified`, `reason=no_process_start` (harness не передаёт `process_started_at`) |

## 2. Покрытие запрошенных FC-строк

| Req id | Статус по canary | Чем покрыт |
|---|---|---|
| `SFC-5-10` | **observed** (plumbing) | `budget_scenarios` |
| `SFC-12-07` | **observed** (plumbing) | `budget_scenarios` |
| `SFC-13-03` | **observed** (plumbing) | `metric_distinguishability` |
| `SFC-14-03` | **not_observed** (unavailable) | `production_smoke` не запускался: provider cap 3 < ~10 необходимых |

## 3. Ограничения

1. Ни один FC-check не дал **production**-наблюдения: `budget_scenarios` и `metric_distinguishability` —
   `plumbing` (детерминированные прогоны на реальных effective-настройках, но без живого провайдера).
2. `production_smoke` требует ~10 provider calls; при авторизованном cap=3 harness честно пропускает
   проверку вместо частичного прогона. Cap не повышался (вне рамок задания).
3. `identity_code=local_unverified/no_process_start` — ограничение вызова из CLI, а не расхождение
   identity: manifest/runtime/HEAD согласованы (сверено независимо в run-meta).
4. Тексты фактчека/промптов не выводились; chat-ids анонимизированы harness-ом, сырых id в fc.json нет.
