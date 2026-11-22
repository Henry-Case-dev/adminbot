# SMART live canary — S12 wave (2.58.236)

- **Release:** `e0cc93246` / 2.58.236 · harness v1.3.0, sha256 `39600b90…` (verified) · окно 14:07:58–14:08:48Z.
- **Итог:** 12 checks: **observed 7** (все 7 — production), **not_observed 5**, **error 0**;
  `failed_assertions=6`; provider calls **3/4**, denied 0.
- **Не VERIFIED:** evidence для Reviewer/PM; `observed != VERIFIED` (заметка самого harness).

## 1. Checks

| Check | Status | evidence_class | req ids | Факт |
|---|---|---|---|---|
| `effective_config` | **observed** | production | SXR-L1-01, SXR-K3-01 | master budgets **OFF** во всех реальных чатах (`budgets_enabled=false`, source=`global`, known, не stale); скрытого enforcement нет; capacity-резолвер доступен (`CHAT_UNKNOWN_MODEL_WINDOW=1000000`, `MODEL_CAPACITY_RESOLVER_ENABLED=true`); реальных чатов в срезе — 3 (анонимизированы); factory `BUDGETS_ENABLED=true` ≠ effective `false` — разница зафиксирована |
| `control_loop_off` | not_observed | plumbing | SXR-L1-01 | Контракт подтверждён: 7 вызовов, 7 `ok`, 0 denied, дублей 0, каждый вызов получил результат; `limits_enforced=false`, cap-значения 0. Production-путь не наблюдался (scripted doubles) |
| `caps_on_and_override` | not_observed | plumbing | SXR-L1-01 | ON без политики не режет (7/7 ok); операторский override даёт структурные cap/deny (6 вызовов: 4 ok, 2 denied); env восстановлен, effective OFF после restore |
| `evidence_payload` | not_observed | plumbing | SXR-L2-01 | 13 500 симв. доставлены целиком (13 499), хвост сохранён, 3 блока по 45/43/45; при cap 900 — явный truncation-marker; production-путь не наблюдался |
| `local_source_read` | **observed** | production | SXR-L4-01 | Локальный verified-источник: `source=local`, `verification=verified_running`, `network_calls=0`, repo/commit/path == deployed SHA `e0cc93246…`, manifest совпал |
| `diagnostic_variants` | **not_observed** | plumbing | SXR-L6-01 | **Контракт НЕ подтверждён**: `v5_honest_status`, `v5_no_meaningless_stub` — false. Причина: `source=unavailable_no_scripted_llm`, реальный провайдер вернул `LLMError`, finalize=`fallback_phrase` (87 симв.) — заглушка вместо честного статуса. Остальные варианты `null` (не исполнялись) |
| `checkup_real` | **observed** | production | SXR-H3-01, SXR-H4-01, SXR-L7-01 | Journal unit прочитан (окно 300 строк), unit-процесс не root (uid 999), `deploy.identity` согласован (manifest ↔ runtime ↔ checkout), отчёт чекапа построен; provider call 1/1 |
| `direct_continuation` | **observed** | production | SXR-L7-01 | L1 Planner принял независимые формулировки; LLM-решение и реальный read-only tool-вызов зафиксированы; remainder/cursor и следующий диапазон дочитаны (`services/tool_router.py`, `network_calls=0`) |
| `i1_spool` | **observed** | production | SXR-I1-01 | `meme_initiative_attempt` 90 890 строк, последняя попытка читается; spool отсутствует (0 строк, 0 bad); маркеров `attempt_lost`/`journal_read_failed` — 0 |
| `i2_stream` | **observed** | production | SXR-I2-01 | durable cursor/scope, backlog и lag прочитаны без записи; payload lag 2 048 009, независимый пересчёт 2 048 290; watermark 2 426 554; 5 последних job (completed) |
| `k3_settings` | **not_observed** | production | SXR-K3-01 | 4 assertion false: `protected_not_rewritten:models.llm_model_name` (updated_at 2026-11-18, `updated_date_matches=false`), `override_counts_unchanged` ([5,8,32] vs [5,8,31], +1, `no_reduction=true`, изменение `chat-bb8fd239` в **13:14:05Z**, provenance `None`, 125 кандидатов), `chat_profiles_unchanged_since_baseline` (то же изменение), `prompts_not_overwritten`. Причина не атрибутирована harness-ом |
| `l8_rollup` | **observed** | production | SXR-L8-01 | Свод I1–I6: observed 3, not_observed 0, not_run 3 (I3/I5/I6 не запускались); `related_checks`: i1=observed, i2=observed, k3=not_observed, diag=not_observed; нового поведения нет |

## 2. Покрытие запрошенных S12-строк

| Req id | Статус по canary | Чем покрыт |
|---|---|---|
| `SXR-L1-01` | **observed** (production, частично) | `effective_config` observed; `control_loop_off` и `caps_on_and_override` — plumbing-only (production-путь не наблюдался) |
| `SXR-L2-01` | **not_observed** | `evidence_payload` — plumbing-контракт подтверждён, production-доставка не наблюдалась |
| `SXR-L4-01` | **observed** (production) | `local_source_read` |
| `SXR-L6-01` | **not_observed** | `diagnostic_variants` — контракт не подтверждён (v5 честный статус/заглушка) из-за `LLMError` провайдера |
| `SXR-L7-01` | **observed** (production) | `checkup_real` + `direct_continuation` |
| `SXR-L8-01` | **observed** (production, частичный свод) | `l8_rollup` (I3/I5/I6 — `not_run`; k3/diag — `not_observed`) |
| `SXR-A1-04` | **не объявлен harness-ом** (`req_id` отсутствует в реестре) | Содержательно поддержан `effective_config`: effective-значения на production для 3 реальных чатов (не только factory), master budgets OFF, source=`global`, factory↔effective расхождение зафиксировано. Связывание строки — за PM/Reviewer |

## 3. Что осталось / ограничения

1. `SXR-L2-01`, `SXR-L6-01` — не подтверждены на production; L6 дополнительно упал по причине
   внешнего `LLMError`, а не по продуктовой логике (плагин harness-а не подставил scripted double).
2. `SXR-A1-04` не имеет собственного `req_id` в harness; evidence приложен как supporting.
3. `k3_settings` зафиксировал изменение настроек в 13:14:05Z (после деплоя 12:40:48Z, до canary 14:07:58Z):
   рост override-счётчика на 1 у одного анонимизированного чата и обновление `chat_profiles`. Атрибуция
   отсутствует (`provenance=None`), к действиям этого деплоя не относится; строка остаётся `not_observed`
   до выяснения источника Reviewer/PM.
4. `l8_rollup` включает `not_run` (I3/I5/I6) — свод не полный по построению.
5. Провайдер: 3/4 calls, 1 `LLMError`; denied 0. `production_smoke` в FC пропущен по cap (см. fc-summary).
