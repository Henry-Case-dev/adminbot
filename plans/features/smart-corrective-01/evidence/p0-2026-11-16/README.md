# P0 SMART-CORRECTIVE — production traces 2026-11-16 (2.58.205)

Read-only snapshot: 2026-11-16T08:21–08:24Z, host `192.255.209.205`, `/var/www/admin_bot`,
release **2.58.205**, HEAD **bca18c1e271f**, branch `release/vmq-slice-d-2.58.205`, unit active.
SQLite opened `mode=ro` (no copy); PostgreSQL read via the deployed `venv/bin/python`.
Window: 07:40–08:20 UTC. Connections: 1 recon + 1 main + 1 corrective PG/SQLite run.

Chat: **PERMsoc**, `chat_id=-1002661910336`; owner `user_id=5885953495`, role `project_owner`
(`[diag-audit] ... effect=allow reason_code=allowed_project_owner`).

## Run A — `чекап` 07:58:24 UTC

| Field | Value |
|---|---|
| Trigger | `smart_messages.id=2412169`, `tg_message_id=1219883`, text `чекап` |
| Correlation | `checkup:ca5f2ae99c2649728f7b34273d4d6300` |
| Handler | `handlers/checkup.py::checkup_handler` (inline, no `task_jobs` row) |
| Tool runtime | **not None**: `inspect_runtime` really executed; `tool_runtime=None` ruled out |
| Declared/used tools | used `inspect_runtime` ×4; `read_source_code` never called; aннонсированные схемы в БД не сохраняются |
| SourceReader | **0 ops** (no local/GitHub read, no `read_source_code`) |
| Research | `research_rounds=2`, `research_calls=4`, `research_degraded=true`, `research_reason=llm_error`, `research_status=partial`, confirmed 2 / unresolved 0 |
| Report | `mca_bot_outputs.output_id=1725`, `tg_message_id=1219887`, sent 08:01:30Z, 3837 chars, `report_chunks=1`, `delivery_status=delivered` |
| Parse mode | `send_chunked_reply(..., )` without `parse_mode` → **None**; report text contains `**` and backticks (raw Markdown) |
| Duration | `duration_ms=185119` (3m05s) |

### Tool rounds

| Time | Round | Call | Result |
|---|---|---|---|
| 07:58:50 | 1 | `inspect_runtime` | denied `permission_denied`, stages `incidents.active` / `dependencies.providers`, out 2100/2124 |
| 07:59:12 | 2 | `inspect_runtime` | ok/degraded, same two stages, out 3314/6725 |

Arguments are **not persisted** — only `args_fingerprint` (`f8fd28779c6508a5`, `88f6dd74bf3c427d`)
and output sizes. Result texts are not persisted.

### LLM / first failure

| Time | Event |
|---|---|
| 07:58:50 | GLM `z-ai/glm-5.3-flash-uncensored` / nano-gpt, step `stage1`, 200, 2 tool_calls, 9366→131 |
| 07:59:12 | GLM, step `tool`, 200, 2 tool_calls, 10819→92 |
| 07:59:42 | `LLM request retry … attempt=1/3 … reason=ReadTimeout:` |
| 08:00:12 | `LLM timeout … reason=total_budget_exceeded`, provider nano-gpt.com; code maps to **`LLMTimeoutError`**: `LLM request timed out after 3 attempts: https://nano-gpt.com/api/v1/chat/completions` |
| 08:00:12 | fallback to `api.deepseek.com` / `deepseek-flash` → **HTTP 400**, deterministic non-retryable: `LLM fallback failed \| error=status=400 … attempts=3`; fallback returns None, primary `LLMTimeoutError` is re-raised |
| 08:00:42 | second `ReadTimeout` retry at finalize/writer |
| 08:01:12 | second `total_budget_exceeded` |
| 08:01:30 | deepseek fallback **OK**, finalize/writer 13711→2731, out_chars 3848 |

No traceback in journal; the only ERROR lines are the two `LLM timeout` messages. Tool-loop ended with
`research_reason=llm_error`; the writer then produced the report on the fallback model, which itself says:
«Исследование прервала техническая ошибка на стороне провайдера модели, так что в исходники я не полез…
это гипотеза, не диагноз».

### Watchdog incidents read by the checkup

Three **open** `mca_incidents` (all `severity=ERROR`, stage `takeover`, `resolved_at=NULL`):

| pipeline_type | repeat_count | first (UTC) | last (UTC) |
|---|---|---|---|
| qnd.event | 20 | 2026-11-10T13:27:02Z | 2026-11-14T08:49:19Z |
| vision.media | 12 | 2026-10-19T09:14:44Z | 2026-11-13T19:38:01Z |
| summary | 3 | 2026-10-19T13:09:19Z | 2026-11-12T07:26:15Z |

The report reproduces 20/12/3, but labels the last takeover as **«14 ноября около 20:50 UTC»**; actual
`last_ts` is **08:49:19Z** (20:49 +12). `WATCHDOG_SWEEP` every minute reports `incidents.created=0`,
`reconcile.checked=3, resolved=0, pending=3`.

## Run B — reply `Посмотри по коду по watchdog.jobs` 08:03:47 UTC

| Field | Value |
|---|---|
| Owner message | `smart_messages.id=2412173`, `tg_message_id=1219888`, `reply_to_id=1219887` (bot report) |
| Recognition | `trigger_type=reply_to_bot`, `reply_to_bot=True`, `addressed=True`, quote `quote_resolved`; `reply_to_author_id=8802473181`, `reply_to_message_id=1219887` |
| Trace | `9231e2bb7ecf4995a5a353c8485dbe5a` |
| Pre-L1 decision | 08:03:57.377 `action=silent`, `reason=recent_reply`, `message_class=other`, 0 ms — because `bot_replies(1219887,last_used_at=08:01:30)` is 2.5 min old (<600 s) |
| L1 planner | 2 attempts, both 200 but **empty content** → `LLMBadResponseError: chat/completions: empty content`; 08:03:57 (12721→477) and 08:04:08 (651→541) |
| L1 fallback | deterministic `L1_PLAN`: `action=reply`, `response_act=other`, `confidence=0.0`, `bucket=low`, `execution_mode=none` |
| Final decision | 08:04:08 `action=silent`, `reason=l1_silent`; deterministic fallback plan is low-confidence and demoted back to `pre_action=silent`; 🗿 silent-ack sent to 1219888 (`success=True`) |
| Tool loop | **none**: `tool_rounds=0`, `tools=[]`, `tool_degraded=false`; only `llm_calls.planning=1` |
| Delivery | `outcome=silent`, `tg_message_ids=[]`; no `mca_bot_outputs` row |

So the reply **was** recognised and the bot **did** run L1; it did not start a tool loop because the
pre-decision was `silent/recent_reply` and the L1 fallback stayed silent after two empty responses.
This is not a missing-reply detection and not a cancellation. The journal shows no traceback here.

### Direct usage rows

`llm_usage_events` for these calls landed as `module=llm`, `step=single`, `chat_id=NULL`, with random
correlation ids (`41c2e04…`, `61a723d0…`, `d0da097c…`), i.e. not joinable to the direct turn. Checkup
rows are correctly correlated and show `finalize` on `deepseek-flash`.

## Data quality / missing

- No `turn_traces` / `checkup_runs` tables; traces = `mca_events` + `agentic_events` journal + PG `llm_usage_events`.
- Tool arguments and result texts are not stored (fingerprints + `out_chars` only); round-2 fingerprints absent.
- Telegram `parse_mode`/entities are not stored; `parse_mode=None` is derived from the deployed call site.
- Reaction emoji is garbled by journal encoding; `DIRECT_SILENT_ACK success=True`, code default `REACTION_MOAI` (🗿).
- `bot_replies.text` is present but mojibake via the plain SSH/PowerShell path; the canonical text is in `mca_bot_outputs`.

No root cause is claimed beyond these traces.

Files: `traces.json` (structured facts), `journal.txt` (filtered lines 07:58–08:04).
