# Independent review — SYS-MODEL-LATENCY-OBSERVABILITY-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84df8840ffeIYTShr8Swuq1uV` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-sys-latency` at evidence HEAD
> `74bff76b33a3bffc06e37ddcafc063135549a20b`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate:** `2600b0421b54466993fa6206ca9466dcc931b6bf`
(base `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`)
**Evidence HEAD:** `74bff76b33a3bffc06e37ddcafc063135549a20b`
(branch `fix/sys-model-latency-2026-12-15`)
**Recommended `review_ref`:** `evidence/sys-model-latency-observability-01/REVIEW.md`

Owner directive file was inaccessible via external_directory; review used task
statement, evidence and repo AGENTS. No files modified.

## Blocking findings

None.

## Verified independently

- **Production evidence:** `production-breakdown.json` matches claims: legacy
  all-provider aggregate 10520 / avg 66284.9 ms / max 1113229 ms; terminal
  text/image split and by-event/phase preview; 4339 HTTP attempts (avg 13.94 s,
  p95 73.09 s, max 339.05 s, 11 >180 s); 2316 429 retries; 6
  `total_budget_exceeded` at ~360 s; owner config read-only and no budgets
  enabled. Evidence sanitized: no credentials/private chat/text/tokens.
- **Root cause fixed, not only instrumentation:** base wrapped `httpx.Timeout`
  per-read with no whole-response bound; candidate wraps `client.post` in
  existing `asyncio.timeout(effective_timeout)` (`services/llm_client.py:2360`)
  classifying `ReadTimeout`, plus whole-response timeout in `_post_fallback`
  (`:2861`) without new settings/budgets. Supervisor base updated
  `state.provider/model` late and emitted fallback success under primary state;
  candidate sets fallback provider/model (`summary_llm_supervisor.py:724-727,
  814-815,1150-1166`), records actual `http_attempts/request_ms/retry_sleep_ms/
  primary_ms/fallback_ms/queue_ms`, adaptive estimator learns successful leg
  only (`_record_ok` uses `leg_duration_s`, `:1001-1004,1163-1165,1264-1283`).
  `mca_experience_jobs.py` removed local `wait_for(90)` (candidate `:3147-3159`).
- **Metrics/probes:** `mca_events.py:1235-1443` filters terminal success/failed
  rows with `duration_ms`, splits text/image/media/all/by_event and bounded
  phase breakdown from `usage_json`; `runtime_probes.py:1592-1660` exposes
  sanitized nested provider breakdown and live `llm_stats()` transport.
  `dream_worker.py`/`worker_budget.py` show no task-tag or observability changes.
- **Tests/evidence:** `tests.txt` compileall OK; targeted/broad 502 passed, 2
  deselected; mca16 91 passed, 1 deselected. Three deselected inspected:
  pre-existing static assertions on README/app.js or `graph_facts` docstring
  unrelated. New tests cover retry phases, slow-response timeout, fallback
  logging/attribution, streaming split, metrics split, probe facts and
  concurrent load. Reviewer did not independently rerun tests (read-only;
  relied on candidate-bound logs/code inspection).

## Non-blocking gaps / notes

- Streaming observability incomplete on failure paths:
  `stream_chat_completion` records/finalizes only success or
  `httpx.TransportError` (`services/llm_client.py:2718-2759`); non-2xx
  `LLMError`/empty `LLMBadResponseError` bypass finalization and
  `logical_calls`/`logical_total_ms`; streaming/`_post_embed_fallback`
  (`:2660-2662,2993-2998`) still use httpx per-read timeout, not whole-response
  wrapper. Streaming default OFF and supervised; not blocking.
- `summary_llm_supervisor` events do not emit separate `fallback_attempts` into
  `usage_json` (`_breakdown_counts`, `:428-441`); live `llm_stats` does;
  `mca_events` shows fallback_attempts=0 for old rows and cannot derive from
  summary events alone (http attempts/fallback flag/fallback_ms present).
- New estimator test `tests/test_sys_model_latency_observability_01.py:335-375`
  would pass old total estimator too because failed primary near-instant; code
  confirms correct successful-leg learning, strengthening test recommended.
- Legacy max 1113229 ms remains in historical aggregates until new fields;
  supervised calls still use existing supervisor attempt deadline (cold default
  900 s), no new budget introduced.
- Owner-configured free OpenRouter nemotron (429 storm/slow semantic/no
  summary.l1 reserve) now observable but unchanged by design; owner config/
  routing preserved.
- Evidence clean, no deploy-credentials found in evidence/candidate; Builder
  accidental tool output handled separately per §7.1 without repeating values.

## Russian outcome

Кандидат одобрен и готов к контролируемой доставке: причины «66 с / 18,5 мин»
подтверждены, метрики разделены, fallback-атрибуция и адаптивный оценщик
исправлены, существующий таймаут реально ограничивает весь HTTP-ответ, новые
бюджеты не вводились, тесты/evidence привязаны к коммиту и без секретов.
Оставшиеся замечания неблокирующие.
