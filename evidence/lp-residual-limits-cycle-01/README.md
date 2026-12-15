# LP-RESIDUAL-LIMITS-CYCLE-01 — owner §7 residual ceilings & cycle progress

## Identity

- Task: `LP-RESIDUAL-LIMITS-CYCLE-01` (owner directive 2026-12-15 §7).
- Branch: `fix/lp-residual-limits-cycle-2026-12-15`.
- Base: `7be4b9a7291839611d56a4e301d73661c6d89872` (includes approved self-code fix).
- Product/tests candidate commit: `43028f9448193c10d5cf0dc77b388e918659d720`.
- Evidence directory commit: separate commit on the same branch (report its HEAD).
- Python: 3.12.16 (`/scratch/oc-abvenv312/bin/python`).
- Scope: owner §7 only; no version/deploy/workflow/AGENTS edits; branch published only.
- Self-code diagnostic fields/forwarding in `direct_l1` / `direct_execution` / `chat_prompts` preserved; `chat_prompts.py` unchanged and prompt audit passes.

## What changed

- `services/direct_l1.py`: removed artificial truncation/caps from free-task goal, `final_goal`, external claims (count and fields), future-intent goal, open vocabulary fields (`tone`, unknown `response_act`, `clarification_target`) and capability identifiers; removed dead `CAPABILITIES_MAX`; removed arbitrary free-task `day_offset` ±3660 product ceiling while preserving strict integer and real calendar resolution; kept physical/platform/tool bounds (Telegram 4096, clock components, opaque references, diagnostic source-reader contract).
- `services/mca_intents.py`, `services/initiative_observer.py`, `services/direct_chat_service.py`: removed residual 200-char goal/reason/rationale truncation; R17 secret masking and whitespace normalization remain.
- `services/direct_execution.py`: replaced signature-only `seen_fps` stop with outcome-identity/progress detection; repeated idempotent calls probe changed state/new data and continue; genuine identical no-progress loops stop safely; non-idempotent external effects, terminal/retry policy, transient retries and explicit operator `same_call` policy preserved.

## Constant/limit audit table

| Symbol / path | Active use before | Classification | Decision / proof |
|---|---|---|---|
| `FREE_TASK_GOAL_MAX=200` (`direct_l1.normalize_free_task`) | active truncation of `free_task.goal` | confirmed artificial | removed constant and slice; test raw L1 JSON long >300 -> full goal -> `free_tasks.submit_plan` -> durable `loop` step -> runner executor receives full goal |
| `FINAL_GOAL_MAX=200` (`direct_l1.normalize_l1_plan` `final_goal`) | active truncation to 200 | confirmed artificial | removed constant and slice; test 500+tail preserved to `L2` plan block |
| `FREE_TASK_DAY_RANGE=3660` (`normalize_free_task` `day_offset`) | active ±3660-day product ceiling | confirmed artificial | removed bound; strict int remains; actual date validity enforced by `free_tasks.resolve_due`/`chat_clock`; test day_offset 3661 resolves exact calendar date; `True` still rejected |
| `CAPABILITIES_MAX=8` (`direct_l1`) | defined only; not enforced in active parser | dead constant | removed; test 12 capabilities preserved in plan and `free_task`; removed 40-char cap on capability names via `_normalize_word` (normalized full identifiers) |
| `EXTERNAL_CLAIMS_MAX=4`, `EXTERNAL_CLAIM_FIELD_MAX=120`, `version/date/metric[:40]` (`_parse_external_claims`) | active list cap and field truncation | confirmed artificial | removed constants/slices; test 7 claims with long fields preserved through `evidence_policy.classify_claims` |
| `FUTURE_INTENT_GOAL_MAX=200` (`direct_l1.normalize_l1_plan`), `mca_intents.GOAL_MAX_CHARS/REASON_MAX_CHARS`, observer/direct-chat rationale `[:200]` | active truncation of future-intent goal/reason and rationale context | confirmed artificial | removed code caps/slices; `mca_intents.canon_text` still sanitizes secrets and normalizes whitespace; tests long future-intent parse and durable intent full goal + secret masking |
| `TONE_MAX=24`, `RESPONSE_ACT_MAX=32`, `CLARIFY_TARGET_MAX=64` (`direct_l1`) | active clipping of open-vocabulary model fields | confirmed artificial | removed constants/slices; open values normalized full; test long response_act/tone/clarification target preserved |
| `DiagnosticResearch`: `query[:500]`, `search_terms[:200]`, `repo/path/ref/url` caps | active diagnostic input normalization | required kept (self-code/tool contract) | preserved fields/forwarding; matches `source_reader` tool input bounds (`query[:500]`, search terms 200); self-code tests pass |
| `SERVICE_DESCRIPTION_MAX=4096` | active service description clip | required kept | Telegram single-message physical ceiling |
| `CANCEL_TARGET_REF_MAX=128` | active validation of opaque order/directive id | required kept | formal identifier rejection (not truncation); prevents binding a different reference |
| `FREE_TASK_INTERVAL_MIN_SECONDS=1`, hour `0..23`, minute `0..59` | active validation | required kept | real interval/clock physical validity and scheduler/resource protection |
| L1 context/window/clip limits, model output/capacity limits, moderation/shop schema bounds | active | required kept | model/context/Telegram/provider/schema/resource protections; untouched |
| Adaptive `seen_fps` signature cycle stop (`direct_execution.run_adaptive_chain`) | stopped any repeated tool+args before dispatch | confirmed defect | removed; now compares actual outcome identity + global progress sequence; repeated idempotent call is dispatched once to observe state change/new data, continues when outcome/new data or intervening progress changes; identical no-progress repeat stops `cycle_detected`; alternating identical results stop; no fixed call-count cap added |

## Cycle/idempotency evidence

- Repeated same args after external state change (budgets OFF, budgets ON default, and budget resolver fallback): 2 dispatches, `finish`.
- Repeated same args after another action changes state or yields new data: continues (3 dispatches, `finish`).
- Repeated same args after other progress with same result: continues.
- True identical repeat and alternating identical A/B loop: stop safely (`cycle_detected`, <=4 dispatches, no hang).
- Non-idempotent external effect (`generate_image` success) repeated: only 1 dispatch; `side_effect` guard preserved.
- Terminal failure repeat: 1 dispatch, safe stop. Transient timeout retry: 3 dispatches (initial + configured 2 retries), bounded stop.
- Explicit operator `MCA_TOOL_MAX_SAME_CALL=1` with budgets ON still blocks repeat (1 dispatch).
- Existing `ToolResult`/`_reuse_reason` side-effect and retry contract reused; no new cycle subsystem.

## Checks (actual results)

- RED before implementation: new deterministic test file failed on old code (10 failed / 4 passed in the initial run; residual cap/goal/cycle assertions failed as expected).
- GREEN candidate: `pytest` targeted/broad suite **1228 passed, 1 warning** (`pytest-targeted.log`), including new tests, direct_l1, direct_execution, direct chat, free-task/managed directives, action runtime, prompt migrations/audit, self-code tests, limit/cycle tests.
- `compileall` services/handlers/config/web/tools/new test: exit 0 (`compileall.exit`).
- Prompt audit (`test_evol018_prompt_audit.py`) passed; `chat_prompts.py` untouched; `git diff` only expected files.

## Gaps / boundaries

- Deterministic unit/integration simulation only; no real model or Telegram live E2E performed in this task (not required by owner §7; no deploy/version edits requested).
- Active L1 historical prompt canon still contains model-facing wording «максимум 200 символов» for the optional `future_intent` label; prompt canon was not edited (prompt migration/seal scope; prompt audit required unchanged bytes). Runtime parsers/storage no longer truncate longer values.
- `source_reader` keeps its own tool input bounds (`query[:500]`, search terms 200), matching the preserved diagnostic L1 bounds; these were not removed to preserve the self-code tool contract.
- Broader unrelated probe failures (files/modules untouched by this diff, observed separately): prompt factory-set pin, prompt field audit synthesizer surface, action-policy read_source_code target review list, tool-loop continuation text expectation, old direct fallback/concurrency/context fixtures, mca09 block E nostalgia/initiative gate fixtures, and two prompt-canon schema assertions in `test_direct_l1_l1d_contract` (also recorded as base failures in `evidence/shop-universal-self-code-read-01/checks/pytest-known-base-failures-base.log`). None are in the changed files or changed contracts.
