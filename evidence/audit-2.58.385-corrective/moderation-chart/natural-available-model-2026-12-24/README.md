# C1–C2 natural check with an available model — 2026-12-24

- Branch: `audit/2026-12-24-c1c2-available-model`
- Base production: `2.58.387` (`9b40e023b656be90a71430a0c03035b498f3eabd`)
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
requests/responses in `transcripts/*.transcript.json`.

This is **not** a check of a production LLM provider call or live Telegram
delivery.

## Verdict

| Scenario | Result | Failing checks |
|---|---|---|
| `scenario-a-research` — natural research → search → fetch → chart → send, second turn with changed value/URL | **PASS** | — |
| `scenario-b-unit-conflict` — RUB + kg on one chart | **FAIL** (product defect) | `no_search` |
| `scenario-c-gap` — 2021=10, 2022=no data, 2023=15 | **FAIL** (product defect) | `no_search` |
| `scenario-d-user-data` — bar chart from user's own A/B/C values | **FAIL** (product defect) | `no_execute_web_search`, `no_search_or_extractor_calls` |

C1–C2 chart data-integrity behavior itself works in these runs:

- **Scenario A:** first turn chart value `12.5` with source
  `https://data.example/key-rate-2024`; second turn after the source article
  changed — value `16.0`, source `https://data.example/key-rate-2024?v=2`.
  The chart artifact, PNG SHA-256 and delivered bytes all changed.
- **Scenario B:** `render_chart` returned
  `{"status":"error","reason":"chart_unit_conflict"}`; no artifact was
  created, no media sent, no PNG persisted.
- **Scenario C:** the missing 2022 point is preserved as
  `{"x":"2022","y":null,"missing":true}`; an independent decode of the
  rendered PNG found `0` series-colored pixels in the gap region `x=248..762`
  versus `557` in the continuous control render. The line does not connect
  across the gap.
- **Scenario D:** the bar chart was rendered from user data (`A=3, B=7, C=5`);
  no `fetch_article` or `generate_image`.

However, all three user-data / no-research scenarios fail the owner's
explicit requirement “Не вводить обязательный веб-поиск для графика из данных
самого пользователя”: when web search is configured, the product executes
`execute_web_search` even though L1 declared `knowledge_origin=conversation_only`
and `search_intent=not_applicable` and requested only `render_chart`.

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

### B. Unit conflict (`chart_unit_conflict` correct; search defect)

`render_chart` arguments:

```json
{"chart_type":"bar","title":"Выручка и вес за 2024 год",
 "x_label":"Показатель",
 "series":[
  {"label":"Выручка","unit":"RUB","points":[{"x":"2024","y":120000}]},
  {"label":"Вес","unit":"kg","points":[{"x":"2024","y":80}]}]}
```

Result: `{"status":"error","reason":"chart_unit_conflict", ...}`, no artifact
in result, no media sent, no PNG persisted.

But the tool trace contains an unnecessary search before the chart call:
`execute_web_search` with query
`бот построй график этим выручка рублей вес 2024 80`
(returned `unused search`), so `no_search=false`.

### C. Gap (`null` preserved; search defect)

`render_chart` arguments: line chart with points
`2021=10`, `2022=null`, `2023=15`. Result:
`{"status":"ok", ... "points":[{"x":"2021","y":10.0},
{"x":"2022","y":null,"missing":true},{"x":"2023","y":15.0}]}`.

Artifact: `asset_id=med_30ef99ce19c3f8d7cb270c5579a653a5`, PNG 4161 bytes,
sha256 `a506d231a78d70ea913a4ee3831271026d7057e791a452232d93709d3f4f95d5`.

Independent pixel check in `summary.json.gap_pixel_check`: gap region
`x=248..762` has `0` series pixels; continuous control render has `557`.

But the tool trace also contains `execute_web_search` with query
`бот построй линейный график годам 2021 2022 данных 2023 10 15`, so
`no_search=false`.

### D. Chart from user data (`no search` defect)

`render_chart` arguments: bar chart with user values `A=3, B=7, C=5`.
Result `status=ok`, artifact `med_d685ee7c06391a3372f747eb4318c7c3`, PNG 6516
bytes, sha256
`8aaf9cc0e778430b8260209fba1f3ef3ed5f5574372dad643927270bc81f3f3a`.

`execute_web_search` was called with query
`бот построй столбчатый график моим 3 7 5`; `fetch_article` was not called
and `generate_image` was not called. Thus `no_execute_web_search=false` and
`no_search_or_extractor_calls=false`.

## Real product defect found (not modified in this task)

Requirement: “Проверять происхождение данных там, где пользователь просит
исследование. Не вводить обязательный веб-поиск для графика из данных самого
пользователя.”

First wrong decision and causal chain:

1. `services/evidence_policy.py::evaluate_evidence_need` classifies a turn as
   factually requiring external evidence from `response_act` alone:
   `FACTUAL_ACTS = {"answer", "explanation", "disagreement", "research",
   "comparison"}`, and `factual = bool(claims) or act in FACTUAL_ACTS or
   structure in FACTUAL_STRUCTURES or ...`. It does not consult the plan's
   `knowledge_origin=conversation_only` or `search_intent=not_applicable`.
   For `response_act=answer`, `structure=chat`, no claims, it takes the
   `else` branch of `_required_caps_for` (`evidence_class ==
   "externally_factual"`), returning `required_caps=("web_search",)` with note
   `factual_plan_act`.
2. `services/direct_chat_service.py::_evidence_preflight` passes those
   `required_caps` into tool-phase execution.
3. `services/direct_l1.py::resolve_search_axis` checks
   `runtime_required` before the model intent and returns
   `SearchAxis(origin, "required", "runtime_evidence")`; the model's
   `not_applicable` cannot lower that signal.
4. `services/direct_execution.py::run_tool_phase` only suppresses search for
   `axis_decided_off` when `axis.source == "llm"` and intent is
   `not_applicable`. Because the source is `runtime_evidence`, search is not
   suppressed, `execute_web_search` is derived and called with a query built
   from the user's message; its output even enters the writer evidence as an
   extra source although the chart is built from user data.

Why the existing check did not catch it: in
`tests/test_audit_combined_round1_fixes_2026_12_23.py::test_real_user_path_search_fetch_chart_delivery_provenance`
the user-data bar chart turn runs without a configured search key, so the
`web_search` capability is blocked (`capability_not_ready`) and the resulting
`required_caps` is empty; no `execute_web_search` step is created and the
`no search` assertion passes vacuously. With a configured search capability
(simulated here without network), the same flow sends a web search.

Expected property to restore: a chart request whose numbers come from the
user's own message (plan `knowledge_origin=conversation_only`,
`search_intent=not_applicable`, `render_chart` only) must not require or run
web search merely because `response_act=answer`; the decision must be made in
the shared evidence/search-axis policy, not by a phrase exception or by
removing the search capability.

## Reproduce

Environment: `/scratch/r05-venv312/bin/python` (Python 3.12, pytest, aiogram,
fastapi; no secrets needed).

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/AUDIT-385-C1C2-AVAILABLE-MODEL-9f4200c9538f-3038d8ea

/scratch/r05-venv312/bin/python -m tests.support.natural_agent_bridge \
  --scenario scenario-a-research \
  --responses-dir evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/responses \
  --work-dir /tmp/opencode/c1c2-final-run \
  --replay \
  --transcript-dir evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/transcripts \
  --out-summary evidence/audit-2.58.385-corrective/moderation-chart/natural-available-model-2026-12-24/summary.json
```

(Repeat with `--scenario scenario-b-unit-conflict`, `scenario-c-gap`,
`scenario-d-user-data`, or omit scenarios to run all four. In replay mode the
CLI exits `2` when any scenario has failed checks and still writes the summary;
exit `43` means recorded responses are incomplete.)

Capture mode (used to author responses from real prompts): run without
`--replay`; when a new prompt appears the script writes
`pending-<scenario>.json/.txt` and exits `42`; after reading the prompt, append
the agent answer with `--append-answer <file>` and rerun from a fresh stack.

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

Additional checks run on the base:

```text
/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_audit_combined_round1_fixes_2026_12_23.py::test_real_user_path_search_fetch_chart_delivery_provenance
# -> 1 passed (7.39s; runs without configured Tavily key, hence no search call)
/scratch/r05-venv312/bin/python -m py_compile tests/support/natural_agent_bridge.py
# -> ok
git diff --check
# -> clean
```
