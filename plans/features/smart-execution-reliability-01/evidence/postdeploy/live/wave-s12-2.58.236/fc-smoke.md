# FC production_smoke — targeted rerun (2.58.236)

- **Роль:** DevOps, read-only; LLM только через существующий FC harness, bounded cap.
- **Окно:** 2026-11-22T14:18:00–14:18:26Z (проверка 31.03 s). Хост `192.255.209.205`, `/var/www/admin_bot`.
- **Harness:** `fc_live_canary.py` v1.4.0, sha256 `afcd6ee0…` (verified), взят из git-объекта
  `f5888a2501dcb3a43a85c77467b595ee5637c187` (в deployed release-ветке отсутствует).
- **Команда:**
  `venv/bin/python fc_live_canary.py --repo-root /var/www/admin_bot --allow-provider-calls
   --max-provider-calls 12 --checks production_smoke --expect-harness-sha256 afcd6ee0… --json-out …`
- **Итог:** `production_smoke` = **observed / production**, req **SFC-14-03**, **0 failed assertions**,
  rc=0. Предыдущий прогон пропускал check из-за cap 3; при cap 12 проверка выполнена.

## 1. Provider calls (bounded)

| Метрика | Значение |
|---|---:|
| cap | 12 |
| llm calls | **3** |
| search calls | **2** |
| page fetch calls | **6** |
| **total** | **11** |
| remaining | 1 |
| `cap_reached_this_run` | **false** |
| `cap_denied_calls_this_run` | **0** |
| `provider_budget_insufficient` | **false** |

Provider 402/unavailable не наблюдался; cap не повышался.

## 2. Identity / health assertions

Все true: `git_head_present`, `manifest_present`, `manifest_sha_matches_head`,
`deployed_sha_matches_head`, `app_version_matches_manifest`, `health_200`, `health_version_matches`,
`v2_pipeline_state_known`, `v2_pipeline_effective`.

| Поле | Значение |
|---|---|
| git HEAD | `e0cc932469e92fb0c79aa3ef4f7045e85257e695` |
| manifest | `deployed_sha=e0cc93246…`, `version=2.58.236`, `deployed_at=2026-11-22T12:40:48.924198Z` |
| runtime | 2.58.236, provenance consistent |
| `/healthz` | 200, `status=ok`, `version=2.58.236`, 12 ms |
| `identity_code` | `local_unverified` / `no_process_start` — ограничение CLI-вызова, не расхождение |

## 3. Содержательный smoke (SFC-14-03)

| Факт | Значение |
|---|---|
| `outcome` | **verdict** (`factual_verdict=supported`, `temporal_status=current`) |
| subject | material 121 символ, `has_material_part=true`, `text_overlaps_material=1.0` |
| план | 2 запроса, intents `entity_check`+`numeric_verification`, planner `fp4` |
| retrieval | 1 query использован, 19 кандидатов, `refs=3`, `relevant/citable=3`, `off_topic_sources_dropped=3` |
| `stop_reason` | **`sufficient_evidence`**, `budget_exhausted=false`, `retrieval_class=ok` |
| provider | attempts 1, failures 0; extract attempts 2, successes 0, failures 2 |
| envelope | `parts=1`, `counterpoint=true`, `fallback_used=false`, evidence 3 строки / 862 символа |
| delivery | 1 чанк, **1414 символов** (`answer_delivered=true`, `not_timeout_answer=true`, `route_recorded=true`) |
| DB (PG read-only) | `run_row=true`, `evidence_rows=3`, `ledger_rows=1`, scope unique, `run_id=tfr-f5e0258aa27444af` |
| effective | `pipeline_v2_enabled=true` (hot PG → env → factory), `temporal_enabled=true`, budgets OFF (global) |

## 4. Safety (read-only)

`telegram_bot_class=StubBot`, `real_telegram_bot_constructed=false`,
`outbound_delivered_to_telegram=**0**`, `real_chat_history_written=false`,
`production_pg` — read-only pool (`transaction(readonly=True)`, SELECT only; 548 global / 3 chat),
`config_persisted=false`, `in_memory_overrides_restored=false`, `synthetic_chat_id=SYNTH_CHAT`.
Положительных записей в настройки/ACL нет.

## 5. Замечание о harness

В stderr остался нефатальный traceback harness-стороны:
`services/mca_experience.list_lessons` → `AttributeError: 'NoneType' object has no attribute 'db'`
(`services/mca_experience.py:987`). Проверка завершилась rc=0 и `observed`; на assertions не повлияло.
Это дефект harness-обвязки (вызов product-кода без инициализированного store), не продукта.

## 6. Что осталось (RFL)

1. `SFC-14-03` закрыт на этом прогоне как **observed/production**, но остаётся candidate-bound evidence:
   `VERIFIED` не заявляется, решение — за Reviewer/PM.
2. `identity_code=local_unverified` — из-за отсутствия `process_started_at` в CLI; сам identity
   (manifest/HEAD/runtime) сходится и подтверждён независимо.
3. `extract_failures=2` при `extract_successes=0` — не помешало `sufficient_evidence` (3 цитируемых
   источника из поиска); причина extract-отказов не разбиралась (вне scope).
4. Нефатальный harness-traceback (см. §5) не исправлялся в production.
