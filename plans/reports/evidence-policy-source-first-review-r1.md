# Review r1 — evidence policy must not replace a planned source read

**Candidate:** `c4ec66433de82e9484a566105b3d9db18ff0b929` (tree `ba1caa5fafd2b6e7a9d4de6714e0518976ede753`)
**Base:** `8649885242bb0c14ace74ef5bb09c499a94a9d35` (2.58.294)
**Branch:** `fix/source-reader-evidence-policy-2026-12-02`
**Diff:** 6 files, +591/−32 (`services/evidence_policy.py`, `services/direct_execution.py`, `services/direct_chat_service.py`, 2 updated oracles, 1 new test file)
**Verdict:** **APPROVED_FOR_RELEASE_PREPARATION** — no blocking findings. These are code-level proofs only; the live turn is still unverified until deploy (see “Live assertions”).

## What was wrong (confirmed against the base)

Production `e295d6a1725a4d358b924d2ad192c26a` on 2.58.294: `L1_PLAN capabilities=source_code tools=read_source_code`, no `L1_CAPABILITY_REJECTED`, then `EVIDENCE_POLICY_DECIDED evidence_class=externally_factual source_kind=web required_caps=web_search note=factual_plan_act`; the only call was `execute_web_search`; `read_source_code` never started and the orchestrator finished (`tool-loop degraded reason=finish rounds_used=2`).

Independent reproduction on the **base** at the real entrypoints (`evaluate_evidence_need` → `_l1_tool_subset` → `run_tool_phase`, orchestrator always finishes):

```
DECISION required=True caps=('web_search',) kind=web note=factual_plan_act
SUBSET ['execute_web_search', 'read_source_code'] rejected ()
MODE adaptive_tool_chain dispatched ['execute_web_search'] orch_calls 1
```

Same probe on the **candidate**:

```
DECISION required=True caps=('source_code',) kind=source_code note=factual_plan_act
SUBSET ['read_source_code'] rejected ()
MODE adaptive_tool_chain demote='' dispatched ['read_source_code'] orch_calls 0
```

So the candidate reproduces the intended behaviour change at the exact production seam, not only inside a unit mock.

## Independent checks (candidate `c4ec66433`)

1. **Planned source is never replaced by web.** `_planned_read_capabilities` reads only `plan.capabilities_needed`; `_required_caps_for` keeps `source_code` as the first required cap in the explicit, factual and unknown paths. Probe: plan `source_code` + factual act → `required_caps=('source_code',)`, `source_kind=source_code`, including `event_fields()["required_caps"]=="source_code"`.
2. **Web is *added*, never substituted.** Plan `source_code+web_search` → caps `('source_code','web_search')`, dispatch order exactly `['read_source_code','execute_web_search']`, mode stays `adaptive_tool_chain`, no demotion. Explicit `verify=True` alongside a planned source → same two caps, source first. Plan `read_source_code` (tool name) is normalised to `source_code`.
3. **Low confidence cannot skip a required source.** `_l1_tool_subset` builds `required_set` from `decision.required_caps`; with `confidence_bucket=low` and `required_caps=('source_code',)` the schema `read_source_code` is still present and no `low_confidence` rejection is emitted (probe + new test).
4. **Verified reuse no longer suppresses a planned read.** `supplied.reuse_covers(claims)` with a fresh delivered key still yields `required=True`, `required_caps=('source_code',)`, `skip_reason=None`; `run_tool_phase` and the reuse pack therefore do not cancel the source tool.
5. **Genuinely unavailable source is honest, with no web substitute.** With registry state `BLOCK_PROVIDER_UNCONFIGURED`: `required=True`, `required_unmet=True`, `required_caps=()`, `source_kind=source_code`, `failure_code=CAPABILITY_NOT_READY`; the Writer note contains both `внешняя проверка НЕ выполнена` and `не утверждай, что проверил`. `derive_simple_steps` produces no step and one `unsupported` entry (`tool=read_source_code`, `reason=tool_absent`); no `execute_web_search` is derived. Env kill-switch (`SOURCE_READ_ENABLED=False`) resolves through the same registry to `BLOCK_EXTERNAL_DISABLED` (honest skip), never to “ready”.
6. **Canonical mapping does not fake readiness.** `allowed('source_code')` → registry state `source_read`; disabled state → `(False,'external_disabled')`; missing state → `(False,'capability_not_ready')`. `capability_registry._build_from_announced` derives the state from the actually announced tool, so the alias cannot make a disabled/absent `read_source_code` look enabled.
7. **Adaptive diagnostics survive.** Plan `source_code+deep_diagnostics` (`diagnostic_research target=self`): `required_caps=('source_code',)`; subset has both tools; dispatch `['read_source_code','inspect_runtime']`, mode `adaptive_tool_chain`, `demote_reason=''`, orchestrator still gets its 2 rounds. No adaptive demotion was introduced.
8. **Source content really reaches the Writer.** After the tool phase, `build_evidence_pack` contains the returned verified snippet (`"SOURCE_READ_OK" in pack.text`), both with and without a second adaptive chain (merge path), and the chain meta keeps `steps=2, ok=2`.
9. **FC/other consumers unaffected.** `evaluate_evidence_need` is called only from `direct_chat_service` (2 call sites); `effective_capabilities` only from `_with_allowed`; `allowed` still accepts the evidence name `source_read`, so existing callers/tests are unchanged. `factcheck_*`, `source_reuse`, `source_reader` were not touched.
10. **Scope.** Diff touches no prompts, settings defaults, DDL, UI, shop, requirements or media; no hardcoded chat/user ids; the only numeric literal is the existing `_boundary_cut(q, 256)` pattern reused for the tool query (a tool-argument bound, not an instruction quota). No new LLM instruction quotas.

## Tests (run independently)

- `tests/test_source_reader_evidence_policy.py` — **14 passed**.
- Same 20-file direct/evidence/source-reader selection on candidate and base: **539 passed, 6 failed (identical names on both)**:
  - `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`
  - five `test_direct_fallback_recompose_asap32::...` tests
  These are pre-existing on base `864988524` (verified in a fresh base worktree), unrelated to the diff (`direct_l1` reply cap / `llm_client` fallback recompose).
- Evidence-policy/FC-adjacent subset (+ new file): **144 passed**.
- `test_tool_schemas.py`, `test_tool_router.py`, `test_tool_loop.py`, source-reader turn/canonical/egress: **114 passed**.
- RED check: the new file copied onto base `864988524` → **13 failed, 1 passed**; the candidate is GREEN, so the tests exercise the real defect rather than the new code shape.

## The two changed oracles

1. `tests/test_direct_execution_image_edit_derivation.py` — the old test used `source_code` as its example of a capability *without* a derivation branch. That example is now stale because `source_code` has a real branch; the test switches to `statistics` (`CAPABILITY_TOOLS['statistics'] == ()`, still no branch) and keeps every contract assertion (`unsupported`, `no_derivation`, Writer-visible limitation, pack limitation). **Corrects a stale example; does not weaken the contract.** The removed case (`source_code` with an absent tool) is covered by the new file's `tool_absent` test.
2. `tests/test_evol_source_reader.py::TestEvidencePolicyChain` — expected `required_caps` changes from the registry name `source_read` to the tool-facing `source_code`, and adds an explicit `canonical_capability(source_code)==source_read` assertion. The registry-side path is still covered by the neighbouring `allowed('source_read', …)` tests, so **the rename is a stale expectation, not a relaxation**.

## Findings

No blocking findings.

- **N1 (non-blocking, pre-existing noise):** if a plan names the *tool* `read_source_code` instead of the capability `source_code`, the evidence decision is still normalised to `required_caps=source_code` and the tool runs, but `_l1_tool_subset` additionally emits `L1_CAPABILITY_REJECTED capability=read_source_code reason=unknown_capability` (it feeds the raw `plan.capabilities_needed` into `resolve_capabilities`, whose table has no `read_source_code` alias). Production L1 sees and emits capability names, so the live incident is not affected; this behaviour is unchanged from the base. If the alias is wanted, add it in `direct_capabilities.CAPABILITY_TOOLS`, not by weakening the policy.
- **N2 (non-blocking, pre-existing policy order):** the earlier “stronger” branches (`transformed_only`, `history_answer`, `attributed_only`, `self_status_question`) still return `required=False` before planned read caps are consulted. A contrived plan that declares `source_code` for a pure self-status or transform answer would therefore not read code. This is semantically defensible (runtime/history is the better source), is not a regression, and is not the live defect.
- **N3 (non-blocking, pre-existing telemetry):** `read_source_code` is not in `_EXTERNAL_TOOLS`, so a source-only turn has `source_count=0`/`evidence_used=False` in `ToolEvidence`, and the Writer note says “источников в пакете: 0” while still saying “опирайся только на доставленные выдержки”. The snippet *is* in `pack.text` (verified), so the answer can be grounded; the counters are just not source-aware. Not introduced by this change.
- **Live caveat:** the deterministic source step passes `operation=read` + `query` and relies on `tool_ctx.diagnostic_research target=self` for the canonical repo identity. If a live plan declares `source_code` without that diagnostic decision, `read_source_code` may run a description-based discovery and return `not_found`. That is the source-resolution layer, not the evidence policy; the post-deploy check must read the tool payload/`verified` rather than assume a grounded answer.

## Behaviour changes for other capabilities

- Plans without `source_code`/`read_source_code` keep the old derivation: `test_plan_without_source_keeps_existing_web_derivation` and 539 shared tests pass with `required_caps=('web_search',)` and the same `execute_web_search` step.
- `web_search` claims with a plan-declared `web_search` still produce `web_search`; class-default fact turns are unchanged.
- `source_kind` in `EVIDENCE_POLICY_DECIDED` becomes `source_code` (instead of `web`) only for turns that truly require the source capability; it feeds telemetry only (`_emit_evidence_policy_event`), not tool selection.
- Adaptive turns that require source now run one deterministic pre-step and then the free orchestrator over the remaining tools. Turns requiring `web_search` only keep the previous search-first path; `not_applicable`/user-forbidden search still suppresses the web tool.
- No interface, settings, prompt, schema or DB changes; no new quotas.

## Live assertions after deploy (exact)

For a “прочитай свой исходный код / как ты отвечаешь” turn in the test chat:

1. `L1_PLAN ... capabilities=source_code tools=read_source_code`; **zero** `L1_CAPABILITY_REJECTED`.
2. `EVIDENCE_POLICY_DECIDED ... required_caps=source_code source_kind=source_code` (no `web_search` unless the plan/verify asked for it).
3. `TOOL_CALL_START tool=read_source_code` exists and precedes any `TOOL_CALL_START tool=execute_web_search`; `read_source_code` status is recorded (`[tools] read_source_code op=read status=...`), with `verified=true` and a real file/commit snippet when the self identity resolves, or an honest non-ok status/reason when it does not.
4. The reply is grounded in that snippet/file/commit; if the tool failed, the reply says so and contains no generic stack presented as the bot’s own code.
5. Negative: with the source tool genuinely disabled/absent in a controlled (non-production-global) instance, `EVIDENCE_POLICY_DECIDED` has no `source_code` in `required_caps` and carries the skip/failure code; the Writer note contains “внешняя проверка НЕ выполнена”/“не утверждай, что проверил”; no web result is presented as own code.
6. `[direct] tool-loop degraded reason=finish` may still appear for the free orchestrator; it must follow the source dispatch and must not be the only tool activity.

No push, no deploy, no settings changes were made by this review.
