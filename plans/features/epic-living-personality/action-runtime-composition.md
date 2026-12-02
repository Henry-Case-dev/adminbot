# ACTION-RUNTIME-COMPOSITION-01 — integration supplement

Parent: `EPIC-LIVING-PERSONALITY` v0.6, ACTION-RUNTIME-01. Owner source: `plans/current_task.md` line 16511+, SHA256 `D25DD71C3AC62C24979AF0F3473E1097EDBD7B74C55469864D7B14BE7C13CEB8`. Owner input: `plans/owner_inputs/2026-11-30-action-runtime-composition.md`.

This is a concretization, not a new epic, executor or workflow layer. It must be implemented by extending the existing runtime.

## Actual anchors (production line 2.58.276)

| Area | File | Current fact |
|---|---|---|
| Tool schemas | `services/tool_schemas.py` | `generate_image`/`edit_image` are prompt/target based and auto-deliver; need shared artifact creation + separate delivery. |
| Tool loop | `services/tool_loop.py` | `normalize_tool_plan`, `_topo_order`, static DAG, dispatch; dependencies currently order steps but do not bind typed outputs; mandatory failures need downstream blocking. |
| Tool router | `services/tool_router.py` | Existing dispatch/ToolContext; extend with structured ToolResult envelopes rather than a second dispatcher. |
| Direct capabilities | `services/direct_capabilities.py` | Deterministic intent branches may absorb composite requests; inventory and generalize. |
| Capability registry | `services/capability_registry.py` | Technical availability/states/hot settings; extend, do not create a competing catalog. |
| Execution graph | — | `services/execution_graph.py` is absent on this snapshot; locate the canonical equivalent before using that name. |
| Media/credits | `services/image_generation.py`, `services/worker_budget.py` | Existing generation pipeline, free quota and `image_reservation`; reuse them; paid image path follows IMAGE-STARS-CREDITS-20261107. |

## Required contracts

- Typed refs: `MessageRef`, `UserRef`, `MediaRef`, `ArtifactRef`, `EvidenceRef`, `DeliveryReceipt`, with chat scope, provenance, owner/author where known, lifetime and hash when needed. Server issues refs; model uses opaque refs only.
- ToolResult envelope: `action_id`, `status`, `typed_outputs`, `artifact_refs`, `evidence_refs`, `error`, `retryable`, `external_operation_id`, `delivery_refs`, `provenance`.
- Input binding resolves only an existing typed output of an explicitly preceding step. Missing/unknown/cyclic dependencies must not silently disappear; downstream does not run with an empty or substituted argument.
- Required success dependency blocks downstream; optional input may declare a fallback; independent branches keep their results.
- Artifact creation and delivery are distinct states. A generated image is not a delivered image; a textual description is not an image. Provider success, Telegram send failure and unknown send outcome are distinct.
- Incremental planning uses actual results; no mandatory replan call per step and no new LLM stage for simple replies. The existing model tool loop is the adaptive planner where needed.
- Every sensitive effect rechecks actual scope, capability, origin, policy, grant and revision immediately before the effect. Ordinary dialogue, search, memory, factcheck, Vision and normal multi-step tasks are not monetized or artificially capped.
- No new max-step/token/time/message budgets for ordinary tasks; only real provider/Telegram limits, backpressure and cancellation.

## Acceptance

COMP-01…COMP-26 from the owner supplement. Real Telegram E2E in the verified test chat «Тестовая» where the contract needs it; controlled provider failures otherwise. Include a scenarios check that new combinations of existing primitives need no new handler, and a call-site census (ordinary direct, initiative, image commands, media callbacks, scheduler, legacy fast tracks, factcheck, memory/research, delivery, admin, paid). Fix concrete defects, deliver, continue the queue.
