# ACTION-RUNTIME-01 + ACTION-RUNTIME-COMPOSITION-01 — slice plan

Status: planning artifact only. No product code, no queue/checkpoint edits in this file.
Prepared: 2026-12-01.
Parent: `EPIC-LIVING-PERSONALITY` v0.6 §5–6, §9, §10, §15 (owner source, read-only).
Owner supplement: `plans/current_task.md` line 16511 → EOF, SHA256 `D25DD71C3AC62C24979AF0F3473E1097EDBD7B74C55469864D7B14BE7C13CEB8`; binding owner input `plans/owner_inputs/2026-11-30-action-runtime-composition.md`; integration supplement `plans/features/epic-living-personality/action-runtime-composition.md` (anchors there are 2.58.276; this plan re-verifies on 2.58.283).
Existing conflict rules for §§11–13 (memory/sources): `plans/features/epic-living-personality/plan-sections-11-12.md` — reused, not duplicated: no second memory system, no second search pipeline, no second classifier, social/memory slices own their own files.

Code baseline read-only: worktree `…\release-2-58-283-lp11c-e33cb5125c40-1387cb1f`, commit `52a3ecfca`, release **2.58.283** (clean tree). All `file:line` anchors below are from that baseline.

---

## 1. What the canonical runtime actually is (no `execution_graph.py` exists)

`services/execution_graph.py` is absent on 2.58.283. The owner's "ExecutionGraph or its canonical equivalent" maps to **five existing things**, and the whole plan is built on extending them:

| Role in the owner's §2 contour | Actual canonical component on 2.58.283 | Anchor |
|---|---|---|
| Action Runtime / executor (bind → authorize → dispatch → typed result) | `tool_loop.chat_with_tools` — the single tool executor: static plan path + adaptive model tool rounds | `services/tool_loop.py:1695`, plan execution `2010-2188`, model-round dispatch `2378-2600` |
| Plan representation + DAG | `normalize_tool_plan` (step_id/tool/arguments/depends_on/failure_policy) + `_topo_order` (Kahn) | `services/tool_loop.py:1438`, `:1484` |
| Single dispatch / typed result carrier | `ToolRouter.dispatch(name, arguments, ctx) -> str` + per-call out-of-band signal + envelope | `services/tool_router.py:2216`; `services/tool_result.py:38-44, 102-111, 188-232, 484, 596` |
| Run state, inspection "Что бот видел" | `execution_graph_source` (`RunSnapshotStore`, `record_run`, `record_agentic_event`, `planned_nodes_from_plan`, `planned_vs_actual`, `build_graph`) — a **view/store**, not an executor | `services/execution_graph_source.py:209, 391, 492, 928, 1123, 1737`; events `services/agentic_events.py:338`; read model `web/api/analytics.py:31, 246, 357` |
| Durable work + reconciliation | `TaskSupervisor.run` / `TaskJobStore` over `task_jobs` (payload, result_ref, fencing_token, generation, heartbeat); run records `mca_pipeline_runs`; media jobs `media_execution` (`begin/save/finish/recover_media_jobs`) | `services/task_supervisor.py:150, 188, 553`; `services/database.py:205` (task_jobs), `:537` (pipeline_runs); `services/media_execution.py:626, 690, 713, 749` |
| Money / idempotency | `worker_budget.reserve_image/commit_image/release_image` (`image_reservations`, idem key) — one debit per logical action | `services/worker_budget.py:662, 805, 824`; key builder `services/image_generation.py:547`; lifecycle `:1984, 2095` |
| Delivery + receipt | `telegram_send` (pre-check sanitize), `mca_intents.SendRecheck`, bot output ledger `mca_bot_outputs` | `services/telegram_send.py:132-159`; `services/mca_intents.py:551`; `services/bot_output_ledger.py:80`; `services/database.py:890` |
| Capability truth | `capability_registry` statuses, per-chat hot values, outcome cooldown | `services/capability_registry.py:43-49, 216, 801` |
| Intent / ingress | L1 plan + deterministic intent prepass; explicit image command fast path | `services/direct_l1.py`; `services/direct_capabilities.py:419, 461, 472`; `services/direct_chat_service.py:16142, 16294, 6180, 6605` |

**Decision D1 (recorded, no owner gate).** No new dispatcher, executor, plan language, queue or run table is created. "ExecutionGraph" work lands in `execution_graph_source` (view) and in the existing durable tables (`task_jobs`, `mca_pipeline_runs`). `ToolRouter.dispatch` keeps its `str` contract; a second return channel is the already-existing per-call signal (`tool_result.set_signal/take_signal`, `services/tool_result.py:217-232`) plus additive envelope keys, so factcheck/checkup callers (`services/factcheck_service.py:3990`, `services/checkup_service.py:719`) stay byte-compatible.

---

## 2. The five real seams and the minimal change at each

### 2.1 Typed result transfer
- Today: steps exchange nothing; `depends_on` only orders (`services/tool_loop.py:1479-1480, 1493`), dispatch is called with the raw `step["arguments"]` (`:2018, 2092`). Invalid dependency ids are dropped silently (`:1477-1480`); cycles are dropped silently (`:1498-1499`).
- Seam: per-call signal already carries non-visible structured data (`usage`, `status`, `error_code`, `retryable` — `services/tool_result.py:217-232`, consumed at `services/tool_loop.py:2099`), and the envelope already has `evidence_refs`/`external_operation_id`/`data` (`services/tool_result.py:108-111`).
- Minimal change: publish `typed_outputs` in that signal (`{"text"|"media"|"artifact"|"evidence"|"message"}` with server-issued ids), add `artifact_refs`/`delivery_refs`/`provenance` to `CANONICAL_ENVELOPE_KEYS`, and resolve step arguments from an explicit `bind` map. No new id registry: `MediaRef` = existing `asset_id` (`services/database.py:1589`), `MessageRef` = `(chat_id, message_id)`, `DeliveryReceipt` = `mca_bot_outputs.output_id` + `tg_message_id`.

### 2.2 Artifact creation vs delivery
- Today: `generate_image` produces **and** sends in one handler (`services/tool_router.py:7804-7930` → `image_generation.generate_and_send`), with delivery inside `generate_and_send` (`services/image_generation.py:2219-2244`). `edit_image` already has two phases but both inside one handler: provider call `:8119`, download of source `:8080`, then `telegram_send.send_photo` `:8155`. No artifact survives, no delivery receipt is written for media, and `image_paths=[src_path]` (`:8120`) accepts exactly one image.
- Seam: `media_execution.ImageProviderAdapter.submit_edit` already takes `image_paths` = base + references (`services/media_execution.py:374-392`), and `image_capabilities` already exposes `max_input_images`/`references_available()` (`services/image_capabilities.py:215-250`). `mca_media_assets` is a generic deterministic-id asset store (`services/database.py:5297-5335`) and `mca_bot_outputs` is the durable delivery ledger (`services/bot_output_ledger.py:80`).
- Minimal change: extract `produce_artifact` / `deliver_artifact` inside the existing image services; `generate_and_send` becomes a thin wrapper (single-request path unchanged, one debit), handlers publish `MediaRef`/`ArtifactRef`, delivery writes a receipt. Artifact identity reuses `mca_media_assets` (`message_key="artifact:<run_id>:<action_id>"`, `asset_kind ∈ {generated, edited}`), bytes persisted on disk with the existing cover-artifact pattern (`services/cover_style_jobs.py:457-486`) — **no new table**.

### 2.3 Dynamic plan adaptation
- Today: adaptation exists twice and differently — deterministic plan built once from the query (`response_extent.build_tool_plan`, `services/response_extent.py:752`; wired at `services/direct_chat_service.py:7394-7409`) and executed strictly in topo order; and the model tool loop (`services/tool_loop.py:2192-2600`) which is already incremental. Failure of a `required` step only appends a limitation (`:2140-2150`) and the dependent step still runs with unchanged arguments.
- Minimal change: (a) `required` failure blocks only its transitive dependents; independent branches keep results; (b) bindings are resolved from actual outputs, so a step whose required input has no typed output is not executed; (c) no replan call per node — the model tool rounds remain the adaptive planner. No new LLM stage, no step/token/time cap.

### 2.4 Server authorization of sensitive actions
- Today: `ToolRouter.dispatch` is the single choke point and already does pre-exec policy (`_diagnostic_guard`, `services/tool_router.py:2256`) and post-exec projection (`_diagnostic_output`, `:2279`); per-module gates live in handlers (`resolve_module_enabled`), chat scope is checked for `edit_image` (`:8038-8040`), and `capability_registry.resolve` is the availability truth.
- Minimal change: capability metadata gains `auth_class`, `side_effect`, `output_types`, `idempotent`, `retryable`; `dispatch` consults it once before the handler using **only** `ctx`-trusted ids (`chat_id`, `user_id`, `media_target_message_id`, `correlation_id` — `services/tool_router.py:2050-2125`), never model-supplied `chat_id`/role/price. No second policy engine, no new ACL store.
- Boundary that must not move: tool outputs, OCR, web text, memory and purchased Core remain data (`§5.5`); they never set grants.

### 2.5 Reconciliation / cancellation
- Today: image debit is already reconciled by idem key (`services/image_generation.py:1984-2052`) with `commit(delivery_failed=…)` vs `release` (`:2095-2114`); `task_jobs` has fencing/generation/heartbeat; `media_execution.recover_media_jobs` exists; pre-send recheck exists (`SendRecheck`).
- Minimal change: make the produce→deliver pair a durable action with `run_id`/`action_id`/idempotency key, re-check `SendRecheck` + `resolve_module_enabled` + chat scope immediately before the send, and on restart re-deliver **the same artifact** (never regenerate). Cancel path checks a run generation token before send; revoked runs do not deliver.

---

## 3. Slices

Six slices. Each is independently testable against fixtures/controlled providers; nothing in them requires the owner.

### AR-C1 — ACTION-CONTRACT (typed refs, envelope, capability metadata, dispatch authorize hook)
- Source refs: §3 (16549–16568), §4 (16572–16580), §9 (16621–16625) of the owner supplement.
- Files owned: `services/action_runtime.py` (**new**: ref dataclasses `MessageRef/UserRef/MediaRef/ArtifactRef/EvidenceRef/DeliveryReceipt`, `TypedOutputs`, `publish_outputs(ctx, …)`, `take_outputs(ctx)`, ref validation/serialization, bind deny-list), `services/tool_result.py` (additive keys only), `services/tool_router.py` (**only** `ToolContext.__init__` additive trusted fields + the `dispatch` authorize-hook call site), `services/capability_registry.py` (additive metadata on `CapabilityState`/`resolve`), `tests/test_action_runtime_contract.py`, `tests/test_tool_schemas.py` (shape assertions).
- Contracts: `ToolResult` envelope = `action_id, status, typed_outputs, artifact_refs, evidence_refs, error, retryable, external_operation_id, delivery_refs, provenance`; refs carry `chat_scope`, `kind`, `origin`, `revision`, `producer`, `expires_at`, `sha256?`. Legacy envelope keys (`services/tool_result.py:102-106`) untouched.
- Deps: none.
- Acceptance (finite): ref round-trip + reject of cross-chat/foreign/expired refs; bind deny-list rejects `authorization*`, `target.chat_id` overrides, price/grant paths; legacy envelope key set preserved (OFF-parity test); capability metadata truth table for `image_generation`/`image_edit`/`web_search` (ready/disabled/unsupported/unknown) built from registry, not keys; `dispatch` behavior byte-identical when the hook is a no-op (all 18 canon tools swept — `services/tool_schemas.py:1227-1248`); no new imports of shell/SQL/HTTP.

### AR-C2 — PLAN-BINDING (typed dependency execution, required/optional, cycle/type errors)
- Source refs: §4 binding example (16578), §5 (16586–16588), COMP-09/10/11.
- Files owned: `services/tool_loop.py` (plan normalization v2 + binding resolution + required-blocking + no silent drop), `services/action_runtime.py` (only the binding function added by C1 is extended), `tests/test_action_runtime_plan.py`, `tests/test_mca23_phase2.py` (intentional updates where required-blocking changes expected limitations).
- Contracts: step gains optional `bind: {arg_path: {from_step, output, type}}`; `invalid_dependency`, `type_mismatch`, `missing_output`, `cycle` are explicit reasons in the limitation/typed result, never a dropped step or an empty-string argument; `required` failure blocks only transitive dependents; ordering-only deps unchanged.
- Deps: AR-C1.
- Acceptance: fixture plan with independent branches + chain: correct binding of text and media outputs; a `required` failure stops only its subgraph and independent results are preserved; unknown dep / wrong type / cycle / missing output → dependent step not dispatched (router stub records zero calls) with a reason code; unknown tool still discarded as today (tool_loop.py:1459); no step cap introduced (a 25-step fixture plan executes fully); `tool_plan=None` fast path byte-parity (`tests/test_mca23_phase2.py` + one direct-chat smoke assertion); no new LLM call counted in the loop (`llm.generate_chat` call count unchanged for the same plan).

### AR-C3 — MEDIA-PRODUCE-DELIVER (artifact vs delivery, references, no double debit)
- Source refs: §4 (16572–16580), COMP-02/03/04/13/14/17.
- Files owned: `services/image_generation.py` (`produce_artifact`/deliver split; `generate_and_send` becomes wrapper), `services/tool_router.py` (**only** `_generate_image`/`_edit_image` method bodies + their helpers), `services/tool_schemas.py` (`edit_image` gains optional `references: [MessageRef]`; canon stays 18), `services/telegram_send.py` (media send returns `message_id`), `services/bot_output_ledger.py` (media receipt with `content_ref="artifact:<asset_id>"`), `tests/test_action_runtime_media.py`, `tests/test_unified_image_request_round1026.py` + `tests/test_asap5_image_admin.py` (regression).
- Deps: AR-C1.
- Acceptance: reply-photo → `MediaRef` of the original asset → observation prompt → provider receives the original bytes (`submit_edit` base path, `services/media_execution.py:381-385`) → `ArtifactRef` exists before any send → exactly one Telegram send → receipt with real `tg_message_id`; album/two images → base + 1..N references with stable ids (no "first file wins", `media_readiness.resolve_target_media` `:519`); earlier message / earlier bot media resolves by `(chat_id, message_id)` with no foreign-chat accept; provider without reference support (`image_capabilities` FALSE) → honest `unsupported`, never text-to-image presented as edit; send failure → artifact retained and reason `delivery_unknown`, provider not called twice; quota exhausted → reservation released, honest `budget`/`shared_budget`/`freq_limit` outcome, no debit; **double-debit guard**: one `_reserve_or_consume` and exactly one `commit`/`release` per logical action (assert on `image_reservations` rows in fixture PG).
- E2E (Telegram «Тестовая», `config/test_environment.py::TEST_CHAT_ID`): reply-to-photo stylization request → one photo message, correct reply target, no duplicate message; two-image album → both referenced (observable artifact metadata in inspector/evidence log).
- Non-goals/risks: no new image provider/tool; `cover_style_edit` stays the single edit implementation; MEME-IMAGE-ONLY (delivered image is the single outgoing message for a pure image turn) preserved.

### AR-C4 — RECONCILIATION-CANCEL (restart, uncertain send, revocation, resume)
- Source refs: §8 (16615–16619), COMP-12/14/15/16/17/21/22.
- Files owned: `services/direct_chat_service.py` (**only** the pending-run/completion region around `_resume_intent` `:5924` and the media completion branch `:8030`), `services/task_supervisor.py` (additive recovery helpers over existing `recover_stale`/fencing), `services/worker_budget.py` (additive read-only reconciliation query for reserved-without-commit), `services/mca_intents.py` (call `SendRecheck` before the new deliver step — no logic change), `tests/test_action_runtime_reconciliation.py`, `tests/test_mca11_tool_result_round1028.py` (regression).
- Deps: AR-C2, AR-C3.
- Acceptance: kill-and-restart between produce and deliver (sqlite fixture + `task_jobs` rows) → same artifact re-delivered once, zero extra provider calls, zero extra debit; restart after send but before ledger write → reconciliation by correlation/idem key, one message, one debit; replay of the same update → no second send and no second debit; duplicate/unknown Telegram outcome → `delivery_unknown`, never auto-treated as failure to justify regeneration; cancel/revoke before send → nothing delivered, run marked cancelled, artifact marked not-delivered; clarification resumes the run owned by the same `(chat, actor, run)` and a stranger's reply does not touch it (`_claim_resume_intent` path); long run does not block a second ordinary turn (concurrent turn completes while the first run's durable row is `running`).
- Risks: `direct_chat_service.py` is a contended single-writer file (see §5).

### AR-C5 — AUTHORIZATION-BOUNDARY (origin/actor/scope, composite after explicit command, paid boundary)
- Source refs: §7 (16605–16611), §5.4/5.5 (15810–15832), COMP-05/18/19/20.
- Files owned: `services/direct_capabilities.py` (inventory + one generalized capability→tool mapping; **no new intent regex families**), `services/action_policy.py` (**new**, thin: authorization class tables keyed by capability id + origin class, consumed by C1's dispatch hook), `services/image_generation.py` (**only** the pre-gate block builder `maybe_handle_keyword`, line 2252 — composite continuation), `tests/test_action_runtime_authorization.py`.
- Deps: AR-C1 (hook + metadata). Parallel with C2/C3.
- Acceptance: forged model-side `chat_id`/role/`authorized=true`/price in tool arguments changes nothing (decision derived from ctx only); cross-chat media/target refs rejected (COMP-18); injection fixtures from OCR/web/memory/tool output/purchased Core create no payment, no moderation, no new right, no external send (COMP-19); ordinary multi-step chain is not priced and no paid directive is created via autonomous/ordinary/legacy path (COMP-20); explicit image command **plus** another explicit step keeps the other step (COMP-05) while a pure image command still sends only the image (no regression of the owner rule); no owner Core/L1/Writer prompt text is edited — only schema/tool-description text if needed.
- E2E («Тестовая»): reply with a callback-shaped forged payload / target of the other chat → rejected with an honest refusal, chat unaffected.

### AR-C6 — OBSERVABILITY + E2E CLOSURE (inspector, call-site census, regression suite)
- Source refs: §9 (16621–16625), COMP-01/06/07/08/24/25/26, §15 (16180–16229).
- Files owned: `services/execution_graph_source.py` (action steps in planned/actual, additive), `services/agentic_events.py` (event names for produce/deliver/bind-skip), `web/api/analytics.py` (read model), `web/app.js` (**only** the inspector block), `tests/test_action_runtime_e2e.py`, `plans/features/epic-living-personality/evidence/action-runtime-composition-*.md`.
- Deps: AR-C2, AR-C3, AR-C4, AR-C5.
- Acceptance: inspector shows `goal → plan/revisions → actions → resolved inputs/provenance → outcome → delivery receipt`, chosen models/providers, policy decisions and reasons, with no raw secrets, no private bytes, no full prompt history; no new public technical message; a registered fake capability composes with an existing one without any new handler (COMP-23 verified at C1 level, demonstrated here end-to-end); native tool calling and structured-output/fallback path both go through the same validation/executor (COMP-24, `_fb_adapter` path at `services/direct_chat_service.py:7436`); census evidence lists every real call site (ordinary direct, initiative, image commands, media callbacks, scheduler, legacy fast tracks, factcheck, memory/research, delivery, admin, paid) with what it now uses; ordinary/no-op parity: story/search/memory/factcheck/media/initiative regression suite green, zero new artificial limits or hidden OFF/SHADOW (COMP-26, COMP-01).
- E2E: voice → transcription → external claim check → short reply with evidence (COMP-07); archive search → select → transform → deliver (COMP-08); a new primitive order not present in any dev scenario (COMP-06) executed on the test chat; all in «Тестовая», no owner involvement.

---

## 4. Real dependency graph and parallel waves

```
AR-C1 ──┬── AR-C2 ──┐
        ├── AR-C3 ──┼── AR-C4 ── AR-C6
        └── AR-C5 ──┘              (C5 also blocks nothing)
```

| Wave | Slices running in parallel | Why safe |
|---|---|---|
| 1 | C1 | Only slice touching the shared contract + `dispatch` hook. |
| 2 | C2 ∥ C3 ∥ C5 | `C2` owns `tool_loop.py`; `C3` owns image/telegram/ledger + the two media handlers in `tool_router.py`; `C5` owns `direct_capabilities.py` + new `action_policy.py`. No shared file. |
| 3 | C4 | Needs C2 semantics + C3 artifacts; owns `direct_chat_service.py` region, `task_supervisor.py`, `worker_budget.py`, `mca_intents.py`. |
| 4 | C6 | Needs all; owns inspector/analytics/`web/app.js` + E2E. |

**Single-writer resources (serialize, do not parallelize):**
- `services/tool_router.py` — C1 (dispatch/ToolContext) then C3 (media handlers). Never two writers at once.
- `services/direct_chat_service.py` — C4 only; serialize behind any live writer of that file (VMQ-ONTO-01 residual scope per `plan-sections-11-12.md` §5). Put C4's edits in the two named regions only.
- `web/app.js` — C6 only; serialize behind MOD-ACL-UX-01 / WEB-SEARCH-QUALITY-01 W6 UI.
- `services/tool_schemas.py` — C3 only; append-only, optional property, canon stays 18.
- `services/image_generation.py` — C3 (split) then C5 (pre-gate block only). Sequential, not parallel.
- Owner Core/L1/Writer prompt texts: **nobody** edits them in any slice; tool descriptions/enums are schema text, not persona prompts.

---

## 5. COMP-01…COMP-26 → slice map (one primary slice + cross-check)

| ID | Primary | Cross-check | Concrete check |
|---|---|---|---|
| COMP-01 | C2 | C6 | Loop call-count parity for reply/silence/react; `tool_plan=None` fast path unchanged; regression suite |
| COMP-02 | C3 | C4 | Reply-photo → original `MediaRef` → provider gets original bytes → artifact → one reply with real `tg_message_id` |
| COMP-03 | C3 | — | Album/two images → independent refs, explicit base/reference roles, no first-file substitution |
| COMP-04 | C3 | C5 | Earlier message and earlier bot media resolve within the same chat only |
| COMP-05 | C5 | C2 | Explicit image command + second explicit step keeps the second step; pure command keeps single-image turn |
| COMP-06 | C2 | C6 | Fixture/E2E: novel order of existing primitives, no scenario handler added |
| COMP-07 | C6 | C2 | Voice → `transcribe_video` → `fact_check` via bound `claim` → short reply with evidence |
| COMP-08 | C3 | C6 | History search → select message/artifacts → `edit_image` on resolved ref → delivery |
| COMP-09 | C2 | — | Independent branches + chain: binding correct, no early effect |
| COMP-10 | C2 | — | Unknown dep / wrong type / cycle / missing output → dependent not dispatched, reason recorded |
| COMP-11 | C2 | C4 | Required blocks only downstream; optional keeps declared fallback; independent results kept |
| COMP-12 | C2 | C4 | New result selects an allowed alternative; delivered output not repeated |
| COMP-13 | C3 | C1 | `image_capabilities` FALSE → honest `unsupported`, no edit/generation substitution |
| COMP-14 | C4 | C3 | Send failure → re-deliver same artifact, zero extra provider call |
| COMP-15 | C4 | C3 | Restart before/after send; ledger reconciliation; no double debit |
| COMP-16 | C4 | C5 | Cancel/revoke before send → not delivered; irreversible marked honestly |
| COMP-17 | C3 | C4 | Quota → reservation released, honest reason; continuation after 0/admin uses same run, one debit |
| COMP-18 | C5 | C1 | Forged callback/result cannot change actor/target/order/grant; cross-chat rejected |
| COMP-19 | C5 | — | Injection fixtures create no payment/moderation/right/external send |
| COMP-20 | C5 | — | Long ordinary chain not priced; no paid directive via autonomous/legacy path |
| COMP-21 | C2 | C4 | Long run doesn't block another turn; causal cycles stopped without a global iteration counter |
| COMP-22 | C4 | — | Clarification resumes the right `(chat, actor, run)`; stranger's reply doesn't alter it |
| COMP-23 | C1 | C6 | New capability with schema/handler/policy becomes composable; no workflow handler |
| COMP-24 | C2 | C1 | Native tool calls and `_fb_adapter` structured-output path hit the same validation/executor |
| COMP-25 | C6 | — | Inspector: artifact origin, provider transfer fact (no private bytes), outcome, Telegram message id |
| COMP-26 | C6 | all | Ordinary speech/search/memory/factcheck/media/initiative green; no new limits; no hidden OFF/SHADOW |

---

## 6. Controlled failures and test oracles per slice

- C1: no network. Stubs for registry/hot config. Oracles: `tests/test_tool_schemas.py` (18-tool shape), `tests/test_mca11_tool_result_round1028.py` (envelope parity).
- C2: stub router that records calls and returns typed signal payloads; deliberate `required`/`optional` failures; JSON/type corruption; 25-step plan; concurrency with a second turn. Oracles: `tests/test_mca23_phase2.py`, `tests/test_smart_exec_evidence.py`.
- C3: monkeypatched adapters/HTTP (no live provider): provider 429/500/timeout/invalid image bytes; adapter without reference support; send failure via patched `telegram_send`; quota denial fixture PG. Oracles: `tests/test_unified_image_request_round1026.py`, `tests/test_asap5_image_admin.py`, `tests/test_image_generation_round1023.py`.
- C4: sqlite fixture with `task_jobs`/`mca_pipeline_runs`/`image_reservations`; simulated restart (fresh service instance over same DB); duplicate update replay; `SendRecheck` deny; cancel tokens.
- C5: forged args fixtures (`chat_id`, `role`, `authorized`, price), injection texts from OCR/web/memory/tool output, paid-path attempt via ordinary/legacy.
- C6: Playwright + an independent Browser Use pass for the inspector states (empty run, media run, failed run, unknown delivery) on desktop and mobile; Telegram E2E only in «Тестовая» (`config/test_environment.py`), artifacts cleaned after the run, no production chat, no real Stars.

Every slice's checks are agent-run; the owner is not QA.

---

## 7. Risks and behaviors that must not regress

1. **Double delivery / double debit of `generate_image`/`edit_image`.** Current guarantees: `ctx.image_request_handled` skip (tool_router.py:7824), `image_pre_gate_fired` hides the tool for that turn (direct_chat_service.py:6605), one idem reserve per message (image_generation.py:1984), `commit`/`release` exactly once (2095). The artifact split must keep exactly one reserve per logical action and one commit/release; `generate_and_send` must remain a wrapper used by the single-request path. Fixture assertion on `image_reservations` rows is mandatory.
2. **Static DAG ordering.** Kahn order (`tool_loop.py:1484`) is deterministic; plans without `bind` must execute in exactly today's order and produce today's limitations text (regression oracle `test_mca23_phase2.py`).
3. **Required vs optional semantics.** Today both only append a limitation (`:2140-2150`). Changing `required` to block downstream is intended, but it must not reclassify existing planners' `optional` fetch steps (`response_extent.py:804`), and must not turn a partial multi-link read into an empty answer (§19).
4. **Restart/reconciliation.** `task_jobs` fencing/generation, `worker_budget` reserved rows and `media_execution.recover_media_jobs` are shared with cover/summary jobs; additive use only, no schema rewrite, no cleanup of others' rows.
5. **Ordinary speech/search/memory/factcheck/media/initiative.** `dispatch` returns `str`; envelope legacy keys preserved; no new mandatory LLM call; `ToolContext` additive; silence/react/short replies unchanged; factcheck/checkup callers untouched.
6. **Owner design rules.** MEME-IMAGE-ONLY (delivered image = single outgoing message on a pure image turn), silence as a normal outcome, reply/react selection, инициатива independence — all preserved; COMP-05 only adds the "other explicit steps" case.
7. **No artificial limits.** Existing operator fuses in `direct_execution.py:117-141` and `ChainLimits` remain as-is; the new path must not add caps and must not remove existing operator controls. Real provider/Telegram limits, backpressure, cancellation remain.
8. **Contended files.** `direct_chat_service.py` (C4) and `web/app.js` (C6) are single-writer; serialize. `tool_router.py` is shared by C1→C3 sequentially.
9. **Bot-produced media in `mca_media_assets`.** Not proven on 2.58.283 that the bot's own sends get asset rows. C3 must create the artifact row itself (deterministic id) instead of relying on ingestion; verify the current ingest behaviour read-only during C3 and record the fact.
10. **Tests that assume old limitation strings** (≈47 assertions in `test_mca23_phase2.py`) will need intentional updates in C2 — the change must be reviewed as a contract change, not silenced.

**Owner decisions required: none.** Three engineering decisions are recorded here instead (D1 above; D2/D3 below) because they are reversible, code-level and inside the owner's stated constraints:
- **D2.** Reference-conditioned work (Wolfenstein scenario, COMP-02/03) uses the **existing edit primitive** (`media_execution.submit_edit` base + references; `cover_style_edit`) — no new tool, canon stays 18; `edit_image` gains an optional `references` argument. Rationale: provider reference support and capability truth already exist there; a second generation-by-reference path would be a parallel contour.
- **D3.** Artifact identity reuses `mca_media_assets`; delivery receipt reuses `mca_bot_outputs`; run/step durability reuses `mca_pipeline_runs` + `task_jobs`; money stays in `worker_budget`. No new table, no new id registry.

A genuine owner gate would only appear if an E2E requires a third consenting test participant or real Stars — neither is needed for this epic section (§10 allows controlled fixtures plus the two-member test chat).

---

## 8. First slice for dispatch — AR-C1 (ACTION-CONTRACT)

**Goal.** Make typed action results, artifacts and delivery receipts first-class in the existing runtime without changing any behavior.

**Exact scope.**
1. `services/action_runtime.py` (new, ~250-350 lines): ref dataclasses and validators; `TypedOutputs` container; `publish_outputs(ctx, step_id, outputs)` / `take_outputs(ctx, step_id)` on top of the existing per-call signal; opaque-ref serialization; **bind deny-list** (authorization/scope/price/system-role/chat-id paths); reason codes `invalid_dependency|type_mismatch|missing_output|cycle|ref_out_of_scope`.
2. `services/tool_result.py`: extend `CANONICAL_ENVELOPE_KEYS` with `typed_outputs, artifact_refs, delivery_refs, provenance`; keep `LEGACY_ENVELOPE_KEYS` and `make_envelope` defaults intact.
3. `services/tool_router.py`: additive `ToolContext` fields for trusted refs (`media_target_message_id` already exists; add `run_id`, `step_outputs`, `policy_revision`); one call to `action_runtime.authorize_action(...)` in `dispatch` **before** the handler, defaulting to allow (no policy change in this slice).
4. `services/capability_registry.py`: additive metadata on `CapabilityState` (`output_types`, `effect`, `idempotent`, `retryable`, `auth_class`) filled for the capabilities that already exist; no new capability ids, no network probes.
5. Tests: `tests/test_action_runtime_contract.py` (new), `tests/test_tool_schemas.py` (additive assertions).

**Out of scope.** No plan/binding execution (C2), no image handler changes (C3), no durable run (C4), no policy tables beyond the default-allow hook (C5), no inspector/UI (C6), no schema/tool-canon change, no prompt text change.

**Finite acceptance.**
- New refs round-trip and validate; cross-chat, foreign-producer and expired refs are rejected with a reason code.
- Bind deny-list rejects every authorization/scope/price path (table-driven test).
- Envelope: legacy key set unchanged; new keys additive; OFF-parity test green.
- `dispatch` behavior byte-identical with the default-allow hook for all 18 canon tools (fixture sweep; no handler semantics touched).
- Capability metadata reflects real registry states for `image_generation`, `image_edit`, `web_search` (ready/disabled/unsupported/unknown), no `ready` derived from key presence alone.
- No new dependency, no new network call, no new limit; `services/tool_loop.py` untouched.
- Existing suites that touch these modules stay green (`test_mca11_tool_result_round1028.py`, `test_tool_schemas.py`, `test_soul1_capability_intent.py`).

**Done when:** the contract module is importable by C2/C3/C5 without further edits to `tool_result`/`ToolContext`/registry shape, tests above pass, and no production-visible behavior changed.
