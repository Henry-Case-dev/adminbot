# Owner instruction: ACTION-RUNTIME-COMPOSITION-01

Source: `plans/current_task.md`, appended section beginning at line 16511, SHA256 from its header to EOF: `D25DD71C3AC62C24979AF0F3473E1097EDBD7B74C55469864D7B14BE7C13CEB8`. Received 2026-11-30.

Parent: EPIC-LIVING-PERSONALITY v0.6, ACTION-RUNTIME-01 (§5–6, §9, §10, §15). Not a separate epic or parallel executor; a mandatory concretization. Preserve v0.6 and IMAGE-STARS-CREDITS-20261107. Do not interrupt or reset MODEL-ROUTING-UX-01; finish and deliver it, then continue the epic, then the queue.

## Required architecture

- Typed transfer of real results between tools: original images, media, documents, research data and message references. Artifact creation is separate from delivery.
- Dynamic plan building and adaptation from actual results; universal composition of primitives instead of hardcoded user scenarios.
- Integration into ordinary dialogue, initiative and paid tasks.
- Server authorization of every sensitive action without degrading ordinary tools.
- No new artificial limits, budgets, mandatory extra LLM stages or parallel architectural contours.
- Reuse and extend the existing Tool Router, Tool Loop, Capability Registry, Observer, L1, IntentService, Writer, Scheduler and Delivery on the actual local HEAD. `ExecutionGraph` or its canonical equivalent must be reused.
- The Wolfenstein example and other examples are verification scenarios, not handlers to implement.

## Verification anchors on the production line (2.58.276)

- `services/tool_schemas.py`: `generate_image`/`edit_image` currently auto-deliver; adapt to shared create + deliver without double provider calls.
- `services/tool_loop.py`: `normalize_tool_plan`, `_topo_order`, static DAG and dispatch; dependencies must bind actual typed outputs, required failures must block downstream.
- `services/tool_router.py`: existing dispatch/ToolContext; extend structured results, do not create a second dispatch.
- `services/direct_capabilities.py`: deterministic intent branches may absorb composite requests; inventory them.
- `services/capability_registry.py`: technical availability/states/hot settings; extend, do not fork.
- `services/execution_graph.py` is absent in this snapshot; locate the canonical equivalent before assuming a name.
- Existing media store/delivery/outbox must provide MediaRef/ArtifactRef and DeliveryReceipt.

## Acceptance

COMP-01…COMP-26 from the owner supplement, including real Telegram E2E in the verified test chat «Тестовая» where applicable, controlled provider failures, typed result binding, required/optional dependency semantics, artifact-vs-delivery separation, restart/reconciliation, no double image debit, and no regression of ordinary speech/search/memory/factcheck/media/initiative. DONE means the existing runtime is actually integrated, not that an arbitrary future task is provable. Fix concrete defects, deliver to production, continue the queue. Owner is not QA; no separate epics or bureaucratic audit.
