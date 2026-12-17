# LP-RESIDUAL-LIMITS-CYCLE-01 — owner §7 residual ceilings & cycle progress

## Identity

- Task: `LP-RESIDUAL-LIMITS-CYCLE-01` (owner directive 2026-12-15 §7 + follow-up on active prompt cap wording).
- Branch: `fix/lp-residual-limits-cycle-2026-12-15`.
- Base: `7be4b9a7291839611d56a4e301d73661c6d89872` (includes approved self-code fix).
- Candidate commit (code + tests): `e114ffe97a255c9a0f4f0c630134fa7845bf58d3`.
- Previous candidate commit: `43028f9448193c10d5cf0dc77b388e918659d720` (ancestor).
- Evidence HEAD: commit adding/updating this directory on the same branch.
- Python: 3.12.16 (`/scratch/oc-abvenv312/bin/python`).
- Scope: owner §7 only; no version/deploy/workflow/AGENTS edits; branch published only.
- Self-code diagnostic fields/forwarding preserved; `chat_prompts.py` functional schema updated per follow-up; owner-authored Core/Expression/Style untouched; prompt audit pins consistent.

## What changed

- `services/direct_l1.py`: removed artificial truncation/caps from free-task goal, `final_goal`, external claims (count and fields), future-intent goal, open vocabulary fields (`tone`, unknown `response_act`, `clarification_target`) and capability identifiers; removed dead `CAPABILITIES_MAX`; removed arbitrary free-task `day_offset` ±3660 product ceiling while preserving strict integer and real calendar resolution; kept physical/platform/tool bounds.
- `services/mca_intents.py`, `services/initiative_observer.py`, `services/direct_chat_service.py`: removed residual 200-char goal/reason/rationale truncation; R17 secret masking and whitespace normalization remain.
- `services/direct_execution.py`: replaced signature-only `seen_fps` stop with outcome-identity/progress detection; repeated idempotent calls probe changed state/new data and continue; genuine identical no-progress loops stop safely; non-idempotent external effects, terminal/retry policy, transient retries and explicit operator `same_call` policy preserved.
- Follow-up: active functional L1 schema wording no longer keeps an artificial cap after runtime caps were removed:
  - `future_intent.goal` placeholder now describes semantic content (`что именно нужно вернуться обсудить или сделать позже`), no `200 символов` / short-goal wording;
  - `final_goal` no longer says «одной короткой фразой»;
  - `response_act`/`tone` open-vocabulary phrase no longer says «короткими понятиями»;
  - `free_task` addendum says «цель поручения (что нужно сделать или получить)» instead of «короткая цель»;
  - observer eval prompt no longer says goal/rationale «до 200 символов»;
  - frozen historical `PREV_*` snapshots (including lines 789/855) and historical fixture `tests/fixtures/soul1/direct-runtime-assembly-asap2.txt` remain byte-identical; active canon is a new revision built by a deterministic transformation with new snapshot `PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01`, forward migration step and rollback head;
  - prompt registry: active L1 label `l1-planner-residual-limits-01` / seal `5c9dee8a084a`; observer label `initiative-observer-goal-no-cap` / seal `3e4cb0c53d09`; `FACTORY_SET_SHA256_12 = 1ade908a92cc`; prompt audit counts 398 files / 96 candidates / 94 code_source / 2 allowlist / 0 outside.

## Constant/limit audit table

| Symbol / path | Active use before | Classification | Decision / proof |
|---|---|---|---|
| `FREE_TASK_GOAL_MAX=200` (`direct_l1.normalize_free_task`) | active truncation of `free_task.goal` | confirmed artificial | removed constant and slice; test raw L1 JSON long >300 -> full goal -> `free_tasks.submit_plan` -> durable `loop` step -> runner executor receives full goal |
| `FINAL_GOAL_MAX=200` (`direct_l1.normalize_l1_plan` `final_goal`) | active truncation to 200 | confirmed artificial | removed constant and slice; test 500+tail preserved to `L2` plan block; active prompt wording no longer says short phrase |
| `FREE_TASK_DAY_RANGE=3660` (`normalize_free_task` `day_offset`) | active ±3660-day product ceiling | confirmed artificial | removed bound; strict int remains; actual date validity enforced by `free_tasks.resolve_due`/`chat_clock`; test day_offset 3661 resolves exact calendar date; `True` still rejected |
| `CAPABILITIES_MAX=8` (`direct_l1`) | defined only; not enforced in active parser | dead constant | removed; test 12 capabilities preserved in plan and `free_task`; removed 40-char cap on capability names via `_normalize_word` |
| `EXTERNAL_CLAIMS_MAX=4`, `EXTERNAL_CLAIM_FIELD_MAX=120`, `version/date/metric[:40]` (`_parse_external_claims`) | active list cap and field truncation | confirmed artificial | removed constants/slices; test 7 claims with long fields preserved through `evidence_policy.classify_claims` |
| `FUTURE_INTENT_GOAL_MAX=200`, `mca_intents.GOAL_MAX_CHARS/REASON_MAX_CHARS`, observer/direct-chat rationale `[:200]`, active L1 prompt 200-char restriction | active truncation and prompt-level cap wording | confirmed artificial | removed code caps/slices and active prompt wording; `canon_text` still sanitizes secrets/normalizes whitespace; frozen historical snapshots remain; tests long future-intent parse/durable stored goal + secret masking + active prompt absence assertions |
| `TONE_MAX=24`, `RESPONSE_ACT_MAX=32`, `CLARIFY_TARGET_MAX=64` (`direct_l1`), prompt «короткими понятиями» | active clipping and prompt wording | confirmed artificial | removed constants/slices/prompt wording; open values normalized full; test long response_act/tone/clarification target preserved |
| `DiagnosticResearch`: `query[:500]`, `search_terms[:200]`, `repo/path/ref/url` caps | active diagnostic input normalization | required kept (self-code/tool contract) | preserved fields/forwarding; matches `source_reader` tool input bounds (`query[:500]`, terms 200); self-code tests pass |
| `SERVICE_DESCRIPTION_MAX=4096` | active service description clip | required kept | Telegram single-message physical ceiling |
| `CANCEL_TARGET_REF_MAX=128` | active validation of opaque order/directive id | required kept | formal identifier rejection (not truncation); prevents binding a different reference |
| `FREE_TASK_INTERVAL_MIN_SECONDS=1`, hour `0..23`, minute `0..59` | active validation | required kept | real interval/clock physical validity and scheduler/resource protection |
| L1 context/window/clip limits, model output/capacity limits, moderation/shop schema bounds | active | required kept | model/context/Telegram/provider/schema/resource protections; untouched |
| Adaptive `seen_fps` signature cycle stop (`direct_execution.run_adaptive_chain`) | stopped any repeated tool+args before dispatch | confirmed defect | removed; outcome identity + progress sequence; repeated idempotent call probes changed state/new data; genuine no-progress repeat stops `cycle_detected`; no fixed call-count cap added |

## Cycle/idempotency evidence

- Repeated same args after external state change (budgets OFF, budgets ON default, budget resolver fallback): 2 dispatches, `finish`.
- Repeated same args after another action changes state/new data: continues (3 dispatches, `finish`); after other progress with same result continues.
- True identical repeat and alternating identical A/B loop stop safely; non-idempotent external effect only 1 dispatch; terminal failure 1 dispatch; transient timeout retry 3 dispatches (initial + 2), explicit `MCA_TOOL_MAX_SAME_CALL=1` still blocks.

## Checks (actual results)

- RED before implementation: new deterministic test file failed on old code (10 failed / 4 passed initially; residual caps/goal/cycle assertions).
- GREEN candidate final suite: **1297 passed, 2 failed, 1 warning** (`pytest-targeted.log`); the 2 failures are pre-existing/unrelated, untouched modules: `test_direct_chat.py::TestChatLock::test_lock_wait_timeout_sends_busy_phrase` (known flaky base lock-timeout fixture) and `test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest` (capability description contains `summary/recap`, capability_catalog untouched).
- Prompt-specific verification: prompt audit passed (`96/94/2/0`, seals/factory fingerprint match), all updated prompt migration/rollback/label/hash tests passed, historical golden P4 parity test `test_p4_l1_planner_system_matches_recorded_dump` passed.
- `compileall` services/handlers/config/web/tools/new test: exit 0 (`compileall.exit`).
- `prompt-audit.json` records active/previous SHA, labels, seals and absence of cap wording in active prompt.

## Gaps / boundaries

- Deterministic unit/integration simulation only; no real model/Telegram live E2E (not required by owner §7; no deploy/version edits).
- Frozen historical prompt snapshots (including `chat_prompts.py` lines 789/855) and historical fixture `tests/fixtures/soul1/direct-runtime-assembly-asap2.txt` intentionally retain old wording for migration/rollback provenance and golden-dump hashing; runtime active prompt is transformed and tested to contain no artificial goal-length wording.
- `source_reader` keeps its own tool input bounds (`query[:500]`, search terms 200) matching preserved diagnostic L1 bounds.
- Broader unrelated probe failures (untouched modules/tests) recorded in `unrelated-probe-failures.txt`; none belong to changed contracts.
