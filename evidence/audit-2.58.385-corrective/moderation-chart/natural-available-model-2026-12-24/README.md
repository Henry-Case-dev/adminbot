# C1–C2 natural check with an available model — 2026-12-24

- Branch: `audit/2026-12-24-c1c2-available-model`
- Base production: `2.58.387` (`9b40e023b656be90a71430a0c03035b498f3eabd`)
- Code fix commit: `aa2e13eab24f8f1e9f6652adbe1f6f5f6eaf75db`
  (`fix(evidence): respect conversation-only plan axis for user data charts`)
- Model used for semantic decisions (L1 plan, Tool Orchestrator steps, L2 text):
  **DeepSeek V4.1 Flash** (`deepseek-flash`), agent-in-the-loop.
- Owner corrective source: `plans/owner_inputs/2026-12-23-audit-2.58.385-corrective.md`
  (C1–C2: natural research request, changed source value, contradictory units,
  gaps, provenance, and no mandatory web search for a chart built from the
  user's own data).
- Reproduction script: `tests/support/natural_agent_bridge.py`.

## What is real and what is simulated

Real product code: Direct Dispatcher / `DirectChatService`, L1 plan
normalization, evidence policy and search axis, `ToolRouter` capability
resolution, `render_chart` and `services/chart_renderer.py` PNG rendering,
media artifact store, `send_media` delivery mechanics, virtual Telegram chat
session from `tests/support/virtual_semantic.py`.

Simulated/fixture only (the external environment):

- web search provider answer (`_ScenarioSearch`; no network call);
- article extraction answer (`_ScenarioExtractor`; no network call);
- configured search-provider key presence (`keys.tavily_api_key` in the
  read-only hot config cache) so `web_search` is capability-ready as in a
  configured deployment;
- virtual Telegram chat/session transport (existing test stand).

The model decisions are not `_scenario_llm` plans: the agent read the real
product prompts, wrote answers in `responses/*.jsonl` (only fields from the
prompt schema), and the replay feeds those answers back through the real
`llm.generate(...)` seam. See `summary.json` (`meta.model`) and the full
requests/responses in `transcripts/*.transcript.json`. Recorded answers were
not rewritten for the fix; only the product's behavior changed.

This is **not** a check of a production LLM provider call or live Telegram
delivery.

## Verdict

| Scenario | Result | Checks |
|---|---|---|
| `scenario-a-research` — natural research → search → fetch → chart → send, second turn with changed value/URL | **PASS** | all checks true (`llm_calls=14`) |
| `scenario-b-unit-conflict` — RUB + kg on one chart | **PASS** | `chart_unit_conflict`, no artifact/media/PNG, `no_search=true`, `no_fetch=true` |
| `scenario-c-gap` — 2021=10, 2022=no data, 2023=15 | **PASS** | gap preserved as null point, gap pixels=0 vs control 557, `no_search=true` |
| `scenario-d-user-data` — bar chart from user's own A/B/C values | **PASS** | bar values ok, no `execute_web_search`/`fetch_article`, no search/extractor calls |

All four replay scenarios exit `PASS` (CLI exit code `0`), `summary.json`
records `failed_checks=[]` for every scenario.

## Fix applied to the root cause

Requirement: “Проверять происхождение данных там, где пользователь просит
исследование. Не вводить обязательный веб-поиск для графика из данных самого
пользователя.”

Root cause and fix:

1. `services/evidence_policy.py::evaluate_evidence_need` treated
   `response_act=answer` (plus chat structure) as an external factual act even
   when the L1 plan explicitly declared `knowledge_origin=conversation_only`
   and `search_intent=not_applicable`. It returned
   `required_caps=("web_search",)` with note `factual_plan_act`.
2. `_evidence_preflight` passed those caps into `run_tool_phase`;
   `direct_l1.resolve_search_axis` prioritized `runtime_evidence` over the
   model's `not_applicable`, so `execute_web_search` ran on user-supplied data
   whenever web search was configured (the old regression passed only because
   the Tavily key was absent in the test).
3. Fixed in the shared policy: in `evidence_policy._evaluate`, before the
   factual-act branch, a plan that explicitly declares
   `knowledge_origin=conversation_only` + `search_intent=not_applicable`, has
   no `external_claims`, and declares no external read-only capability
   (`source_code`/`web_search`/`fetch_url`) returns
   `required=False`, `required_caps=()`,
   `skip_reason=NO_NEW_EXTERNAL_CLAIM`, `note=plan_conversation_only`.
   Explicit `search`/`verify`/`recheck` requests are handled earlier and still
   require search; external claims, planned external reads, `open_world`/
   `mixed` research plans, and the normal evidence path are unchanged.
4. Regression test added in
   `tests/test_audit_combined_round1_fixes_2026_12_23.py`:
   `test_user_data_chart_with_configured_search_neither_searches_nor_blocks_research`.
   It runs the real Direct path with search capability configured, asserts a
   user-data bar chart renders and delivers a PNG with no search/extractor
   calls, then asserts a research/verify turn on the same stack still performs
   a real search. Verified RED on the unfixed base (`pytest` failed) and GREEN
   after the fix.

## Actual observed results

### A. Research, provenance and data change (`PASS`)

Full transcripts: `transcripts/scenario-a-research.transcript.json` (14 LLM
calls, two user turns).

- Search queries: `бот посмотри какие ключевой ставке 2024 пришли график`,
  `бот вышли обновлённые раз пришли новый график`.
- Fetched article 1: `Источник: https://data.example/key-rate-2024`,
  `Значение: 12.5%`.
- Fetched article 2: `Источник: https://data.example/key-rate-2024?v=2`,
  `Значение: 16.0%`.
- `render_chart` args turn 1: `chart_type=line`, `unit=%`, point
  `{x:"2024", y:12.5, source:"https://data.example/key-rate-2024"}`.
- `render_chart` args turn 2: point
  `{x:"2024", y:16.0, source:"https://data.example/key-rate-2024?v=2"}`.
- Artifact turn 1: `asset_id=med_0eb8fb855488741c0e7afc499c56e6a0`,
  PNG 4176 bytes,
  sha256 `303878972763fdff8096971ee977e1e955ef9600814e5a51593cb4c753ff8442`.
- Artifact turn 2: `asset_id=med_8aa94895876f4a41abb74f070641e96e`,
  PNG 4369 bytes,
  sha256 `5a99ecc42f4532d44152350282f9347bca52fbd4b3ef12873768099fe2518e62`.
- `send_media` turn 1: `status=success`, `chat_id=-1005778012842`,
  `message_id=1001`; delivered bytes/sha256 match artifact 1.
- `send_media` turn 2: `status=success`, `chat_id=-1005778012842`,
  `message_id=1003`; delivered bytes/sha256 match artifact 2.
- Checks in `summary.json` confirm source propagation, value change, changed
  artifact/SHA, changed delivered bytes, and delivered bytes/SHA equal to the
  stored artifacts.

### B. Unit conflict (`PASS`)

`render_chart` arguments:

```json
{"chart_type":"bar","title":"Выручка и вес за 2024 год",
 "x_label":"Показатель",
 "series":[
  {"label":"Выручка","unit":"RUB","points":[{"x":"2024","y":120000}]},
  {"label":"Вес","unit":"kg","points":[{"x":"2024","y":80}]}]}
```

Result: `{"status":"error","reason":"chart_unit_conflict", ...}`, no artifact
in result, no media sent, no PNG persisted. Tool trace has no
`execute_web_search` and no `fetch_article`; `search_calls=[]`,
`extractor_calls=[]`.

### C. Gap (`PASS`)

`render_chart` arguments: line chart with points
`2021=10`, `2022=null`, `2023=15`. Result:
`{"status":"ok", ... "points":[{"x":"2021","y":10.0},
{"x":"2022","y":null,"missing":true},{"x":"2023","y":15.0}]}`.

Artifact: `asset_id=med_30ef99ce19c3f8d7cb270c5579a653a5`, PNG 4161 bytes,
sha256 `a506d231a78d70ea913a4ee3831271026d7057e791a452232d93709d3f4f95d5`.

Independent pixel check in `summary.json.gap_pixel_check`: gap region
`x=248..762` has `0` series pixels; continuous control render has `557`.
Tool trace contains only `render_chart`; no search or extractor calls.

### D. Chart from user data (`PASS`)

`render_chart` arguments: bar chart with user values `A=3, B=7, C=5`.
Result `status=ok`, artifact `med_d685ee7c06391a3372f747eb4318c7c3`, PNG 6516
bytes, sha256
`8aaf9cc0e778430b8260209fba1f3ef3ed5f5574372dad643927270bc81f3f3a`.
Tool trace contains only `render_chart`; `execute_web_search` and
`fetch_article` were not called, `search_calls=[]`, `extractor_calls=[]`.

## Checks run on the fix

```text
/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_audit_combined_round1_fixes_2026_12_23.py
# -> 17 passed (includes the new configured-search regression)

/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_evol_evidence_routing.py \
  tests/test_source_reader_evidence_policy.py \
  tests/test_unified_reply_ur_b_search_first.py \
  tests/test_ur_b_live_wiring.py
# -> 216 passed

/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_bgs02_egress_observation.py \
  tests/test_evol_evidence_corpus.py \
  tests/test_evol_evidence_window.py \
  tests/test_evol_w17_small_canon_reqs.py \
  tests/test_search_source_dates.py \
  tests/test_evol_source_reader.py
# -> 195 passed

/scratch/r05-venv312/bin/python -m tests.support.natural_agent_bridge \
  --scenario scenario-a-research --scenario scenario-b-unit-conflict \
  --scenario scenario-c-gap --scenario scenario-d-user-data \
  --responses-dir evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/responses \
  --work-dir /tmp/opencode/c1c2-final-fixed --replay \
  --transcript-dir evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/transcripts \
  --out-summary evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/summary.json
# -> COMPLETE all four PASS, exit 0
```

## Reproduce

Environment: `/scratch/r05-venv312/bin/python` (Python 3.12, pytest, aiogram,
fastapi; no secrets needed).

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/AUDIT-385-C1C2-AVAILABLE-MODEL-9f4200c9538f-3038d8ea

/scratch/r05-venv312/bin/python -m tests.support.natural_agent_bridge \
  --scenario scenario-a-research \
  --scenario scenario-b-unit-conflict \
  --scenario scenario-c-gap \
  --scenario scenario-d-user-data \
  --responses-dir evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/responses \
  --work-dir /tmp/opencode/c1c2-final-fixed \
  --replay \
  --transcript-dir evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/transcripts \
  --out-summary evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/summary.json
```

(Replay mode exits `2` if any scenario has failed checks and still writes the
summary; exit `43` means recorded responses are incomplete. Capture mode: run
without `--replay`; a new prompt is written to `pending-<scenario>.json/.txt`
and exits `42`; after reading it, append the agent answer with
`--append-answer <file>` and rerun from a fresh stack.)

Artifacts in this directory:

- `responses/scenario-*.responses.jsonl` — recorded agent decisions per call;
- `transcripts/scenario-*.transcript.json` — real product prompt messages,
  kwargs and the agent response for every call;
- `summary.json` — metadata, per-scenario checks, tool traces, render_chart
  arguments/results, artifacts, PNG hashes/lengths, send_media results;
- `replay.log` — command and replay console output.

Replay stderr also contains existing virtual-stand warnings (`settings` /
`budget_gate` / `catalog`) and post-close background `_memorize_direct_reply`
tracebacks after `sem.close()`; they are stand teardown noise and do not affect
the scenario checks or recorded results.
